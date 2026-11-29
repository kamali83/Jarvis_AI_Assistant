const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

function loadGmailDraftUi() {
  const elements = {};
  const requests = [];
  const redirects = [];
  for (const id of [
    "gmail-toggle", "gmail-connect", "gmail-panel", "gmail-status", "gmail-to",
    "gmail-subject", "gmail-body", "gmail-preview-button", "gmail-confirm-button", "gmail-preview",
  ]) {
    elements[id] = {
      hidden: id === "gmail-panel" || id === "gmail-preview",
      disabled: id === "gmail-confirm-button",
      textContent: "",
      value: "",
      attributes: {},
      reportValidity: () => true,
      setAttribute(name, value) { this.attributes[name] = value; },
      addEventListener(_event, handler) { this.clickHandler = handler; },
    };
  }
  const fetch = async (url, options = {}) => {
    const payload = options.body ? JSON.parse(options.body) : null;
    requests.push({ url, payload });
    if (url === "/google/oauth/status") {
      return { ok: true, json: async () => ({ connected: false }) };
    }
    if (url === "/tools") {
      return {
        ok: true,
        json: async () => ({ tools: [{ id: "google.gmail.create_draft", enabled: true }] }),
      };
    }
    if (url === "/google/oauth/start") {
      return { ok: true, json: async () => ({ authorization_url: "https://accounts.google.com/authorize" }) };
    }
    if (payload.action === "preview") {
      return {
        ok: true,
        json: async () => ({
          tool_enabled: true,
          approval: { approval_id: "single-use-approval" },
          expires_in_seconds: 600,
          preview: payload,
        }),
      };
    }
    return { ok: true, json: async () => ({ draft_id: "draft-abc", status: "draft_created" }) };
  };
  const window = { addEventListener() {}, location: { assign: (url) => redirects.push(url) } };
  const source = fs.readFileSync(path.join(__dirname, "../viewer/js/google-drafts.js"), "utf8");
  vm.runInNewContext(source, {
    window,
    document: { getElementById: (id) => elements[id] || null },
    fetch,
    JSON,
    Boolean,
  });
  return { elements, requests, redirects };
}

test("Gmail UI requires preview then explicit confirmation and renders as text", async () => {
  const state = loadGmailDraftUi();
  await new Promise(setImmediate);
  assert.equal(state.elements["gmail-status"].textContent, "Gmail not connected");
  assert.equal(state.elements["gmail-confirm-button"].disabled, true);

  state.elements["gmail-to"].value = "person@example.com";
  state.elements["gmail-subject"].value = "Review";
  state.elements["gmail-body"].value = "<img src=x onerror=alert(1)>";
  await state.elements["gmail-preview-button"].clickHandler();
  assert.equal(state.elements["gmail-confirm-button"].disabled, false);
  assert.match(state.elements["gmail-preview"].textContent, /<img src=x onerror=alert\(1\)>/);
  assert.equal(state.elements["gmail-preview"].hidden, false);
  assert.equal(state.requests.filter((request) => request.payload?.action === "confirm").length, 0);

  await state.elements["gmail-confirm-button"].clickHandler();
  assert.equal(state.requests.at(-1).payload.action, "confirm");
  assert.equal(state.requests.at(-1).payload.approval_id, "single-use-approval");
  assert.equal(state.requests.at(-1).payload.confirm, true);
  assert.equal(state.elements["gmail-status"].textContent, "Draft saved · draft-abc");
  assert.equal(state.requests.some((request) => request.payload?.action === "send"), false);
});

test("Gmail connect action navigates only after user interaction", async () => {
  const state = loadGmailDraftUi();
  await state.elements["gmail-connect"].clickHandler();
  assert.deepEqual(state.redirects, ["https://accounts.google.com/authorize"]);
});
