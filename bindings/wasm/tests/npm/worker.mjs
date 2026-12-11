import { createNormalizer } from "normalizer-tr";

self.onmessage = async ({ data: text }) => {
  const normalizer = await createNormalizer();
  try {
    self.postMessage({ text, outcome: normalizer.normalize(text) });
  } finally {
    normalizer.free();
  }
};
