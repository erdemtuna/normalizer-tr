import assert from "node:assert/strict";
import { mkdir, mkdtemp, readdir, readFile, rm, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import { extname, join, resolve } from "node:path";
import { setTimeout as sleep } from "node:timers/promises";
import { withChrome, withServer } from "./chrome-harness.mjs";

const [site, chrome, screenshots] = process.argv.slice(2);
assert.ok(site && chrome, "Usage: playground-smoke.mjs <built site> <Chrome> [screenshots directory]");
const prefix = "/normalizer-tr/";
const files = [
  "index.html",
  "styles.css",
  "playground.mjs",
  "worker.mjs",
  "examples.mjs",
  "index.mjs",
  "runtime.mjs",
  "generated/normalizer_tr.js",
  "generated/normalizer_tr_bg.wasm",
  "llms.txt",
  "llms-full.txt",
];
const entries = await readdir(site, { recursive: true, withFileTypes: true });
assert.deepEqual(
  entries
    .filter((entry) => !entry.isDirectory())
    .map((entry) => join(entry.parentPath, entry.name))
    .sort(),
  files.map((name) => join(site, name)).sort(),
  "The smoke fixture must cover every emitted site file",
);
const mime = {
  ".html": "text/html; charset=utf-8",
  ".css": "text/css",
  ".js": "text/javascript",
  ".mjs": "text/javascript",
  ".wasm": "application/wasm",
  ".txt": "text/plain; charset=utf-8",
};
const routes = new Map(
  await Promise.all(
    files.map(async (file) => [
      prefix + (file === "index.html" ? "" : file),
      { mime: mime[extname(file)], body: await readFile(join(site, file)) },
    ]),
  ),
);
const profile = await mkdtemp(join(tmpdir(), "playground-chrome-"));
const requests = [];
let holdFirstWasm = true;
let releaseWasm;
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
  const respond = () => {
    response.writeHead(200, { "Content-Type": route.mime, "Cache-Control": "no-store" }).end(route.body);
  };
  if (holdFirstWasm && route.mime === "application/wasm") {
    holdFirstWasm = false;
    releaseWasm = respond;
  } else respond();
}

try {
  await withServer(serve, (origin) =>
    withChrome(chrome, profile, "about:blank", (browser) => checkPlayground(origin, browser)),
  );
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
      Promise.all(["Network.enable", "Audits.enable", "Log.enable"].map((method) => command(method, {}, sessionId)))
        .then(() => command("Runtime.runIfWaitingForDebugger", {}, sessionId))
        .then(() => {
          monitoredWorkers += 1;
        })
        .catch((error) => monitorErrors.push(error));
    }
  });
  await Promise.all(["Page.enable", "Network.enable", "Audits.enable", "Log.enable"].map((method) => command(method)));
  await command("Target.setAutoAttach", {
    autoAttach: true,
    waitForDebuggerOnStart: true,
    flatten: true,
    filter: [{ type: "worker" }],
  });

  async function evaluate(expression) {
    const { result, exceptionDetails } = await command("Runtime.evaluate", {
      expression,
      returnByValue: true,
    });
    assert.ok(!exceptionDetails, JSON.stringify(exceptionDetails));
    return result.value;
  }
  async function until(expression) {
    while (!(await evaluate(expression))) await sleep(35, undefined, { signal });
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
  const ready = () =>
    until(`document.querySelector("#status")?.dataset.state === "ready" &&
    document.querySelector(".policies")?.getAttribute("aria-busy") === "false"`);
  const viewport = (width, height) =>
    command("Emulation.setDeviceMetricsOverride", { width, height, deviceScaleFactor: 1, mobile: false });
  const colorScheme = (value) =>
    command("Emulation.setEmulatedMedia", {
      features: [{ name: "prefers-color-scheme", value }],
    });
  async function capture(name) {
    if (!screenshots) return;
    await mkdir(screenshots, { recursive: true });
    const {
      cssContentSize: { height },
    } = await command("Page.getLayoutMetrics");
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
  while (!releaseWasm) await sleep(35, undefined, { signal });
  assert.equal(await evaluate('document.querySelector("#input").value'), "14/03/2026");
  assert.equal(await read("#status"), "Loading the normalizer…");
  assert.equal(await evaluate('document.querySelector("#startup-help").hidden'), false);

  // The multibyte and non-BMP characters before the issue make byte and UTF-16 offsets differ.
  const sample = "İşlem 🧪: 25 TL; AB12";
  await evaluate(`(() => {
    window.sentInputs = [];
    window.publishedOutputs = [];
    const original = Worker.prototype.postMessage;
    Worker.prototype.postMessage = function(request) {
      window.sentInputs.push(request.input);
      return original.call(this, request);
    };
    const preserve = document.getElementById("preserve");
    new MutationObserver(() => {
      const spoken = preserve.querySelector(".spoken");
      if (spoken) window.publishedOutputs.push(spoken.textContent);
    }).observe(preserve, { childList: true });
  })()`);
  await submit("15 TL");
  await sleep(300, undefined, { signal });
  await submit(sample);
  await sleep(300, undefined, { signal });
  assert.deepEqual(await evaluate("window.sentInputs"), [], "No superseded edit may enter the busy worker");
  releaseWasm();
  await ready();
  assert.deepEqual(await evaluate("window.sentInputs"), [sample]);
  assert.deepEqual(await evaluate("window.publishedOutputs"), ["İşlem 🧪: yirmi beş Türk lirası; AB12"]);
  assert.equal(await read("#bytes"), "25 / 32,768 UTF-8 bytes");
  assert.equal(await read("#preserve .state"), "Incomplete");
  assert.equal(await read("#preserve .spoken"), "İşlem 🧪: yirmi beş Türk lirası; AB12");
  assert.equal(
    await evaluate('document.querySelector("#preserve details:last-child button")'),
    null,
    "Collapsed segments should not create buttons",
  );
  assert.equal(await read("#reject .state"), "Unresolved");
  assert.equal(await read("#reject .state + p"), "No output: review 1 issue below.");
  assert.match(await read("#reject .record-description"), /structured identifier/u);
  assert.equal(await read("#reject .spoken"), undefined);
  assert.equal(await read("#fallback .state"), "Complete · Fallback used");
  assert.match(await read("#fallback .spoken"), /yirmi beş Türk lirası; a be bir iki$/u);
  assert.equal(
    await read("#status"),
    "Preserve: incomplete, 1 issue. Reject: unresolved, 1 issue. Fallback: complete, fallback used.",
  );

  await evaluate('document.querySelector("#reject summary").focus()');
  for (const type of ["keyDown", "keyUp"]) {
    await command("Input.dispatchKeyEvent", { type, key: "Tab", code: "Tab", windowsVirtualKeyCode: 9 });
  }
  assert.equal(await evaluate('document.activeElement.matches("#reject button")'), true);
  assert.equal(await read("#source mark:not([hidden])"), "AB12");
  assert.equal(await read('#source-details[aria-live="polite"] .original'), "AB12");
  assert.match(await read("#source-details"), /ProtectedIdentifier.*Explanation.*UTF-8 bytes\[21, 25\)/su);
  await capture("playground-desktop.png");

  // Hover and keyboard focus only preview a record; a click or tap toggles its selection.
  const marked = () => read("#source mark:not([hidden])");
  const pressed = (selector) =>
    evaluate(`document.querySelector(${JSON.stringify(selector)}).getAttribute("aria-pressed")`);
  const press = async (key, code, windowsVirtualKeyCode) => {
    for (const type of ["keyDown", "keyUp"]) {
      await command("Input.dispatchKeyEvent", { type, key, code, windowsVirtualKeyCode });
    }
  };
  const pointAt = (selector) =>
    evaluate(`(() => {
    const element = document.querySelector(${JSON.stringify(selector)});
    element.scrollIntoView({ block: "center" });
    const { x, y, width, height } = element.getBoundingClientRect();
    return { x: x + width / 2, y: y + height / 2 };
  })()`);
  const hover = async (selector) => {
    const { x, y } = await pointAt(selector);
    await command("Input.dispatchMouseEvent", { type: "mouseMoved", x, y });
  };
  const clickAt = async (selector) => {
    const { x, y } = await pointAt(selector);
    const clicks = await evaluate("window.recordedClicks ?? 0");
    await command("Input.dispatchMouseEvent", { type: "mouseMoved", x, y });
    await command("Input.dispatchMouseEvent", {
      type: "mousePressed",
      x,
      y,
      button: "left",
      buttons: 1,
      clickCount: 1,
    });
    await command("Input.dispatchMouseEvent", {
      type: "mouseReleased",
      x,
      y,
      button: "left",
      buttons: 0,
      clickCount: 1,
    });
    await until(`(window.recordedClicks ?? 0) > ${clicks}`);
  };
  await evaluate(`document.addEventListener("click", () => {
    window.recordedClicks = (window.recordedClicks ?? 0) + 1;
  }, true)`);
  await press("Tab", "Tab", 9);
  assert.equal(await marked(), undefined, "Keyboard preview ends when focus leaves the record");
  await evaluate('document.querySelector("#preserve details:last-child").open = true');
  await until('document.querySelector("#preserve details:last-child li button") !== null');
  await evaluate(`Array.from(document.querySelectorAll("#preserve .record-button"))
    .find((button) => button.textContent.includes("Türk lirası")).id = "money-segment"`);
  const resultsTop = 'Math.round(document.querySelector(".policies").getBoundingClientRect().top + scrollY)';
  const restingTop = await evaluate(resultsTop);
  await hover("#money-segment");
  assert.equal(await marked(), "25 TL");
  assert.equal(await evaluate('document.querySelector("[data-inspected]")?.id'), "money-segment");
  assert.equal(await evaluate(resultsTop), restingTop, "A preview must not move the results under the pointer");
  await hover("#reject .record-button");
  assert.equal(await evaluate(resultsTop), restingTop, "Issue details must fit the reserved inspector space");
  await hover("h1");
  assert.equal(await marked(), undefined, "Leaving the results must clear a hover preview");
  assert.equal(await evaluate('document.querySelector("[data-inspected]")'), null);
  await clickAt("#reject .record-button");
  assert.equal(await pressed("#reject .record-button"), "true");
  await hover("h1");
  assert.equal(await marked(), "AB12", "A clicked record stays selected after pointer exit");
  await hover("#money-segment");
  assert.equal(await marked(), "25 TL", "Hover previews over a selected record");
  await hover("h1");
  assert.equal(await marked(), "AB12", "The selected record returns after a preview");
  await press("Escape", "Escape", 27);
  assert.equal(await pressed("#reject .record-button"), "false");
  assert.equal(await marked(), undefined);
  await clickAt("#reject .record-button");
  await clickAt("#reject .record-button");
  assert.equal(await pressed("#reject .record-button"), "false", "Clicking a selected record clears it");
  await hover("h1");
  assert.equal(await marked(), undefined);
  await evaluate('document.querySelector("#preserve details:last-child").open = false');
  await clickAt("#reject .record-button");
  await hover("h1");

  await evaluate(`(() => {
    const send = Worker.prototype.postMessage;
    Worker.prototype.postMessage = function(request) {
      window.releaseEdit = () => send.call(this, request);
      Worker.prototype.postMessage = send;
    };
  })()`);
  await submit(`${sample} `);
  await until("typeof window.releaseEdit === 'function'");
  assert.match(await read("#preserve .spoken"), /AB12$/u);
  assert.equal(await read("#source mark:not([hidden])"), "AB12");
  assert.equal(await evaluate('document.querySelector(".policies").getAttribute("aria-busy")'), "true");
  assert.match(await read("#pending-results"), /previous input/u);
  await evaluate("window.releaseEdit()");
  await ready();
  assert.equal(await evaluate('document.querySelector("#source mark").hidden'), true);

  await evaluate('document.querySelector("#preserve details:last-child").open = true');
  await until('document.querySelector("#preserve details:last-child li button") !== null');
  await evaluate(`Array.from(document.querySelectorAll("#preserve button"))
    .find((button) => button.textContent.includes("Türk lirası")).click()`);
  assert.equal(await read("#source mark:not([hidden])"), "25 TL");
  assert.match(await read("#source-details"), /Kind.+Rule ID.+UTF-8 bytes/u);
  await evaluate('document.querySelector("#preserve details:last-child").open = false');
  await viewport(320, 844);
  assert.equal(
    await evaluate("document.documentElement.scrollWidth"),
    await evaluate("document.documentElement.clientWidth"),
  );
  assert.ok(
    await evaluate(`document.querySelector("#preset").getBoundingClientRect().right <=
    document.querySelector("#input").getBoundingClientRect().right`),
    "The longest preset label must not widen the select beyond its panel",
  );
  await viewport(390, 844);
  await colorScheme("light");
  const touchPoint = await evaluate(`(() => {
    const button = Array.from(document.querySelectorAll("#fallback button"))
      .find((entry) => entry.textContent.includes("Identifier"));
    button.scrollIntoView({ block: "center" });
    const { x, y, width, height } = button.getBoundingClientRect();
    return { x: x + width / 2, y: y + height / 2 };
  })()`);
  const sourceAboveViewport = 'document.querySelector("#source-title").getBoundingClientRect().bottom < 0';
  assert.ok(await evaluate(sourceAboveViewport));
  await command("Input.dispatchTouchEvent", { type: "touchStart", touchPoints: [touchPoint] });
  await command("Input.dispatchTouchEvent", { type: "touchEnd", touchPoints: [] });
  await until('document.querySelector("#fallback .record-button[aria-pressed=true]") !== null');
  assert.equal(await read("#source mark:not([hidden])"), "AB12");
  assert.ok(await evaluate(sourceAboveViewport), "Selecting a record must not jump the page");
  assert.match(await read("#source-details"), /Attempted classIdentifier.*StrategyLiteral.*Reason/su);
  assert.equal(
    await evaluate("document.documentElement.scrollWidth"),
    await evaluate("document.documentElement.clientWidth"),
  );
  assert.ok(
    await evaluate(`document.querySelector("#fallback-title").getBoundingClientRect().top >
    document.querySelector("#reject-title").getBoundingClientRect().bottom`),
  );
  await evaluate("scrollTo(0, 0)");
  await capture("playground-mobile.png");

  await evaluate(`(() => {
    const preset = document.querySelector("#preset");
    preset.value = "money-and-code";
    preset.dispatchEvent(new Event("change", { bubbles: true }));
  })()`);
  await ready();
  assert.equal(await read("#preserve .spoken"), "yirmi beş Türk lirası elli kuruş; AB12");
  assert.equal(await read("#reject .state"), "Unresolved");
  assert.match(await read("#engine-version"), /^Engine \d+\.\d+\.\d+/u);

  await submit("ö".repeat(16_384));
  await ready();
  assert.equal(await read("#bytes"), "32,768 / 32,768 UTF-8 bytes");
  assert.equal(await read("#preserve .state"), "Complete");
  await evaluate('document.querySelector("#preserve details:last-child").open = true');
  await until('document.querySelector("#preserve details:last-child li button") !== null');
  await evaluate('document.querySelector("#preserve details:last-child li button").click()');
  assert.match(await read("#source-details .original"), /^ö+…$/u);
  assert.equal(await read("#source-selection details .source"), "ö".repeat(16_384));

  await submit("25 TL; ".repeat(1_024));
  await ready();
  await evaluate('document.querySelector("#preserve details:last-child").open = true');
  await until('document.querySelector("#preserve details:last-child li button") !== null');
  const segmentList = "#preserve details:last-child";
  const rendered = () => evaluate(`document.querySelectorAll("${segmentList} li button").length`);
  const firstBatch = await rendered();
  assert.ok(firstBatch > 0 && firstBatch < 2_048, "Opening a dense result should render only an initial batch");
  await evaluate(`document.querySelector("${segmentList} .show-more").click()`);
  assert.ok((await rendered()) > firstBatch);
  assert.equal(
    await evaluate(`document.querySelectorAll("${segmentList} li button")[${firstBatch}] === document.activeElement`),
    true,
  );
  await viewport(1440, 900);
  await evaluate(`(() => {
    const selected = document.activeElement;
    selected.scrollIntoView({ block: "center" });
    selected.click();
  })()`);
  assert.equal(await evaluate('document.activeElement.getAttribute("aria-pressed")'), "true");
  assert.ok(await evaluate(sourceAboveViewport), "Selecting a record must not jump the page");

  await evaluate('document.querySelector("#input").select()');
  for (const type of ["keyDown", "keyUp"]) {
    await command("Input.dispatchKeyEvent", { type, key: "Backspace", code: "Backspace", windowsVirtualKeyCode: 8 });
  }
  assert.equal(await read("#status"), "Type Turkish text or pick an example.");
  assert.equal(await read("#preserve .spoken"), undefined);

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
  assert.equal(
    requests.filter(([, path]) => path === `${prefix}worker.mjs`).length,
    3,
    "A fatal initialization must be retried in a fresh worker",
  );

  assert.deepEqual(monitorErrors, []);
  for (const [file, heading] of [
    ["llms.txt", "# normalizer-tr\n\n> "],
    ["llms-full.txt", "# normalizer-tr documentation\n\n> "],
  ]) {
    const response = await fetch(`${origin}${prefix}${file}`);
    assert.equal(response.status, 200, file);
    assert.ok((await response.text()).startsWith(heading), `${file} must open with the project heading`);
  }
  assert.equal(monitoredWorkers, 3, "Network and CSP monitoring must cover each worker");
  assert.deepEqual(csp, [], "The page and worker must not trigger CSP violations");
  assert.ok(network.has(`${origin}${prefix}generated/normalizer_tr_bg.wasm`));
  for (const url of network) assert.equal(new URL(url).origin, origin, `Off-origin request: ${url}`);
  for (const [method, path] of requests) {
    assert.equal(method, "GET");
    assert.ok(routes.has(path) || path === "/favicon.ico", `Unexpected static request: ${path}`);
  }
  for (const path of routes.keys())
    assert.ok(
      requests.some(([, received]) => path === received),
      path,
    );
  console.log(
    "Chrome playground: three policies, UTF-8 source highlights, limits, recovery, same-origin/CSP and agent files verified.",
  );
}
