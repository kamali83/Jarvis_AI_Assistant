const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

function loadChat() {
  const listeners = {};
  const spoken = [];
  const statuses = [];
  let revealedSources = 0;
  const elements = {
    "ask-form": { addEventListener: (_event, handler) => { elements.submit = handler; } },
    "ask-input": { value: "" },
    "answer-card": { classList: { add() {} } },
    "answer-text": { textContent: "" },
    "answer-meta": { textContent: "" },
    "agent-responses": { textContent: "", classList: { toggle() {} }, appendChild() {} },
    "agent-options": { classList: { add() {} } },
    "synthesize-toggle": { checked: false },
    "status-line": {
      textContent: "",
      classList: { toggle(_name, active) { statuses.push({ active, text: elements["status-line"].textContent }); } },
    },
  };
  const window = {
    addEventListener: (event, handler) => { listeners[event] = handler; },
    JarvisGalaxy: {
      graphData: { nodes: [{}, {}, {}, {}] },
      revealSources() { revealedSources += 1; },
    },
    JarvisVoice: {
      speak: (line) => spoken.push(line),
      getSpeechLanguage: () => "en-GB",
    },
  };
  const fetch = async (url) => {
    if (url === "/agents") {
      return { ok: true, json: async () => ({ synthesis_available: false }) };
    }
    return {
      ok: true,
      json: async () => ({ answer: "A concise butler reply.", nodes: [] }),
    };
  };
  const source = fs.readFileSync(path.join(__dirname, "../viewer/js/chat.js"), "utf8");
  vm.runInNewContext(source, {
    window,
    document: { getElementById: (id) => elements[id] || null },
    fetch,
    Math,
    Array,
  });
  return { window, listeners, elements, spoken, statuses, get revealedSources() { return revealedSources; } };
}

test("boot greeting uses the live graph node count and speaks the required line", () => {
  const state = loadChat();
  state.listeners.DOMContentLoaded();

  assert.equal(
    state.elements["answer-text"].textContent,
    "Good evening, sir. 4 notes indexed, all present and accounted for."
  );
  assert.equal(state.spoken[0], state.elements["answer-text"].textContent);
});

test("small-talk answer is spoken without moving the galaxy camera", async () => {
  const state = loadChat();
  await state.window.JarvisChat.submitQuestion("tell me a joke");

  assert.equal(state.elements["answer-text"].textContent, "A concise butler reply.");
  assert.equal(state.revealedSources, 0);
  assert.deepEqual(state.spoken, ["A concise butler reply."]);
  assert.ok(state.statuses.some((status) => status.text === "● thinking…" && status.active));
});
