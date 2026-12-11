const assert = require("node:assert/strict");
const { promises: fs } = require("node:fs");
const { syncBuiltinESMExports } = require("node:module");
const { fileURLToPath } = require("node:url");

async function main() {
  const asset = require.resolve("normalizer-tr/wasm");
  const readFile = fs.readFile;
  const explicit = process.argv.includes("--explicit");
  let reads = 0;
  const failure = Object.assign(new Error("WASM unavailable"), { code: "ENOENT" });
  fs.readFile = async (path, ...args) => {
    if (path instanceof URL && fileURLToPath(path) === asset && ++reads === 1) throw failure;
    return readFile(path, ...args);
  };
  syncBuiltinESMExports();

  const { createNormalizer, sourceRangeMapper } = await import("normalizer-tr");
  assert.equal(reads, 0);
  assert.deepEqual(sourceRangeMapper("🧪 25 TL")({ start: 5, end: 10 }), { start: 3, end: 8 });
  assert.equal(reads, 0);
  const source = explicit ? await readFile(asset) : undefined;
  if (!explicit) {
    const [first, second] = await Promise.allSettled([createNormalizer(), createNormalizer()]);
    assert.deepEqual(first, { status: "rejected", reason: failure });
    assert.deepEqual(second, first);
    assert.equal(reads, 1);
  }
  const instances = await Promise.all([createNormalizer(source), createNormalizer()]);
  try {
    for (const normalizer of instances) {
      const outcome = normalizer.normalize("25 TL");
      assert.equal(outcome.status, "ok");
      assert.equal(outcome.result.normalized_text, "yirmi beş Türk lirası");
    }
    assert.equal(reads, explicit ? 0 : 2);
    await assert.rejects(createNormalizer(Promise.reject(failure)), (error) => error === failure);
  } finally {
    for (const instance of instances) instance.free();
  }
}

main().catch((error) => { console.error(error); process.exitCode = 1; });
