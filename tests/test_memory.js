const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

function loadMemoryUi() {
  const elements = {};
  const requests = [];
  const makeElement = () => ({
    textContent: "",
    value: "",
    checked: false,
    disabled: false,
    hidden: false,
    className: "",
    maxLength: 0,
    dataset: {},
    children: [],
    addEventListener(_event, handler) { this.clickHandler = handler; },
    append(...children) { this.children.push(...children); },
    appendChild(child) { this.children.push(child); },
    setAttribute() {},
  });
  const ids = [
    "memory-toggle", "memory-panel", "memory-status", "memory-enabled", "memory-cloud-context",
    "memory-retention", "memory-consent", "memory-cloud-consent", "memory-sensitive-consent",
    "memory-text", "memory-type", "memory-list", "memory-save-settings", "memory-save", "memory-clear-all",
  ];
  ids.forEach((id) => { elements[id] = makeElement(); });
  elements["memory-panel"].hidden = true;
  const fetch = async (url, options = {}) => {
    const payload = options.body ? JSON.parse(options.body) : null;
    requests.push({ url, payload });
    if (url === "/memory/status") {
      return { ok: true, json: async () => ({ enabled: false, allow_cloud_context: false, retention_days: 90, count: 1, secure_keyring_backend_supported: true }) };
    }
    if (url === "/memory") {
      return {
        ok: true,
        json: async () => ({ items: [{
          id: "memory-id",
          memory_type: "preference",
          text: "<img src=x onerror=alert(1)>",
          created_at: 1,
          expires_at: 2,
        }] }),
      };
    }
    return { ok: true, json: async () => ({ ok: true, count: 1 }) };
  };
  const window = { addEventListener() {}, confirm: () => true };
  const source = fs.readFileSync(path.join(__dirname, "../viewer/js/memory.js"), "utf8");
  vm.runInNewContext(source, {
    window,
    document: { getElementById: (id) => elements[id] || null, createElement: makeElement },
    fetch,
    JSON,
    Boolean,
    Number,
    String,
    Date,
  });
  return { elements, requests };
}

test("memory is opt-in and user content is rendered as text", async () => {
  const state = loadMemoryUi();
  await new Promise(setImmediate);
  assert.equal(state.elements["memory-enabled"].checked, false);
  assert.equal(state.requests.some((request) => request.url === "/memory"), false);

  await state.elements["memory-toggle"].clickHandler();
  await new Promise(setImmediate);
  assert.equal(state.requests.some((request) => request.url === "/memory"), true);
  const memoryList = state.elements["memory-list"];
  assert.equal(memoryList.children.length, 1);
  const card = memoryList.children[0];
  const editor = card.children[1];
  assert.equal(editor.value, "<img src=x onerror=alert(1)>");
  assert.equal(editor.innerHTML, undefined);
});
