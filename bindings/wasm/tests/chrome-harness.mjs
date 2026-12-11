import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import { once } from "node:events";
import { createServer } from "node:http";
import { setTimeout as sleep } from "node:timers/promises";

export async function withServer(handler, run) {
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

export async function withChrome(chrome, profile, url, run) {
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
    const pending = new Map();
    const listeners = new Set();
    socket.addEventListener("message", ({ data }) => {
      const message = JSON.parse(data);
      if (message.id !== undefined) {
        pending.get(message.id)?.resolve(message);
      } else {
        for (const listener of listeners) listener(message);
      }
    });
    function send(method, params = {}, sessionId) {
      signal.throwIfAborted();
      const requestId = ++id;
      const response = new Promise((resolve, reject) => {
        pending.set(requestId, { resolve, reject });
      });
      socket.send(JSON.stringify({ id: requestId, method, params, sessionId }));
      return response.finally(() => pending.delete(requestId));
    }
    async function command(method, params, sessionId) {
      const { result, error } = await send(method, params, sessionId);
      assert.ok(!error, `${method}: ${JSON.stringify(error)}`);
      return result;
    }
    signal.addEventListener("abort", () => {
      for (const { reject } of pending.values()) reject(signal.reason);
    }, { once: true });

    return await run({
      send,
      command,
      listen: (listener) => listeners.add(listener),
      signal,
    });
  } finally {
    socket?.close();
    if (browser.exitCode === null) browser.kill();
    await closed;
  }
}
