import { sourceRangeMapper } from "normalizer-tr";

globalThis.runNormalization = () =>
  new Promise((resolve, reject) => {
    const worker = new Worker(new URL("./worker.mjs", import.meta.url), { type: "module" });
    worker.onmessage = ({ data }) => {
      worker.terminate();
      const { text, ...result } = data;
      resolve({ ...result, slice: text.slice(3) });
    };
    worker.onerror = (error) => {
      worker.terminate();
      reject(error.message);
    };
    worker.postMessage("🧪 25 TL");
  });
globalThis.offset = sourceRangeMapper("🧪 25 TL")({ start: 5, end: 10 }).start;
