import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { copyFile, mkdir, mkdtemp, readdir, readFile, rm, writeFile } from "node:fs/promises";
import { extname, join, resolve, sep } from "node:path";
import { setTimeout as sleep } from "node:timers/promises";
import { build } from "vite";
import webpack from "webpack";
import { withChrome, withServer } from "../chrome-harness.mjs";

const [archive, chrome] = process.argv.slice(2).map((path) => resolve(path));
const registry = "https://registry.npmjs.org/";
const fixture = import.meta.dirname;
const prefix = "/nested/";
const mime = new Map([
  [".html", "text/html"],
  [".js", "text/javascript"],
  [".mjs", "text/javascript"],
  [".wasm", "application/wasm"],
]);

function run(bin, args, cwd = fixture) {
  const result = spawnSync(bin, args, { cwd, stdio: "inherit", timeout: 120_000 });
  if (result.error) throw result.error;
  assert.equal(result.status, 0, `Failed: ${bin} ${args.join(" ")}`);
}

function tool(bin, args, cwd) {
  run(process.execPath, [join(fixture, "node_modules", bin), ...args], cwd);
}

async function runWebpack(root, output) {
  const compiler = webpack({
    mode: "production",
    context: root,
    target: "web",
    entry: "./browser.mjs",
    output: { path: output, filename: "entry.js", publicPath: prefix },
    performance: { assetFilter: (name) => !name.endsWith(".wasm") },
  });
  try {
    await new Promise((accept, reject) =>
      compiler.run((error, stats) => {
        if (error) reject(error);
        else if (stats.hasErrors() || stats.hasWarnings()) reject(new Error(stats.toString("errors-warnings")));
        else accept();
      }),
    );
  } finally {
    await new Promise((accept, reject) => compiler.close((error) => (error ? reject(error) : accept())));
  }
  await writeFile(join(output, "index.html"), '<script type="module" src="./entry.js"></script>');
}

async function checkBrowser(dist, profile) {
  const files = await readdir(dist, { recursive: true });
  const wasmFiles = files.filter((file) => file.endsWith(".wasm"));
  assert.equal(wasmFiles.length, 1);
  for (const name of files.filter((file) => /\.m?js$/.test(file))) {
    assert.doesNotMatch(await readFile(join(dist, name), "utf8"), /node:fs|data:application\/wasm/);
  }

  const wasmRequests = [];
  await withServer(
    async (request, response) => {
      const path = new URL(request.url, "http://localhost").pathname;
      if (!path.startsWith(prefix)) return response.writeHead(404).end();
      const file = path === prefix ? "index.html" : path.slice(prefix.length);
      if (!files.includes(file.replaceAll("/", sep))) return response.writeHead(404).end();
      if (file.endsWith(".wasm")) wasmRequests.push(file);
      try {
        response
          .writeHead(200, {
            "Content-Type": mime.get(extname(file)),
            "Content-Security-Policy": "script-src 'self' 'wasm-unsafe-eval'; worker-src 'self'; connect-src 'self'",
          })
          .end(await readFile(join(dist, file)));
      } catch (error) {
        response.destroy(error);
      }
    },
    (origin) =>
      withChrome(chrome, profile, origin + prefix, async ({ send, signal }) => {
        async function evaluate(expression, starting = false) {
          const { error, result } = await send("Runtime.evaluate", {
            expression,
            returnByValue: true,
            awaitPromise: true,
          });
          if (starting && error?.message === "Execution context was destroyed.") return undefined;
          assert.ok(!error, JSON.stringify(error));
          assert.ok(!result.exceptionDetails, JSON.stringify(result.exceptionDetails));
          return result.result.value;
        }
        while ((await evaluate("globalThis.offset", true)) === undefined) await sleep(50, undefined, { signal });
        assert.equal(await evaluate("globalThis.offset"), 3);
        assert.deepEqual(wasmRequests, []);
        const { slice, outcome } = await evaluate("globalThis.runNormalization()");
        assert.equal(slice, "25 TL");
        assert.equal(outcome.status, "ok");
        assert.match(outcome.result.normalized_text, /yirmi beş Türk lirası/);
        assert.deepEqual(outcome.result.segments.find(({ kind }) => kind === "Money")?.range, { start: 5, end: 10 });
        assert.deepEqual(
          wasmRequests,
          wasmFiles.map((file) => file.replaceAll(sep, "/")),
        );
      }),
  );
}

await mkdir(resolve("target"), { recursive: true });
const work = await mkdtemp(resolve("target", "wasm-consumer-"));
try {
  const npm = process.env.npm_execpath;
  assert.ok(npm, "Use npm run test:consumer to supply the npm executable");
  await writeFile(join(work, "package.json"), '{"private":true,"type":"module"}');
  run(
    process.execPath,
    [
      npm,
      "install",
      "--no-audit",
      "--no-fund",
      "--ignore-scripts",
      "--no-package-lock",
      "--registry",
      registry,
      archive,
    ],
    work,
  );
  for (const name of ["node-smoke.cjs", "types.mts", "worker-types.mts", "browser.mjs", "worker.mjs"]) {
    await copyFile(join(fixture, name), join(work, name));
  }
  for (const mode of ["default", "bytes", "file-url", "file-string", "incompatible"]) {
    run(process.execPath, ["node-smoke.cjs", mode], work);
  }
  tool("publint/src/cli.js", [archive, "--strict"], work);
  tool(
    "@arethetypeswrong/cli/dist/index.js",
    [archive, "--profile", "esm-only", "--exclude-entrypoints", "./wasm"],
    work,
  );
  for (const [module, hostLib, types] of [
    ["NodeNext", [], ["node"]],
    ["ESNext", ["WebWorker"], []],
  ]) {
    const config = {
      compilerOptions: {
        noEmit: true,
        strict: true,
        target: "ES2024",
        module,
        moduleResolution: module === "NodeNext" ? "NodeNext" : "Bundler",
        lib: ["ES2024", ...hostLib],
        typeRoots: [join(fixture, "node_modules", "@types")],
        types,
      },
      files: ["types.mts", ...(hostLib.length ? ["worker-types.mts"] : [])],
    };
    await writeFile(join(work, "tsconfig.json"), JSON.stringify(config));
    tool("typescript/bin/tsc", [], work);
  }
  await writeFile(join(work, "index.html"), '<script type="module" src="./browser.mjs"></script>');
  const vite = join(work, "vite");
  await build({ root: work, configFile: false, base: prefix, worker: { format: "es" }, build: { outDir: vite } });
  await checkBrowser(vite, join(work, "vite-chrome"));
  const webpack = join(work, "webpack");
  await runWebpack(work, webpack);
  await checkBrowser(webpack, join(work, "webpack-chrome"));
  console.log("Packed npm consumer: Node ESM, TypeScript, Vite, webpack and Chromium module workers passed.");
} finally {
  await rm(work, { recursive: true, force: true });
}
