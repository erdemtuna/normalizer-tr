import { engineVersion, examples } from "./examples.mjs";

/** @import { InspectableRecord, InspectedError, InspectedOutcome, NormalizeRequest, WorkerReply } from "./protocol.mjs" */

/**
 * @typedef {[label: string, value: string]} Field
 * @typedef {{ text: string, fields: Field[], lang?: string, description?: string }} RecordView
 */

/**
 * Returns the element `selector` matches, failing fast when the page markup and this script disagree.
 * @template {Element} T
 * @param {string} selector
 * @param {{ new (): T, prototype: T }} type
 * @returns {T}
 */
function required(selector, type) {
  const element = document.querySelector(selector);
  if (!(element instanceof type)) throw new TypeError(`The playground page is missing ${selector}.`);
  return element;
}

const input = required("#input", HTMLTextAreaElement);
const preset = required("#preset", HTMLSelectElement);
const byteCounter = required("#bytes", HTMLParagraphElement);
const source = required("#source", HTMLDivElement);
const sourceDetails = required("#source-details", HTMLDivElement);
const sourceSelection = required("#source-selection", HTMLDivElement);
const inspectorHint = required("#inspector-hint", HTMLParagraphElement);
const results = required(".policies", HTMLDivElement);
const panels = ["preserve", "reject", "fallback"].map((id) => required(`#${id}`, HTMLDivElement));
const policyNames = ["Preserve", "Reject", "Fallback"];
const status = required("#status", HTMLParagraphElement);
const startupHelp = required("#startup-help", HTMLParagraphElement);
const pendingResults = required("#pending-results", HTMLParagraphElement);
const retry = required("#retry", HTMLButtonElement);
const engineLabel = required("#engine-version", HTMLSpanElement);
const debounceMs = 180;
const workerTimeoutMs = 15_000;
const recordsPerBatch = 64;
const previewScalars = 96;
// MAX_INPUT_BYTES in the core; the binding still checks every request it receives.
const inputLimit = 32 * 1024;
const formattedLimit = inputLimit.toLocaleString("en");
const byteBuffer = new Uint8Array(inputLimit);
const encoder = new TextEncoder();
/** @type {WeakMap<HTMLButtonElement, { record: InspectableRecord, fields: Field[] }>} */
const recordsByButton = new WeakMap();
const before = document.createTextNode("");
const highlight = document.createElement("mark");
const after = document.createTextNode("");
source.append(before, highlight, after);
highlight.hidden = true;

/** @type {Worker | undefined} */
let worker;
let requestId = 0;
/** @type {number | undefined} */
let debounce;
/** @type {number | undefined} */
let timeout;
/** @type {NormalizeRequest | undefined} */
let pending;
/** @type {NormalizeRequest | undefined} */
let running;
// Hover and keyboard focus preview a record; a click or tap toggles the selection.
/** @type {HTMLButtonElement | undefined} */
let selectedButton;
/** @type {HTMLButtonElement | undefined} */
let hoveredButton;
/** @type {HTMLButtonElement | undefined} */
let focusedButton;
/** @type {HTMLButtonElement | undefined} */
let inspectedButton;
let displayedSource = "";
let overInputLimit = false;
let workerReady = false;
let hasResults = false;

/**
 * @template {keyof HTMLElementTagNameMap} Tag
 * @param {Tag} tag
 * @param {string} [text]
 * @param {string} [className]
 * @returns {HTMLElementTagNameMap[Tag]}
 */
function node(tag, text, className) {
  const element = document.createElement(tag);
  if (text !== undefined) element.textContent = text;
  if (className) element.className = className;
  return element;
}

/**
 * @param {string} state
 * @param {string} text
 */
function setStatus(state, text) {
  status.dataset.state = state;
  status.textContent = text;
  startupHelp.hidden = state !== "loading";
}

/** @param {boolean} pendingOutput */
function showPending(pendingOutput) {
  results.toggleAttribute("data-pending", pendingOutput);
  results.setAttribute("aria-busy", String(pendingOutput));
  pendingResults.hidden = !pendingOutput;
}

function clearResults(text = "") {
  hasResults = false;
  showPending(false);
  for (const panel of panels) panel.replaceChildren();
  setSource(text);
}

/** @param {string} text */
function setSource(text) {
  selectedButton?.setAttribute("aria-pressed", "false");
  inspectedButton?.removeAttribute("data-inspected");
  selectedButton = hoveredButton = focusedButton = inspectedButton = undefined;
  displayedSource = text;
  clearInspection();
  source.scrollTop = 0;
}

function clearInspection() {
  before.data = displayedSource;
  highlight.hidden = true;
  highlight.textContent = "";
  after.data = "";
  sourceDetails.replaceChildren();
  sourceSelection.replaceChildren();
  inspectorHint.hidden = false;
}

/**
 * @template {keyof HTMLElementTagNameMap} Tag
 * @param {Tag} tag
 * @param {string} text
 * @param {string} [className]
 */
function originalText(tag, text, className) {
  const element = node(tag, text, className);
  element.lang = "tr";
  element.dir = "auto";
  return element;
}

/** @param {string} text */
function previewEnd(text) {
  let end = 0;
  let remaining = previewScalars;
  for (const scalar of text) {
    if (remaining-- === 0) break;
    end += scalar.length;
  }
  return end;
}

/** @param {HTMLButtonElement} button */
function recordView(button) {
  const view = recordsByButton.get(button);
  if (!view) throw new Error("A record button lost its record.");
  return view;
}

/** @param {HTMLButtonElement} button */
function selectedSource(button) {
  const { start, end } = recordView(button).record.utf16;
  const selected = displayedSource.slice(start, end);
  const excerptEnd = previewEnd(selected);
  const truncated = excerptEnd < selected.length;
  return { start, end, selected, truncated, excerpt: truncated ? `${selected.slice(0, excerptEnd)}…` : selected };
}

function syncInspection() {
  inspect(hoveredButton ?? focusedButton ?? selectedButton);
}

/** @param {HTMLButtonElement | undefined} button */
function inspect(button) {
  if (button === inspectedButton) return;
  inspectedButton?.removeAttribute("data-inspected");
  inspectedButton = button;
  if (!button) {
    clearInspection();
    return;
  }
  button.setAttribute("data-inspected", "");
  inspectorHint.hidden = true;
  const { fields, record } = recordView(button);
  const { start, end, selected, truncated, excerpt } = selectedSource(button);
  before.data = displayedSource.slice(0, start);
  highlight.textContent = selected;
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
  details.append(
    node("dt", truncated ? "Original (preview)" : "Original text"),
    originalText("dd", excerpt, "original"),
  );
  for (const [label, value] of [...fields, ["UTF-8 bytes", `[${record.range.start}, ${record.range.end})`]]) {
    details.append(node("dt", label), node("dd", value));
  }
  sourceDetails.replaceChildren(details);
  sourceSelection.replaceChildren();
  if (truncated) {
    const full = node("details");
    full.append(node("summary", "Full selected source text"), originalText("p", selected, "source"));
    sourceSelection.append(full);
  }
}

/** @param {HTMLButtonElement | undefined} button */
function toggleSelection(button) {
  selectedButton?.setAttribute("aria-pressed", "false");
  selectedButton = button === selectedButton ? undefined : button;
  selectedButton?.setAttribute("aria-pressed", "true");
  syncInspection();
}

/**
 * @template {InspectableRecord} Item
 * @param {DocumentFragment} parent
 * @param {string} label
 * @param {Item[]} records
 * @param {(record: Item) => RecordView} describe
 * @param {boolean} [open]
 */
function appendRecords(parent, label, records, describe, open = true) {
  if (!records.length) return;
  const details = node("details");
  details.open = open;
  const list = node("ul", undefined, "record-list");
  details.append(node("summary", `${label} (${records.length})`), list);
  const more = records.length > recordsPerBatch ? node("button", undefined, "show-more") : null;
  let shown = 0;
  function showBatch() {
    const batch = document.createDocumentFragment();
    const end = Math.min(shown + recordsPerBatch, records.length);
    for (const record of records.slice(shown, end)) {
      const { text, fields, lang, description } = describe(record);
      const button = node("button", undefined, "record-button");
      button.type = "button";
      const title = node("span", text, "record-title");
      if (lang) title.lang = lang;
      button.append(title);
      if (description) button.append(node("span", description, "record-description"));
      button.setAttribute("aria-controls", "source-details");
      button.setAttribute("aria-pressed", "false");
      recordsByButton.set(button, { record, fields });
      const item = node("li");
      item.append(button);
      batch.append(item);
    }
    const first = batch.querySelector("button");
    list.append(batch);
    shown = end;
    if (more) {
      more.hidden = shown === records.length;
      more.textContent = `Show more ${label.toLowerCase()} (${records.length - shown} remaining)`;
    }
    return first;
  }
  if (more) {
    more.type = "button";
    more.addEventListener("click", () => showBatch()?.focus());
    details.append(more);
  }
  if (open) showBatch();
  else
    details.addEventListener("toggle", () => {
      if (details.open && shown === 0) showBatch();
    });
  parent.append(details);
}

/** @param {InspectedError} outcome */
function errorLabel(outcome) {
  return outcome.code === "LimitExceeded" ? `${outcome.code} (${outcome.limit})` : outcome.code;
}

/** @param {string} category */
function issueLabel(category) {
  return category === "Ambiguous" ? "Ambiguous reading" : category.replace(/([a-z])([A-Z])/g, "$1 $2");
}

/** @param {readonly unknown[]} issues */
function issueCount(issues) {
  return `${issues.length} ${issues.length === 1 ? "issue" : "issues"}`;
}

/** @param {InspectedOutcome} outcome */
function outcomeSummary(outcome) {
  if (outcome.status !== "ok") {
    return outcome.code === "Unresolved" ? `unresolved, ${issueCount(outcome.issues)}` : errorLabel(outcome);
  }
  const { complete, issues, fallback_used } = outcome.result;
  return [
    complete ? "complete" : "incomplete",
    issues.length ? issueCount(issues) : "",
    fallback_used ? "fallback used" : "",
  ]
    .filter(Boolean)
    .join(", ");
}

/**
 * @param {string} text
 * @param {string} tone
 */
function stateLabel(text, tone) {
  const label = node("p", text, "state");
  label.dataset.tone = tone;
  return label;
}

/**
 * Returns every inspectable record list; outcomes without a kind of record get an empty list.
 * @param {InspectedOutcome} outcome
 */
function outcomeRecords(outcome) {
  if (outcome.status === "ok") return outcome.result;
  return { segments: [], issues: outcome.code === "Unresolved" ? outcome.issues : [], fallbacks: [] };
}

/**
 * @param {HTMLElement} panel
 * @param {InspectedOutcome} outcome
 */
function render(panel, outcome) {
  const { segments, issues, fallbacks } = outcomeRecords(outcome);
  /** @type {Field[]} */
  const engineFields =
    outcome.status !== "ok" && outcome.code === "Unresolved" ? [["Engine message", outcome.message]] : [];
  const content = document.createDocumentFragment();
  if (outcome.status === "ok") {
    const { complete, fallback_used, normalized_text } = outcome.result;
    const label = complete ? "Complete" : "Incomplete";
    content.append(
      stateLabel(fallback_used ? `${label} · Fallback used` : label, complete ? "complete" : "unresolved"),
    );
    const spoken = node("p", normalized_text, "spoken");
    spoken.lang = "tr";
    spoken.dir = "auto";
    content.append(spoken);
  } else {
    const unresolved = outcome.code === "Unresolved";
    const explanation = unresolved ? `No output: review ${issueCount(issues)} below.` : outcome.message;
    content.append(stateLabel(errorLabel(outcome), unresolved ? "unresolved" : "error"), node("p", explanation));
  }

  appendRecords(content, "Issues", issues, ({ category, explanation }) => ({
    text: issueLabel(category),
    description: explanation,
    fields: [["Category", category], ["Explanation", explanation], ...engineFields],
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
  appendRecords(
    content,
    "Segments",
    segments,
    ({ text, kind, rule_id }) => {
      const hasText = Boolean(text.trim());
      return {
        text: hasText ? text : "Whitespace",
        lang: hasText ? "tr" : undefined,
        description: hasText ? undefined : kind,
        fields: [
          ["Kind", kind],
          ["Rule ID", rule_id],
        ],
      };
    },
    false,
  );
  panel.replaceChildren(content);
}

/** @param {string} message */
function fail(message) {
  clearTimeout(timeout);
  clearTimeout(debounce);
  worker?.terminate();
  worker = running = pending = undefined;
  workerReady = false;
  if (overInputLimit) return;
  if (!input.value) return;
  clearResults(input.value);
  setStatus("error", message);
  retry.hidden = false;
}

function startWorker() {
  const instance = new Worker(new URL("./worker.mjs", import.meta.url), { type: "module" });
  instance.addEventListener("message", (/** @type {MessageEvent<WorkerReply>} */ { data }) => {
    if (instance !== worker) return;
    if ("fatal" in data) {
      fail("The normalizer stopped. Restart it to try again.");
      return;
    }
    if (data.id !== running?.id) return;
    clearTimeout(timeout);
    workerReady = true;
    if (running.id === requestId) {
      setSource(running.input);
      for (const [index, outcome] of data.outcomes.entries()) {
        const panel = panels[index];
        if (panel) render(panel, outcome);
      }
      hasResults = true;
      showPending(false);
      const summary = data.outcomes.map((outcome, index) => `${policyNames[index]}: ${outcomeSummary(outcome)}.`);
      setStatus("ready", summary.join(" "));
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
    worker ??= startWorker();
    worker.postMessage(running);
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
  if (overInputLimit) {
    clearResults();
    setStatus("error", "LimitExceeded (Input): shorten the text to 32 KiB or less.");
    return;
  }
  if (!text) {
    clearResults();
    setStatus("empty", "Type Turkish text or pick an example.");
    return;
  }
  if (!hasResults) {
    setSource(text);
    setStatus(workerReady ? "pending" : "loading", workerReady ? "Normalizing…" : "Loading the normalizer…");
  }
  showPending(hasResults);
  debounce = setTimeout(() => {
    pending = { id, input: text };
    sendPending();
  }, debounceMs);
}

/** @param {HTMLButtonElement | undefined} button */
function setHovered(button) {
  hoveredButton = button;
  syncInspection();
}

/**
 * @param {EventTarget | null} target
 * @returns {HTMLButtonElement | undefined}
 */
function recordButton(target) {
  const button = target instanceof Element ? target.closest(".record-button") : null;
  return button instanceof HTMLButtonElement ? button : undefined;
}

results.addEventListener("pointerover", ({ target, pointerType }) => {
  // A tap fires pointerover before its click; the click selects, so skip the transient preview.
  if (pointerType === "touch" || !(target instanceof Element)) return;
  const button = recordButton(target);
  // Gaps inside a record list keep the preview so moving between adjacent records does not flicker.
  if (button || !target.closest(".record-list")) setHovered(button);
});
results.addEventListener("pointerleave", () => setHovered(undefined));
results.addEventListener("focusin", ({ target }) => {
  if (!(target instanceof HTMLButtonElement) || !target.matches(".record-button:focus-visible")) return;
  focusedButton = target;
  syncInspection();
});
results.addEventListener("focusout", ({ target }) => {
  if (target !== focusedButton) return;
  focusedButton = undefined;
  syncInspection();
});
results.addEventListener("click", ({ target }) => {
  const button = recordButton(target);
  if (button) toggleSelection(button);
});
document.addEventListener("keydown", (event) => {
  if (event.key === "Escape" && selectedButton) toggleSelection(selectedButton);
});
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

const [initialExample] = examples;
if (!initialExample) throw new Error("The playground build produced no examples.");
input.value = initialExample.text;
preset.value = initialExample.id;
engineLabel.textContent = `Engine ${engineVersion}`;
preset.disabled = input.disabled = false;
update();
