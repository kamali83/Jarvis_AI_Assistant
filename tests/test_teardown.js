const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

function loadTeardown() {
  const ids = ["teardown-open", "teardown-dialog", "teardown-close", "teardown-refresh", "teardown-report"];
  const elements = Object.fromEntries(ids.map((id) => [id, {
    handlers: {},
    open: false,
    textContent: "",
    addEventListener(event, handler) { this.handlers[event] = handler; },
    click() { this.handlers.click?.(); },
    showModal() { this.open = true; },
    close() { this.open = false; },
  }]));
  const requests = [];
  const document = {
    scripts: [],
    images: [],
    forms: [],
    body: { innerText: "private note and chat text" },
    getElementById: (id) => elements[id] || null,
    querySelectorAll: () => [],
  };
  const window = {
    location: { href: "http://127.0.0.1:4700/?question=private-answer", origin: "http://127.0.0.1:4700", pathname: "/" },
    innerWidth: 1280,
    innerHeight: 720,
    performance: {
      getEntriesByType: () => [
        { name: "http://127.0.0.1:4700/chat?question=private-answer", initiatorType: "fetch" },
        { name: "https://unpkg.com/3d-force-graph.js?api_key=secret", initiatorType: "script" },
      ],
    },
    addEventListener() {},
  };
  const fetch = async (url) => {
    requests.push(url);
    return {
      ok: true,
      json: async () => ({
        mode: "observe_only",
        checks: { loopback_only: true, viewer_ready: true, notes_ready: true, graph_ready: true },
        providers_probed: false,
      }),
    };
  };
  const source = fs.readFileSync(path.join(__dirname, "../viewer/js/teardown.js"), "utf8");
  vm.runInNewContext(source, { window, document, fetch, URL });
  return { elements, requests, window, document };
}

test("local teardown summary reports metadata without page text or query data", async () => {
  const state = loadTeardown();
  state.elements["teardown-open"].click();
  await new Promise((resolve) => setImmediate(resolve));

  const report = JSON.parse(state.elements["teardown-report"].textContent);
  assert.equal(state.elements["teardown-dialog"].open, true);
  assert.equal(report.report_type, "local_jarvis_page_summary");
  assert.deepEqual(report.resources.external_hosts, ["unpkg.com"]);
  assert.equal(report.server.providers_probed, false);
  assert.equal(report.captured_user_content, false);
  assert.equal(report.screenshot_captured, false);
  assert.equal(state.requests.length, 1);
  assert.equal(state.requests[0], "/teardown/diag");
  assert.doesNotMatch(state.elements["teardown-report"].textContent, /private-answer|private note|api_key=secret/);
});
