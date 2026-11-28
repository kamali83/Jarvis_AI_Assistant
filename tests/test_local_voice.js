const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

function loadLocalVoice(status) {
  const toggle = {
    checked: true,
    disabled: true,
  };
  const label = { textContent: "" };
  const requests = [];
  const fetch = async (url) => {
    requests.push(url);
    return { ok: true, json: async () => status };
  };
  const window = { addEventListener() {} };
  const source = fs.readFileSync(path.join(__dirname, "../viewer/js/local-voice.js"), "utf8");
  vm.runInNewContext(source, {
    window,
    document: {
      getElementById(id) {
        return id === "local-whisper-toggle" ? toggle : id === "local-voice-status" ? label : null;
      },
    },
    fetch,
  });
  return { window, toggle, label, requests };
}

test("local Whisper mode enables only when a worker is ready", async () => {
  const state = loadLocalVoice({ ready: true, worker_running: true, worker_state_available: true });
  await state.window.JarvisLocalVoice.refreshStatus();

  assert.equal(state.toggle.disabled, false);
  assert.equal(state.toggle.checked, true);
  assert.match(state.label.textContent, /recognized text still follows/);
  assert.deepEqual(state.requests, ["/voice/status", "/voice/status"]);
});

test("local Whisper UI exposes only languages advertised by the verified worker", async () => {
  const state = loadLocalVoice({
    ready: true,
    worker_running: true,
    worker_state_available: true,
    supported_languages: ["en", "es", "fr"],
  });
  await state.window.JarvisLocalVoice.refreshStatus();

  assert.equal(state.window.JarvisLocalVoice.supportsLanguage("es-ES"), true);
  assert.equal(state.window.JarvisLocalVoice.supportsLanguage("fr-FR"), true);
  assert.equal(state.window.JarvisLocalVoice.supportsLanguage("ar-SA"), false);
  assert.match(state.label.textContent, /en, es, fr/);
});

test("local Whisper mode remains disabled until the worker has a private state file", async () => {
  const state = loadLocalVoice({ ready: false, worker_running: false, worker_state_available: false });
  await state.window.JarvisLocalVoice.refreshStatus();

  assert.equal(state.toggle.disabled, true);
  assert.equal(state.toggle.checked, false);
  assert.match(state.label.textContent, /Python 3.12 voice worker/);
  assert.equal(JSON.stringify(state).includes("worker-token-"), false);
});
