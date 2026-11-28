const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

function loadWorkflowUi() {
  const elements = {};
  const requests = [];
  const makeElement = () => ({
    textContent: "",
    value: "",
    hidden: false,
    disabled: false,
    dataset: {},
    attributes: {},
    children: [],
    addEventListener(_event, handler) { this.clickHandler = handler; },
    appendChild(child) { this.children.push(child); },
    setAttribute(name, value) { this.attributes[name] = value; },
    querySelector(selector) {
      if (selector === "[data-approval-id]") {
        return this.children.find((child) => child.dataset && child.dataset.approvalId) || null;
      }
      return null;
    },
  });
  for (const id of [
    "workflow-toggle", "workflow-panel", "workflow-task", "workflow-status", "workflow-results",
    "workflow-plan", "workflow-start", "workflow-approve", "workflow-cancel",
  ]) {
    elements[id] = makeElement();
  }
  elements["workflow-panel"].hidden = true;
  elements["workflow-start"].disabled = true;
  elements["workflow-approve"].hidden = true;
  elements["workflow-cancel"].disabled = true;

  const planned = {
    workflow_id: "wf-1",
    summary: "Search then draft",
    state: "planned",
    steps: [
      { id: "search", tool_id: "jarvis.vault.search", state: "pending", arguments: { query: "release" } },
      { id: "draft", tool_id: "google.gmail.create_draft_from_plan", state: "pending", arguments: { body: "<img src=x onerror=alert(1)>" } },
    ],
  };
  const awaiting = {
    ...planned,
    state: "awaiting_approval",
    pending_approval: { approval_id: "approval-1", summary: "Create Gmail draft to target" },
    steps: [
      { ...planned.steps[0], state: "completed", result: { matches: [{ excerpt: "release text" }] } },
      { ...planned.steps[1], state: "awaiting_approval", approval_arguments: { body: "<img src=x onerror=alert(1)>" } },
    ],
  };
  const completed = {
    ...awaiting,
    state: "completed",
    pending_approval: null,
    steps: [
      awaiting.steps[0],
      { ...awaiting.steps[1], state: "completed", result: { draft_id: "draft-1" } },
    ],
  };
  const fetch = async (url, options) => {
    const payload = JSON.parse(options.body);
    requests.push({ url, payload });
    const result = url === "/workflows/plan" ? planned : url === "/workflows/start" ? awaiting : completed;
    return { ok: true, json: async () => result };
  };
  const source = fs.readFileSync(path.join(__dirname, "../viewer/js/workflows.js"), "utf8");
  const window = {};
  vm.runInNewContext(source, {
    window,
    document: { getElementById: (id) => elements[id] || null, createElement: makeElement },
    fetch,
    JSON,
    String,
    Boolean,
  });
  return { elements, requests };
}

test("workflow UI previews a plan, starts only on click, and separately approves writes", async () => {
  const state = loadWorkflowUi();
  state.elements["workflow-task"].value = "Search release notes and prepare a draft";
  await state.elements["workflow-plan"].clickHandler();
  assert.equal(state.requests[0].url, "/workflows/plan");
  assert.equal(state.requests[0].payload.task, "Search release notes and prepare a draft");
  assert.equal(state.elements["workflow-start"].disabled, false);
  assert.equal(state.requests.length, 1);

  await state.elements["workflow-start"].clickHandler();
  assert.equal(state.requests[1].url, "/workflows/start");
  assert.equal(state.requests[1].payload.confirm, true);
  assert.equal(state.elements["workflow-approve"].hidden, false);
  assert.match(state.elements["workflow-results"].children[2].children[1].textContent, /<img src=x onerror=alert/);

  await state.elements["workflow-approve"].clickHandler();
  assert.equal(state.requests[2].url, "/workflows/approve");
  assert.equal(state.requests[2].payload.approval_id, "approval-1");
  assert.equal(state.requests[2].payload.confirm, true);
  assert.equal(state.elements["workflow-status"].textContent, "Workflow completed.");
});
