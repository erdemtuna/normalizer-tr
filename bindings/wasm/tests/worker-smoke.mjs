import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import { once } from "node:events";
import { readFile } from "node:fs/promises";
import { createServer } from "node:http";
import { dirname, join } from "node:path";
import { setTimeout as sleep } from "node:timers/promises";

const worker = `import { createNormalizer, sourceRangeMapper } from '/index.mjs';
const ready = createNormalizer();
onmessage = async ({ data: input }) => {
  const normalizer = await ready;
  const outcomes = {
    preserve: normalizer.normalize(input),
    reject: normalizer.normalize(input, { policy: 'Reject' }),
    fallback: normalizer.normalize(input, { policy: 'Fallback' }),
  };
  const { start, end } = sourceRangeMapper(input)(outcomes.reject.issues[0].range);
  postMessage({ outcomes, slice: input.slice(start, end) });
};`;

export async function checkBrowser(bundle, chrome, source, expected) {
  const page = `<!doctype html><meta charset="utf-8">
<script>
  window.workerResult = new Promise((resolve, reject) => {
    const worker = new Worker('/worker.mjs', { type: 'module' });
    worker.onmessage = ({ data }) => resolve(data);
    worker.onerror = ({ message }) => reject(new Error(message));
    worker.postMessage(${JSON.stringify(source)});
  });
</script>`;
  const routes = new Map([
    ["/", ["text/html; charset=utf-8", page]],
    ["/worker.mjs", ["text/javascript", worker]],
    ["/index.mjs", ["text/javascript", await readFile(join(bundle, "index.mjs"))]],
    ["/generated/normalizer_tr.js", ["text/javascript", await readFile(join(bundle, "generated", "normalizer_tr.js"))]],
    ["/generated/normalizer_tr_bg.wasm", ["application/wasm", await readFile(join(bundle, "generated", "normalizer_tr_bg.wasm"))]],
  ]);
  const requests = [];
  const server = createServer((request, response) => {
    requests.push([request.method, request.url]);
    const route = routes.get(request.url);
    if (!route || request.method !== "GET") return response.writeHead(404).end();
    response.writeHead(200, { "Content-Type": route[0] }).end(route[1]);
  });
  try {
    server.listen(0, "127.0.0.1");
    await once(server, "listening");
    const url = `http://127.0.0.1:${server.address().port}/`;
    const result = await browserResult(chrome, join(dirname(bundle), "chrome-profile"), url);
    assert.deepEqual(result, { outcomes: expected, slice: "1.234" });
    const urls = new Set(requests.map(([method, url]) => {
      assert.equal(method, "GET");
      assert.ok(routes.has(url) || url === "/favicon.ico", `Unexpected request ${url}`);
      return url;
    }));
    for (const url of routes.keys()) assert.ok(urls.has(url), `Missing static asset request ${url}`);
    console.log("Chrome module worker: all outcomes and source highlight match Node; only static GETs.");
  } finally {
    server.close();
    server.closeAllConnections();
  }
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
