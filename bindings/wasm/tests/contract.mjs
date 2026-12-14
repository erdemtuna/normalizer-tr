import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { join } from "node:path";
import { pathToFileURL } from "node:url";
import { checkBrowser } from "./worker-smoke.mjs";

const [bundle, inputs, outcomes, chrome, installed] = process.argv.slice(2);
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
const packed = installed ? await import(pathToFileURL(installed).href) : undefined;
const installedNormalizer = await packed?.createNormalizer();

try {
  const loadFailure = new Error("later loader failed");
  await assert.rejects(createNormalizer(Promise.reject(loadFailure)), (error) => error === loadFailure);
  const reused = await createNormalizer(Promise.resolve(new Uint8Array()));
  reused.free();

  for (const { id, policy, outcome } of rows) {
    const { text, hint } = map.get(id);
    const hints = hint && [
      {
        ...hint,
        kind: hint.kind[0].toUpperCase() + hint.kind.slice(1),
      },
    ];
    const actual = normalizer.normalize(text, { policy: policyNames[policy], hints });
    const label = `${id}/${policy}`;
    if (installedNormalizer) {
      assert.deepEqual(installedNormalizer.normalize(text, { policy: policyNames[policy], hints }), actual, label);
    }
    if (outcome.result) {
      assert.deepEqual(actual, { status: "ok", result: outcome.result }, label);
    } else {
      const { error: code, ...context } = outcome;
      const { message, ...error } = actual;
      assert.ok(message, label);
      assert.deepEqual(error, { status: "error", code, ...context }, label);
    }

    const toUtf16 = sourceRangeMapper(text);
    const records =
      actual.status === "ok"
        ? [...actual.result.segments, ...actual.result.issues, ...actual.result.fallbacks]
        : (actual.issues ?? []);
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
  const circular = {};
  circular.hints = [circular];
  for (const options of [{ hints: [{ start: 0n }] }, circular, { toJSON: () => undefined }]) {
    assert.equal(normalizer.normalize("25 TL", options).code, "InvalidOptions");
  }
  await checkPreflight(normalizer);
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
  installedNormalizer?.free();
}

async function checkPreflight(normalizer) {
  const api = await import(pathToFileURL(join(bundle, "generated", "normalizer_tr.js")).href);
  const { memory } = await api.default();
  const { input, hints } = JSON.parse(api.preflight_limits());
  const hint = { start: 0, end: 2, kind: "Cardinal" };
  const multibyte = "ö".repeat(Math.floor(input.max / 2) + 1);
  const oversizedHints = Array(hints.max * 256).fill(hint);

  const before = memory.buffer.byteLength;
  assert.deepEqual(normalizer.normalize("x".repeat(input.max * 256)), input.outcome);
  assert.deepEqual(normalizer.normalize(multibyte, { hints: oversizedHints }), input.outcome);
  assert.deepEqual(normalizer.normalize("25 TL", { hints: oversizedHints }), hints.outcome);
  const hugeKind = { hints: [{ ...hint, kind: "x".repeat(8 * 1024 * 1024) }] };
  assert.deepEqual(normalizer.normalize("25 TL", hugeKind), {
    status: "error",
    code: "InvalidOptions",
    message: "Options JSON exceeds the size limit.",
  });
  assert.equal(memory.buffer.byteLength, before, "preflight rejections must not grow WASM memory");

  const address = "a@b.com";
  const addresses = Array(hints.max).fill(address).join(" ");
  const prefix = `${"x".repeat(input.max - addresses.length - 1)} `;
  const maximalOptions = {
    policy: "Preserve",
    hints: Array.from({ length: hints.max }, (_, i) => {
      const start = prefix.length + i * (address.length + 1);
      return { start, end: start + address.length, kind: "Electronic" };
    }),
  };
  assert.equal(normalizer.normalize(prefix + addresses, maximalOptions).status, "ok");

  const raw = new api.WasmNormalizer();
  try {
    assert.deepEqual(JSON.parse(raw.normalize(multibyte, "{}")), input.outcome);
    const options = JSON.stringify({ hints: Array(hints.max + 1).fill(hint) });
    assert.deepEqual(JSON.parse(raw.normalize("25 TL", options)), hints.outcome);
    const smallInvalid = { hints: [{ ...hint, kind: "Invalid" }] };
    assert.deepEqual(
      normalizer.normalize("25 TL", smallInvalid),
      JSON.parse(raw.normalize("25 TL", JSON.stringify(smallInvalid))),
    );
  } finally {
    raw.free();
  }
}
