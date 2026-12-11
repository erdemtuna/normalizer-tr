import { createNormalizer, type WasmInput } from "normalizer-tr";

const wasm: WasmInput = await WebAssembly.compile(new Uint8Array());
const normalizer = await createNormalizer(wasm);
normalizer.free();
