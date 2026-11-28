const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

test("chat submits only an explicit rating for the latest answer", async () => {
  const elements = {};
  const requests = [];
  const element = () => ({
    textContent: "",
    value: "",
    hidden: false,
    disabled: false,
    checked: false,
    classList: { add() {}, toggle() {} },
    addEventListener(event, handler) { this[`on${event}`] = handler; },
    appendChild() {},
  });
  [
    "ask-form", "ask-input", "answer-card", "answer-text", "answer-meta", "answer-feedback",
    "feedback-status", "feedback-helpful", "feedback-not-helpful", "agent-responses", "agent-options",
    "synthesize-toggle", "status-line",
  ].forEach((id) => { elements[id] = element(); });
  elements["answer-feedback"].hidden = true;

  const fetch = async (url, options = {}) => {
    if (url === "/agents") return { ok: true, json: async () => ({ synthesis_available: false }) };
    const payload = JSON.parse(options.body);
    requests.push({ url, payload });
    if (url === "/chat") {
      return {
        ok: true,
        json: async () => ({ answer: "Grounded answer", nodes: [1], feedback_id: "f".repeat(32) }),
      };
    }
    return { ok: true, json: async () => ({ ok: true }) };
  };
  const window = {
    JarvisGalaxy: { graphData: { nodes: [{}, {}] }, revealSources() {} },
    JarvisVoice: { getSpeechLanguage: () => "es-ES", speak() {} },
    addEventListener() {},
  };
  const source = fs.readFileSync(path.join(__dirname, "../viewer/js/chat.js"), "utf8");
  vm.runInNewContext(source, {
    window,
    document: { getElementById: (id) => elements[id] || null },
    fetch,
    Math,
    Array,
  });

  await window.JarvisChat.submitQuestion("Why did the release slip?");
  assert.equal(requests[0].payload.language, "es-ES");
  assert.equal(elements["answer-feedback"].hidden, false);
  await elements["feedback-helpful"].onclick();

  assert.deepEqual(requests[1], {
    url: "/feedback",
    payload: { feedback_id: "f".repeat(32), rating: "helpful" },
  });
  assert.match(elements["feedback-status"].textContent, /Thank you/);
});
