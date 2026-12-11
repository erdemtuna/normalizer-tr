import { examples } from "./examples.mjs";

const input = document.getElementById("input");
const preset = document.getElementById("preset");
const byteCounter = document.getElementById("bytes");
const source = document.getElementById("source");
const sourceDetails = document.getElementById("source-details");
const results = document.querySelector(".policies");
const panels = ["preserve", "reject", "fallback"].map((id) => document.getElementById(id));
const status = document.getElementById("status");
const retry = document.getElementById("retry");
const debounceMs = 180;
const workerTimeoutMs = 15_000;
// MAX_INPUT_BYTES in the core; the binding still checks every request it receives.
const inputLimit = 32 * 1024;
const formattedLimit = inputLimit.toLocaleString("en");
const byteBuffer = new Uint8Array(inputLimit);
const encoder = new TextEncoder();
const recordsByButton = new WeakMap();
const before = document.createTextNode("");
const highlight = document.createElement("mark");
const after = document.createTextNode("");
source.append(before, highlight, after);
highlight.hidden = true;

let worker;
let requestId = 0;
let debounce;
let timeout;
let pending;
let running;
let activeButton;
let displayedSource = "";
let overInputLimit = false;

function node(tag, text, className) {
  const element = document.createElement(tag);
  if (text !== undefined) element.textContent = text;
  if (className) element.className = className;
  return element;
}

function setStatus(text, error = false) {
  status.textContent = text;
  status.toggleAttribute("data-error", error);
}

function setSource(text) {
  activeButton?.removeAttribute("aria-current");
  activeButton = undefined;
  displayedSource = text;
  before.data = text;
  highlight.hidden = true;
  highlight.textContent = "";
  after.data = "";
  source.scrollTop = 0;
  sourceDetails.replaceChildren();
}

function inspect(button) {
  const entry = recordsByButton.get(button);
  if (!entry || button === activeButton) return;
  const { record, fields } = entry;
  activeButton?.removeAttribute("aria-current");
  activeButton = button;
  button.setAttribute("aria-current", "true");

  const { start, end } = record.utf16;
  before.data = displayedSource.slice(0, start);
  highlight.textContent = displayedSource.slice(start, end);
  highlight.hidden = false;
  after.data = displayedSource.slice(end);
  // Scroll the preview, not the page, so pointer and keyboard focus stay on the record.
  const firstLine = highlight.getClientRects()[0];
  if (firstLine) {
    const viewport = source.getBoundingClientRect();
    if (firstLine.top < viewport.top || firstLine.bottom > viewport.bottom) {
      source.scrollTop += firstLine.top - viewport.top;
    }
  }

  const details = node("dl");
  for (const [label, value] of [
    ...fields,
    ["UTF-8 bytes", `[${record.range.start}, ${record.range.end})`],
  ]) {
    details.append(node("dt", label), node("dd", value));
  }
  sourceDetails.replaceChildren(details);
}

function appendRecords(parent, label, records, describe, open = true) {
  if (!records?.length) return;
  const details = node("details");
  details.open = open;
  const list = node("ul");
  for (const record of records) {
    const { text, fields, lang } = describe(record);
    const button = node("button", text);
    button.type = "button";
    if (lang) button.lang = lang;
    button.setAttribute("aria-controls", "source-details");
    recordsByButton.set(button, { record, fields });
    const item = node("li");
    item.append(button);
    list.append(item);
  }
  details.append(node("summary", `${label} (${records.length})`), list);
  parent.append(details);
}

function errorLabel(outcome) {
  return outcome.limit ? `${outcome.code} (${outcome.limit})` : outcome.code;
}

function render(panel, outcome) {
  const ok = outcome.status === "ok";
  const { segments, issues, fallbacks } = ok ? outcome.result : outcome;
  const content = document.createDocumentFragment();
  if (ok) {
    const { complete, fallback_used, normalized_text } = outcome.result;
    const label = complete ? "Complete" : "Incomplete";
    content.append(node("p", fallback_used ? `${label} · Fallback used` : label,
      complete ? "state" : "state warning"));
    const spoken = node("p", normalized_text, "spoken");
    spoken.lang = "tr";
    spoken.dir = "auto";
    content.append(spoken);
  } else {
    content.append(node("p", errorLabel(outcome), "state warning"), node("p", outcome.message));
  }

  appendRecords(content, "Issues", issues, ({ category, explanation }) => ({
    text: category,
    fields: [["Category", category], ["Explanation", explanation]],
  }));
  appendRecords(content, "Fallback details", fallbacks, (record) => ({
    text: `${record.attempted_class} · ${record.strategy}`,
    fields: [
      ["Attempted class", record.attempted_class],
      ["Strategy", record.strategy],
      ["Original issue", record.original_category ?? "None"],
      ["Reason", record.reason],
    ],
  }));
  appendRecords(content, "Segments", segments, ({ text, kind, rule_id }) => {
    const hasText = Boolean(text.trim());
    return {
      text: hasText ? text : kind,
      lang: hasText ? "tr" : undefined,
      fields: [["Kind", kind], ["Rule ID", rule_id]],
    };
  }, false);
  panel.replaceChildren(content);
}

function fail(message) {
  clearTimeout(timeout);
  clearTimeout(debounce);
  worker?.terminate();
  worker = running = pending = undefined;
  if (overInputLimit) return;
  setStatus(message, true);
  retry.hidden = false;
}

function startWorker() {
  const instance = new Worker(new URL("./worker.mjs", import.meta.url), { type: "module" });
  instance.addEventListener("message", ({ data }) => {
    if (instance !== worker) return;
    if (data.fatal) {
      fail("The normalizer stopped. Restart it to try again.");
      return;
    }
    if (data.id !== running?.id) return;
    clearTimeout(timeout);
    if (running.id === requestId) {
      data.outcomes.forEach((outcome, index) => render(panels[index], outcome));
      setStatus("Policy results updated.");
    }
    running = undefined;
    sendPending();
  });
  for (const type of ["error", "messageerror"]) {
    instance.addEventListener(type, () => {
      if (instance === worker) fail("The browser could not run the normalizer. Restart it to try again.");
    });
  }
  return instance;
}

function sendPending() {
  if (running || !pending) return;
  running = pending;
  pending = undefined;
  try {
    (worker ??= startWorker()).postMessage(running);
    timeout = setTimeout(() => fail("Normalization timed out. Restart the worker to try again."), workerTimeoutMs);
  } catch (error) {
    console.error("Could not send input to the normalizer worker:", error);
    fail("The browser could not start the normalizer. Restart it to try again.");
  }
}

function update() {
  const id = ++requestId;
  const text = input.value;
  const { read, written } = encoder.encodeInto(text, byteBuffer);
  overInputLimit = read < text.length;
  byteCounter.textContent = `${overInputLimit ? `>${formattedLimit}` : written.toLocaleString("en")} / ${formattedLimit} UTF-8 bytes`;

  clearTimeout(debounce);
  pending = undefined;
  retry.hidden = true;
  for (const panel of panels) panel.replaceChildren();
  setSource(overInputLimit ? "" : text);
  if (overInputLimit) {
    setStatus("LimitExceeded (Input): shorten the text to 32 KiB or less.", true);
    return;
  }
  setStatus("Normalizing…");
  debounce = setTimeout(() => {
    pending = { id, input: text };
    sendPending();
  }, debounceMs);
}

for (const event of ["pointerover", "focusin", "click"]) {
  results.addEventListener(event, ({ target }) => {
    const button = target.closest("button");
    if (button) inspect(button);
  });
}
preset.append(new Option("Custom text", ""), ...examples.map(({ label, id }) => new Option(label, id)));
preset.addEventListener("change", () => {
  const example = examples.find(({ id }) => id === preset.value);
  if (example) {
    input.value = example.text;
    update();
  }
});
input.addEventListener("input", () => {
  preset.value = "";
  update();
});
retry.addEventListener("click", () => {
  input.focus();
  update();
});

input.value = examples[0].text;
preset.value = examples[0].id;
preset.disabled = input.disabled = false;
update();
