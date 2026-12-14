const assert = require("node:assert/strict");
const { promises: fs } = require("node:fs");
const { syncBuiltinESMExports } = require("node:module");
const { fileURLToPath, pathToFileURL } = require("node:url");

async function main() {
  const asset = require.resolve("normalizer-tr/wasm");
  const readFile = fs.readFile;
  const mode = process.argv[2] ?? "default";
  let reads = 0;
  const failure = Object.assign(new Error("WASM unavailable"), { code: "ENOENT" });
  fs.readFile = async (path, ...args) => {
    if (path instanceof URL && fileURLToPath(path) === asset) {
      if (++reads === 1 && mode === "default") throw failure;
    }
    return readFile(path, ...args);
  };
  syncBuiltinESMExports();

  const { createNormalizer, sourceRangeMapper } = await import("normalizer-tr");
  assert.equal(reads, 0);
  assert.deepEqual(sourceRangeMapper("🧪 25 TL")({ start: 5, end: 10 }), { start: 3, end: 8 });
  assert.equal(reads, 0);
  if (mode === "incompatible") {
    const emptyModule = new WebAssembly.Module(Uint8Array.of(0, 97, 115, 109, 1, 0, 0, 0));
    await assert.rejects(createNormalizer(emptyModule), TypeError);
    await assert.rejects(createNormalizer(await readFile(asset)), TypeError);
    return;
  }
  if (mode === "default") {
    const [first, second] = await Promise.allSettled([createNormalizer(), createNormalizer()]);
    assert.deepEqual(first, { status: "rejected", reason: failure });
    assert.deepEqual(second, first);
    assert.equal(reads, 1);
  }
  const url = pathToFileURL(asset);
  const [source, expectedReads] = {
    default: [undefined, 2],
    bytes: [mode === "bytes" ? await readFile(asset) : undefined, 0],
    "file-url": [url, 1],
    "file-string": [Promise.resolve(url.href), 1],
  }[mode];
  const instances = await Promise.all([createNormalizer(source), createNormalizer()]);
  try {
    for (const normalizer of instances) {
      const outcome = normalizer.normalize("25 TL");
      assert.equal(outcome.status, "ok");
      assert.equal(outcome.result.normalized_text, "yirmi beş Türk lirası");
    }
    assert.equal(reads, expectedReads);
    await assert.rejects(createNormalizer(Promise.reject(failure)), (error) => error === failure);
  } finally {
    for (const instance of instances) instance.free();
  }
}

main().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
