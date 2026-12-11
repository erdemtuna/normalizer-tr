import assert from "node:assert/strict";
import { mkdir, mkdtemp, readFile, rm, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import { extname, join, resolve } from "node:path";
import { setTimeout as sleep } from "node:timers/promises";
import { withChrome, withServer } from "./chrome-harness.mjs";

const [site, chrome, screenshots] = process.argv.slice(2);
assert.ok(site && chrome, "Usage: playground-smoke.mjs <built site> <Chrome> [screenshots directory]");
const prefix = "/normalizer-tr/";
const files = [
  "index.html", "styles.css", "playground.mjs", "worker.mjs", "examples.mjs",
  "index.mjs", "generated/normalizer_tr.js", "generated/normalizer_tr_bg.wasm",
];
const mime = {
  ".html": "text/html; charset=utf-8",
  ".css": "text/css",
  ".js": "text/javascript",
  ".mjs": "text/javascript",
  ".wasm": "application/wasm",
};
const routes = new Map(await Promise.all(files.map(async (file) => [
  prefix + (file === "index.html" ? "" : file),
  { mime: mime[extname(file)], body: await readFile(join(site, file)) },
])));
const profile = await mkdtemp(join(tmpdir(), "playground-chrome-"));
const requests = [];
let failWasm = false;

function serve(request, response) {
  requests.push([request.method, request.url]);
  const route = routes.get(request.url);
  if (!route || request.method !== "GET") return response.writeHead(404).end();
  if (failWasm && route.mime === "application/wasm") {
    failWasm = false;
    return response.writeHead(503).end();
  }
  // Serve the emitted files as-is: like Pages, the page CSP comes from its meta tag.
  response.writeHead(200, { "Content-Type": route.mime, "Cache-Control": "no-store" }).end(route.body);
}

try {
  await withServer(serve, (origin) =>
    withChrome(chrome, profile, "about:blank", (browser) => checkPlayground(origin, browser)));
} finally {
  await rm(profile, { recursive: true, force: true, maxRetries: 5 });
}

async function checkPlayground(origin, { command, listen, signal }) {
  const network = new Set();
  const csp = [];
  const monitorErrors = [];
  let monitoredWorkers = 0;
  listen(({ method, params }) => {
    if (method === "Network.requestWillBeSent") network.add(params.request.url);
    if (method === "Network.webSocketCreated" || method === "Network.webTransportCreated") {
      network.add(params.url);
    }
    if (method === "Audits.issueAdded" && params.issue.code === "ContentSecurityPolicyIssue") {
      csp.push(params.issue);
    }
    if (method === "Log.entryAdded" && params.entry.source === "security") csp.push(params.entry);
    if (method === "Target.attachedToTarget") {
      const { sessionId } = params;
      Promise.all(["Network.enable", "Audits.enable", "Log.enable"].map((method) =>
        command(method, {}, sessionId)))
        .then(() => command("Runtime.runIfWaitingForDebugger", {}, sessionId))
        .then(() => { monitoredWorkers += 1; })
        .catch((error) => monitorErrors.push(error));
    }
  });
  await Promise.all(["Page.enable", "Network.enable", "Audits.enable", "Log.enable"].map((method) =>
    command(method)));
  await command("Target.setAutoAttach", {
    autoAttach: true, waitForDebuggerOnStart: true, flatten: true, filter: [{ type: "worker" }],
  });

  async function evaluate(expression) {
    const { result, exceptionDetails } = await command("Runtime.evaluate", {
      expression, returnByValue: true,
    });
    assert.ok(!exceptionDetails, JSON.stringify(exceptionDetails));
    return result.value;
  }
  async function until(expression) {
    while (!await evaluate(expression)) await sleep(35, undefined, { signal });
  }
  const read = (selector) => evaluate(`document.querySelector(${JSON.stringify(selector)})?.textContent`);
  const submit = async (text) => {
    await evaluate(`(() => {
      const input = document.getElementById("input");
      input.focus();
      input.select();
    })()`);
    await command("Input.insertText", { text });
  };
  const ready = () => until('document.querySelector("#status")?.textContent === "Policy results updated."');
  const viewport = (width, height) =>
    command("Emulation.setDeviceMetricsOverride", { width, height, deviceScaleFactor: 1, mobile: false });
  const colorScheme = (value) => command("Emulation.setEmulatedMedia", {
    features: [{ name: "prefers-color-scheme", value }],
  });
  async function capture(name) {
    if (!screenshots) return;
    await mkdir(screenshots, { recursive: true });
    const { cssContentSize: { height } } = await command("Page.getLayoutMetrics");
    const width = await evaluate("window.innerWidth");
    const { data } = await command("Page.captureScreenshot", {
      captureBeyondViewport: true,
      clip: { x: 0, y: 0, width, height, scale: 1 },
    });
    await writeFile(resolve(screenshots, name), Buffer.from(data, "base64"));
  }

  await viewport(1400, 900);
  await colorScheme("dark");
  await command("Page.navigate", { url: origin + prefix });
  await ready();
  assert.equal(await evaluate('document.querySelector("#input").value'), "14/03/2026");
  assert.equal(await read("#reject .state"), "Unresolved");

  // The multibyte and non-BMP characters before the issue make byte and UTF-16 offsets differ.
  const sample = "İşlem 🧪: 25 TL; AB12";
  await submit(sample);
  await ready();
  assert.equal(await read("#bytes"), "25 / 32,768 UTF-8 bytes");
  assert.equal(await read("#preserve .state"), "Incomplete");
  assert.equal(await read("#preserve .spoken"), "İşlem 🧪: yirmi beş Türk lirası; AB12");
  assert.equal(await read("#reject .state"), "Unresolved");
  assert.equal(await read("#reject .spoken"), undefined);
  assert.equal(await read("#fallback .state"), "Complete · Fallback used");
  assert.match(await read("#fallback .spoken"), /yirmi beş Türk lirası; a be bir iki$/u);

  await evaluate('document.querySelector("#reject summary").focus()');
  for (const type of ["keyDown", "keyUp"]) {
    await command("Input.dispatchKeyEvent", { type, key: "Tab", code: "Tab", windowsVirtualKeyCode: 9 });
  }
  assert.equal(await evaluate('document.activeElement.matches("#reject button")'), true);
  assert.equal(await read("#source mark:not([hidden])"), "AB12");
  assert.match(await read("#source-details"), /ProtectedIdentifier.*Explanation.*UTF-8 bytes\[21, 25\)/su);
  await capture("playground-desktop.png");

  await evaluate('document.querySelector("#preserve details:last-child").open = true');
  await evaluate(`Array.from(document.querySelectorAll("#preserve button"))
    .find((button) => button.textContent.includes("Türk lirası")).focus()`);
  assert.equal(await read("#source mark:not([hidden])"), "25 TL");
  assert.match(await read("#source-details"), /Kind.+Rule ID.+UTF-8 bytes/u);
  await evaluate('document.querySelector("#preserve details:last-child").open = false');
  await viewport(390, 844);
  await colorScheme("light");
  await evaluate(`Array.from(document.querySelectorAll("#fallback button"))
    .find((button) => button.textContent.includes("Identifier")).click();
    scrollTo(0, 0);`);
  assert.match(await read("#source-details"), /Attempted classIdentifier.*StrategyLiteral.*Reason/su);
  assert.equal(await evaluate("document.documentElement.scrollWidth"), await evaluate("document.documentElement.clientWidth"));
  assert.ok(await evaluate(`document.querySelector("#fallback-title").getBoundingClientRect().top >
    document.querySelector("#reject-title").getBoundingClientRect().bottom`));
  await capture("playground-mobile.png");

  await submit("ö".repeat(16_384));
  await ready();
  assert.equal(await read("#bytes"), "32,768 / 32,768 UTF-8 bytes");
  assert.equal(await read("#preserve .state"), "Complete");
  await submit("ö".repeat(16_385));
  assert.match(await read("#status"), /LimitExceeded \(Input\)/);
  assert.equal(await read("#preserve .spoken"), undefined);
  await submit("a\u202e12");
  await ready();
  for (const policy of ["preserve", "reject", "fallback"]) {
    assert.equal(await read(`#${policy} .state`), "InvalidInput");
  }
  assert.equal(requests.filter(([, path]) => path === `${prefix}worker.mjs`).length, 1);

  failWasm = true;
  await command("Page.reload", { ignoreCache: true });
  await until('document.querySelector("#retry")?.hidden === false');
  assert.match(await read("#status"), /Restart/);
  await evaluate('document.getElementById("retry").click()');
  await ready();
  assert.equal(await read("#reject .state"), "Unresolved");
  assert.equal(requests.filter(([, path]) => path === `${prefix}worker.mjs`).length, 3,
    "A fatal initialization must be retried in a fresh worker");

  assert.deepEqual(monitorErrors, []);
  assert.equal(monitoredWorkers, 3, "Network and CSP monitoring must cover each worker");
  assert.deepEqual(csp, [], "The page and worker must not trigger CSP violations");
  assert.ok(network.has(`${origin}${prefix}generated/normalizer_tr_bg.wasm`));
  for (const url of network) assert.equal(new URL(url).origin, origin, `Off-origin request: ${url}`);
  for (const [method, path] of requests) {
    assert.equal(method, "GET");
    assert.ok(routes.has(path) || path === "/favicon.ico", `Unexpected static request: ${path}`);
  }
  for (const path of routes.keys()) assert.ok(requests.some(([, received]) => path === received), path);
  console.log("Chrome playground: three policies, UTF-8 source highlights, limits, recovery, and same-origin/CSP verified.");
}
