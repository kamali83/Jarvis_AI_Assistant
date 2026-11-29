/* User-started, bounded workflow plans with per-write approvals. */
(function () {
  const toggleBtn = document.getElementById("workflow-toggle");
  const panel = document.getElementById("workflow-panel");
  const taskInput = document.getElementById("workflow-task");
  const statusEl = document.getElementById("workflow-status");
  const resultsEl = document.getElementById("workflow-results");
  const planBtn = document.getElementById("workflow-plan");
  const startBtn = document.getElementById("workflow-start");
  const approveBtn = document.getElementById("workflow-approve");
  const cancelBtn = document.getElementById("workflow-cancel");
  const i18n = window.JarvisI18n;
  let workflowId = null;
  let currentState = "idle";

  function t(key, fallback, values = {}) {
    return i18n ? i18n.t(key, fallback, values) : fallback.replace(/\{\{([A-Za-z]+)\}\}/g, (_match, name) => String(values[name] ?? ""));
  }

  function setStatus(text) {
    if (statusEl && i18n) i18n.setPlainText(statusEl, text || "");
    else if (statusEl) statusEl.textContent = text || "";
  }

  function setStatusKey(key, fallback, values = {}) {
    if (i18n) i18n.setText(statusEl, key, fallback, values);
    else if (statusEl) statusEl.textContent = t(key, fallback, values);
  }

  async function requestJson(url, payload) {
    const response = await fetch(url, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || t("workflow.requestFailed", "Workflow request failed."));
    return data;
  }

  function render(state) {
    workflowId = state.workflow_id;
    currentState = state.state;
    resultsEl.textContent = "";
    const summary = document.createElement("p");
    summary.textContent = `${state.summary || t("workflow.summary", "Workflow")} · ${state.state}`;
    resultsEl.appendChild(summary);

    (state.steps || []).forEach((step, index) => {
      const card = document.createElement("section");
      const heading = document.createElement("p");
      heading.textContent = `${index + 1}. ${step.tool_id} · ${step.state}`;
      card.appendChild(heading);

      const args = step.approval_arguments || step.arguments;
      const argsView = document.createElement("pre");
      argsView.className = "workflow-step";
      argsView.textContent = JSON.stringify(args, null, 2);
      card.appendChild(argsView);

      if (step.result) {
        const resultView = document.createElement("pre");
        resultView.className = "workflow-step";
        resultView.textContent = JSON.stringify(step.result, null, 2);
        card.appendChild(resultView);
      }
      resultsEl.appendChild(card);
    });

    if (state.pending_approval) {
      const warning = document.createElement("p");
      warning.dataset.approvalId = state.pending_approval.approval_id;
      if (i18n) {
        i18n.setText(warning, "workflow.approval", "Approval required: {{summary}}. Review the step inputs above.", {
          summary: state.pending_approval.summary,
        });
      } else {
        warning.textContent = `Approval required: ${state.pending_approval.summary}. Review the step inputs above.`;
      }
      resultsEl.appendChild(warning);
    }
    if (state.error) {
      const error = document.createElement("p");
      error.textContent = state.error;
      resultsEl.appendChild(error);
    }

    startBtn.disabled = state.state !== "planned";
    approveBtn.hidden = state.state !== "awaiting_approval";
    cancelBtn.disabled = !["planned", "awaiting_approval"].includes(state.state);
    planBtn.disabled = ["planned", "running", "awaiting_approval"].includes(state.state);
    if (state.state === "planned") setStatusKey("workflow.planOnly", "Plan only; no tools have run.");
    else if (state.state === "awaiting_approval") {
      setStatusKey("workflow.pausedForApproval", "Paused for explicit approval before a write.");
    } else setStatusKey("workflow.state", "Workflow {{state}}.", { state: state.state });
  }

  async function runRequest(path, payload) {
    try {
      const state = await requestJson(path, payload);
      render(state.workflow || state);
    } catch (error) {
      setStatus(error.message || t("workflow.operationFailed", "Workflow operation failed."));
      if (currentState === "planned") startBtn.disabled = false;
      if (currentState === "awaiting_approval") approveBtn.disabled = false;
      if (["planned", "awaiting_approval"].includes(currentState)) cancelBtn.disabled = false;
    }
  }

  if (toggleBtn && panel) {
    toggleBtn.addEventListener("click", () => {
      panel.hidden = !panel.hidden;
      toggleBtn.setAttribute("aria-expanded", String(!panel.hidden));
    });
  }

  if (planBtn) {
    planBtn.addEventListener("click", async () => {
      planBtn.disabled = true;
      setStatusKey(
        "workflow.planningDisclosure",
        "Your task and enabled tool descriptions go to the configured planner. No notes are sent and no tool is run yet.",
      );
      try {
        const plan = await requestJson("/workflows/plan", { task: taskInput.value });
        render(plan);
      } catch (error) {
        setStatus(error.message || t("workflow.planningFailed", "Workflow planning failed."));
        planBtn.disabled = false;
      } finally {
        if (currentState !== "planned" && currentState !== "running" && currentState !== "awaiting_approval") {
          planBtn.disabled = false;
        }
      }
    });
  }

  if (startBtn) {
    startBtn.addEventListener("click", () => {
      if (!workflowId) return;
      startBtn.disabled = true;
      return runRequest("/workflows/start", { workflow_id: workflowId, confirm: true });
    });
  }

  if (approveBtn) {
    approveBtn.addEventListener("click", () => {
      if (!workflowId) return;
      approveBtn.disabled = true;
      const approval = resultsEl.querySelector("[data-approval-id]");
      const approvalId = approval && approval.dataset.approvalId;
      if (!approvalId) {
        setStatusKey("workflow.missingApproval", "Approval ticket is missing; cancel and create a fresh plan.");
        approveBtn.disabled = false;
        return;
      }
      return runRequest("/workflows/approve", {
        workflow_id: workflowId,
        approval_id: approvalId,
        confirm: true,
      }).finally(() => { approveBtn.disabled = false; });
    });
  }

  if (cancelBtn) {
    cancelBtn.addEventListener("click", () => {
      if (!workflowId || !window.confirm(t("workflow.cancelConfirm", "Cancel this workflow?"))) return;
      cancelBtn.disabled = true;
      return runRequest("/workflows/cancel", { workflow_id: workflowId, confirm: true });
    });
  }

  setStatusKey("workflow.none", "No workflow planned");
  window.JarvisWorkflows = { render };
})();
