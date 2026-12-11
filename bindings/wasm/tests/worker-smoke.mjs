import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import { once } from "node:events";
import { readFile } from "node:fs/promises";
import { createServer } from "node:http";
import { dirname, join } from "node:path";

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
  const page = `<!doctype html><meta charset="utf-8"><body>pending
<script type="module">
  const worker = new Worker('/worker.mjs', { type: 'module' });
  worker.onmessage = ({ data }) => { document.body.textContent = encodeURIComponent(JSON.stringify(data)); };
  worker.onerror = ({ message }) => { document.body.textContent = message; };
  worker.postMessage(${JSON.stringify(source)});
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
    const browser = spawn(chrome, [
      "--headless", "--no-first-run", "--disable-background-networking", "--dump-dom",
      "--virtual-time-budget=10000",
      `--user-data-dir=${join(dirname(bundle), "chrome-profile")}`,
      `http://127.0.0.1:${server.address().port}/`,
    ], { timeout: 30_000 });
    let stdout = "";
    let stderr = "";
    browser.stdout.setEncoding("utf8").on("data", (chunk) => { stdout += chunk; });
    browser.stderr.setEncoding("utf8").on("data", (chunk) => { stderr += chunk; });
    const [code] = await once(browser, "close");
    assert.equal(code, 0, stderr);
    const result = JSON.parse(decodeURIComponent(stdout.match(/<body>([^<]*)<\/body>/s)?.[1] ?? stdout));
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
