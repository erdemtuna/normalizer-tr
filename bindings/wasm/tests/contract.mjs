import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { join } from "node:path";
import { pathToFileURL } from "node:url";
import { checkBrowser } from "./worker-smoke.mjs";

const [bundle, inputs, outcomes, chrome] = process.argv.slice(2);
const readJson = async (path) => JSON.parse(await readFile(path, "utf8"));
const [{ createNormalizer, sourceRangeMapper }, cases, rows, wasm] = await Promise.all([
  import(pathToFileURL(join(bundle, "index.mjs")).href),
  readJson(inputs),
  readJson(outcomes),
  readFile(join(bundle, "generated", "normalizer_tr_bg.wasm")),
]);
const policyNames = { preserve: "Preserve", reject: "Reject", fallback: "Fallback" };
const map = new Map(cases.map((entry) => [entry.id, entry]));
const [normalizer, second] = await Promise.all([createNormalizer(wasm), createNormalizer()]);
second.free();
const browserOutcomes = {};

try {
  for (const { id, policy, outcome } of rows) {
    const { text, hint } = map.get(id);
    const hints = hint && [{
      ...hint,
      kind: hint.kind[0].toUpperCase() + hint.kind.slice(1),
    }];
    const actual = normalizer.normalize(text, { policy: policyNames[policy], hints });
    const label = `${id}/${policy}`;
    if (outcome.result) {
      assert.deepEqual(actual, { status: "ok", result: outcome.result }, label);
    } else {
      const { error: code, ...context } = outcome;
      const { message, ...error } = actual;
      assert.ok(message, label);
      assert.deepEqual(error, { status: "error", code, ...context }, label);
    }

    const toUtf16 = sourceRangeMapper(text);
    const records = actual.status === "ok"
      ? [...actual.result.segments, ...actual.result.issues, ...actual.result.fallbacks]
      : actual.issues ?? [];
    for (const record of records) {
      const { start, end } = toUtf16(record.range);
      if (record.kind === "Verbatim" || record.kind === "Unresolved") {
        assert.equal(text.slice(start, end), record.text, label);
      }
    }
    if (id === "browser:unicode") browserOutcomes[policy] = actual;
  }

  assert.deepEqual(normalizer.normalize("25 TL"), normalizer.normalize("25 TL", { policy: "Preserve" }));
  assert.equal(normalizer.normalize("25 TL", { policy: "Other" }).code, "InvalidOptions");
  assert.equal(normalizer.normalize("25 TL", { unknown: true }).code, "InvalidOptions");
  assert.equal(normalizer.normalize("\ud800").code, "InvalidInput");
  const toUtf16 = sourceRangeMapper("İ€🧪o\u0308");
  assert.deepEqual(toUtf16({ start: 5, end: 9 }), { start: 2, end: 4 });
  assert.deepEqual(toUtf16({ start: 9, end: 12 }), { start: 4, end: 6 });
  assert.throws(() => toUtf16({ start: 7, end: 9 }), RangeError);
  assert.throws(() => toUtf16({ start: 9, end: 5 }), RangeError);
  assert.throws(() => toUtf16({ start: 9, end: 13 }), RangeError);
  assert.throws(() => sourceRangeMapper("\udc00"), TypeError);
  console.log(`Native/WASM parity: ${rows.length} outcomes (${cases.length} inputs, 3 policies).`);

  if (chrome) {
    const source = map.get("browser:unicode").text;
    await checkBrowser(bundle, chrome, source, browserOutcomes);
  }
} finally {
  normalizer.free();
}
