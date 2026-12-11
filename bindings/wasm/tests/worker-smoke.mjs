import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import { once } from "node:events";
import { readFile } from "node:fs/promises";
import { createServer } from "node:http";
import { dirname, join } from "node:path";
import { setTimeout as sleep } from "node:timers/promises";

const csp = "default-src 'none'; script-src 'self' 'wasm-unsafe-eval'; worker-src 'self'; connect-src 'self'";
const page = '<!doctype html><meta charset="utf-8"><script type="module" src="/page.mjs"></script>';
const observeCsp = `function observeCsp(report) {
  addEventListener("securitypolicyviolation", ({ effectiveDirective, blockedURI }) => {
    report({ effectiveDirective, blockedURI });
  });
}`;
const worker = `${observeCsp}
observeCsp(violation => postMessage({ violation }));
const ready = import('/index.mjs').then(async ({ createNormalizer, sourceRangeMapper }) => ({
  normalizer: await createNormalizer(), sourceRangeMapper,
}));
onmessage = ({ data }) => run(data).catch(error => postMessage({ failure: error.message }));
async function run({ input, probeUrl }) {
  const { normalizer, sourceRangeMapper } = await ready;
  if (probeUrl) {
    try {
      await fetch(probeUrl);
    } catch {
      // Only a reported CSP violation, not a generic fetch failure, passes the probe.
      return;
    }
    throw new Error("Second-origin fetch unexpectedly succeeded");
  }
  const outcomes = {
    preserve: normalizer.normalize(input),
    reject: normalizer.normalize(input, { policy: 'Reject' }),
    fallback: normalizer.normalize(input, { policy: 'Fallback' }),
  };
  const { start, end } = sourceRangeMapper(input)(outcomes.reject.issues[0].range);
  postMessage({ outcome: { outcomes, slice: input.slice(start, end) } });
}`;

function pageScript(input, probeUrl) {
  return `${observeCsp}
window.workerResult = new Promise((resolve, reject) => {
  const rejectCsp = ({ effectiveDirective, blockedURI }) =>
    reject(new Error("CSP violation: " + effectiveDirective + " " + blockedURI));
  observeCsp(rejectCsp);
  const worker = new Worker('/worker.mjs', { type: 'module' });
  worker.onmessage = ({ data: { violation, failure, outcome } }) => {
    if (violation) rejectCsp(violation);
    else if (failure) reject(new Error(failure));
    else resolve(outcome);
  };
  worker.onerror = ({ message }) => reject(new Error(message));
  worker.postMessage(${JSON.stringify({ input, probeUrl })});
});`;
}

async function withServer(handler, run) {
  const server = createServer(handler);
  try {
    server.listen(0, "127.0.0.1");
    await once(server, "listening");
    return await run(`http://127.0.0.1:${server.address().port}`);
  } finally {
    server.close();
    server.closeAllConnections();
  }
}

export async function checkBrowser(bundle, chrome, source, expected) {
  const assets = [
    ["/", ["text/html; charset=utf-8", page]],
    ["/worker.mjs", ["text/javascript", worker]],
    ["/index.mjs", ["text/javascript", await readFile(join(bundle, "index.mjs"))]],
    ["/generated/normalizer_tr.js", ["text/javascript", await readFile(join(bundle, "generated", "normalizer_tr.js"))]],
    ["/generated/normalizer_tr_bg.wasm", ["application/wasm", await readFile(join(bundle, "generated", "normalizer_tr_bg.wasm"))]],
  ];

  async function runFixture(profileName, probeUrl) {
    const routes = new Map(assets);
    routes.set("/page.mjs", ["text/javascript", pageScript(source, probeUrl)]);
    const requests = [];
    return withServer((request, response) => {
      requests.push([request.method, request.url]);
      response.setHeader("Content-Security-Policy", csp);
      const route = routes.get(request.url);
      if (!route || request.method !== "GET") return response.writeHead(404).end();
      response.writeHead(200, { "Content-Type": route[0] }).end(route[1]);
    }, async (origin) => {
      const result = await browserResult(chrome, join(dirname(bundle), profileName), `${origin}/`);
      const urls = new Set(requests.map(([method, url]) => {
        assert.equal(method, "GET");
        assert.ok(routes.has(url) || url === "/favicon.ico", `Unexpected fixture request ${url}`);
        return url;
      }));
      for (const url of routes.keys()) assert.ok(urls.has(url), `Missing static asset request ${url}`);
      return result;
    });
  }

  const outsideRequests = [];
  await withServer((request, response) => {
    outsideRequests.push([request.method, request.url]);
    response.writeHead(204, { "Access-Control-Allow-Origin": "*" }).end();
  }, async (outsideOrigin) => {
    try {
      const result = await runFixture("chrome-profile");
      assert.deepEqual(result, { outcomes: expected, slice: "1.234" });
      await assert.rejects(
        runFixture("chrome-profile-csp", `${outsideOrigin}/unexpected`),
        (error) => error.message.includes(`CSP violation: connect-src ${outsideOrigin}`),
      );
    } finally {
      assert.deepEqual(outsideRequests, [], "The second origin must not receive any requests");
    }
  });
  console.log("Chrome module worker: outcomes and highlights match Node; fixture GETs verified and CSP blocked the second-origin probe.");
}

async function browserResult(chrome, profile, url) {
  const signal = AbortSignal.timeout(30_000);
  const browser = spawn(chrome, [
    "--headless", "--no-first-run", "--disable-background-networking",
    "--remote-debugging-port=0", `--user-data-dir=${profile}`, url,
  ], { stdio: ["ignore", "ignore", "pipe"] });
  const closed = new Promise((resolve) => browser.once("close", resolve));
  let launchError;
  let stderr = "";
  browser.once("error", (error) => { launchError = error; });
  browser.stderr.setEncoding("utf8").on("data", (chunk) => { stderr += chunk; });

  let socket;
  try {
    let debuggerUrl;
    while (!debuggerUrl) {
      if (launchError) throw launchError;
      assert.equal(browser.exitCode, null, stderr);
      const port = stderr.match(/DevTools listening on ws:\/\/127\.0\.0\.1:(\d+)/)?.[1];
      if (port) {
        const response = await fetch(`http://127.0.0.1:${port}/json/list`, { signal });
        assert.ok(response.ok, `Chrome target discovery failed: ${response.status}`);
        const target = (await response.json()).find((target) => target.url === url);
        debuggerUrl = target?.webSocketDebuggerUrl;
      }
      if (!debuggerUrl) await sleep(50, undefined, { signal });
    }

    socket = new WebSocket(debuggerUrl);
    await once(socket, "open", { signal });
    let id = 0;
    async function evaluate(expression, awaitPromise = false) {
      const message = once(socket, "message", { signal });
      socket.send(JSON.stringify({
        id: ++id,
        method: "Runtime.evaluate",
        params: { expression, awaitPromise, returnByValue: true },
      }));
      const [{ data }] = await message;
      const response = JSON.parse(data);
      assert.equal(response.id, id);
      return response;
    }

    while (true) {
      const { error, result } = await evaluate("Boolean(window.workerResult)");
      // The target may be listed just before its navigation swaps the JS context.
      if (error?.message !== "Execution context was destroyed.") {
        assert.ok(!error, JSON.stringify(error));
        if (result.result.value) break;
      }
      await sleep(50, undefined, { signal });
    }
    const { error, result } = await evaluate("window.workerResult", true);
    assert.ok(!error, JSON.stringify(error));
    assert.ok(!result.exceptionDetails, JSON.stringify(result.exceptionDetails));
    return result.result.value;
  } finally {
    socket?.close();
    if (browser.exitCode === null) browser.kill();
    await closed;
  }
}
