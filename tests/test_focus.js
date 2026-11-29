const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

function loadFocus(initialStatus) {
  const ids = [
    "focus-duration", "focus-topic", "focus-status", "focus-start", "focus-pause",
    "focus-resume", "focus-end", "focus-view-open", "focus-view", "focus-view-close",
    "focus-view-clock", "focus-view-topic", "focus-view-status", "focus-view-pause",
    "focus-view-resume", "focus-view-end",
  ];
  const elements = Object.fromEntries(ids.map((id) => [id, {
    attributes: {},
    disabled: false,
    handlers: {},
    open: false,
    textContent: "",
    value: id === "focus-duration" ? "25" : id === "focus-topic" ? "Write release notes" : "",
    addEventListener(event, handler) { this.handlers[event] = handler; },
    click() { if (!this.disabled) this.handlers.click?.(); },
    focus() { this.focused = true; },
    setAttribute(name, value) { this.attributes[name] = value; },
    showModal() { this.open = true; },
    close() {
      this.open = false;
      this.handlers.close?.();
    },
  }]));
  let state = initialStatus;
  const requests = [];
  const window = {
    setInterval(callback) { this.render = callback; return 1; },
    addEventListener() {},
  };
  const document = { getElementById: (id) => elements[id] || null };
  const fetch = async (url, options = {}) => {
    requests.push({ url, options });
    if (options.method === "POST") {
      const action = JSON.parse(options.body).action;
      state = action === "pause"
        ? { state: "paused", remaining_seconds: 45, topic: "Write release notes" }
        : state;
    }
    return { ok: true, json: async () => ({ ...state }) };
  };
  const source = fs.readFileSync(path.join(__dirname, "../viewer/js/focus.js"), "utf8");
  vm.runInNewContext(source, { window, document, fetch });
  return { elements, requests, ready: new Promise((resolve) => setImmediate(resolve)) };
}

test("focus view exposes the live timer, pause controls, and an accessible exit", async () => {
  const state = loadFocus({ state: "active", remaining_seconds: 90, topic: "Write release notes" });
  await state.ready;
  const { elements } = state;

  assert.equal(elements["focus-view-open"].disabled, false);
  elements["focus-view-open"].click();
  assert.equal(elements["focus-view"].open, true);
  assert.equal(elements["focus-view-open"].attributes["aria-expanded"], "true");
  assert.equal(elements["focus-view-clock"].textContent, "1:30");
  assert.equal(elements["focus-view-topic"].textContent, "Write release notes");

  elements["focus-view-pause"].click();
  await new Promise((resolve) => setImmediate(resolve));
  assert.equal(JSON.parse(state.requests.at(-1).options.body).action, "pause");
  assert.equal(elements["focus-view-clock"].textContent, "0:45");
  assert.equal(elements["focus-view-resume"].disabled, false);

  elements["focus-view-close"].click();
  assert.equal(elements["focus-view"].open, false);
  assert.equal(elements["focus-view-open"].attributes["aria-expanded"], "false");
  assert.equal(elements["focus-view-open"].focused, true);

  elements["focus-view-open"].click();
  const escape = { key: "Escape", preventDefault() { this.defaultPrevented = true; } };
  elements["focus-view"].handlers.keydown(escape);
  assert.equal(escape.defaultPrevented, true);
  assert.equal(elements["focus-view"].open, false);
  assert.equal(elements["focus-view-open"].attributes["aria-expanded"], "false");
});
