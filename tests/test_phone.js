const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

function loadPhone() {
  const elements = {};
  const requests = [];
  const ids = ["phone-config-status", "phone-call-id", "phone-check-status", "phone-result"];
  ids.forEach((id) => {
    elements[id] = {
      disabled: false,
      handlers: {},
      textContent: "",
      value: "",
      addEventListener(event, handler) { this.handlers[event] = handler; },
    };
  });
  const fetch = async (url) => {
    requests.push(url);
    if (url === "/phone/status") {
      return { ok: true, json: async () => ({ configured: true, destination_hint: "…0101" }) };
    }
    return {
      ok: true,
      json: async () => ({ call_id: "call_123", call_status: "ongoing", duration_ms: 12000 }),
    };
  };
  const window = { addEventListener() {} };
  const source = fs.readFileSync(path.join(__dirname, "../viewer/js/phone.js"), "utf8");
  vm.runInNewContext(source, { window, document: { getElementById: (id) => elements[id] || null }, fetch });
  return { elements, requests, window };
}

test("Retell status UI queries provider only after valid user call ID submission", async () => {
  const state = loadPhone();
  await new Promise((resolve) => setImmediate(resolve));
  assert.match(state.elements["phone-config-status"].textContent, /…0101/);
  assert.deepEqual(state.requests, ["/phone/status"]);

  state.elements["phone-call-id"].value = "bad/call-id";
  await state.window.JarvisPhone.checkCallStatus();
  assert.match(state.elements["phone-result"].textContent, /valid Retell call ID/);
  assert.deepEqual(state.requests, ["/phone/status"]);

  state.elements["phone-call-id"].value = "call_123";
  await state.window.JarvisPhone.checkCallStatus();
  assert.equal(state.requests[1], "/phone/calls/call_123");
  assert.equal(state.elements["phone-result"].textContent, "ongoing · 12s");
});
