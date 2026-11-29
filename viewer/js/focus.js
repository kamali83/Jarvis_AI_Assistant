/* Local focus timer controls and display. */
(function () {
  const durationInput = document.getElementById("focus-duration");
  const topicInput = document.getElementById("focus-topic");
  const statusEl = document.getElementById("focus-status");
  const startBtn = document.getElementById("focus-start");
  const pauseBtn = document.getElementById("focus-pause");
  const resumeBtn = document.getElementById("focus-resume");
  const endBtn = document.getElementById("focus-end");
  const focusViewToggle = document.getElementById("focus-view-open");
  const focusView = document.getElementById("focus-view");
  const focusViewClose = document.getElementById("focus-view-close");
  const focusViewClock = document.getElementById("focus-view-clock");
  const focusViewTopic = document.getElementById("focus-view-topic");
  const focusViewStatus = document.getElementById("focus-view-status");
  const focusViewPause = document.getElementById("focus-view-pause");
  const focusViewResume = document.getElementById("focus-view-resume");
  const focusViewEnd = document.getElementById("focus-view-end");
  const i18n = window.JarvisI18n;

  let current = { state: "idle", remaining_seconds: 0, topic: "" };
  let deadlineMs = 0;
  let finishing = false;

  function setUiStatus(key, fallback, values = {}) {
    if (i18n) i18n.setText(statusEl, key, fallback, values);
    else if (statusEl) statusEl.textContent = fallback.replace(/\{\{([A-Za-z]+)\}\}/g, (_match, name) => String(values[name] ?? ""));
  }

  function setPlainText(element, value) {
    if (i18n) i18n.setPlainText(element, value);
    else if (element) element.textContent = value == null ? "" : String(value);
  }

  function formatTime(totalSeconds) {
    const minutes = Math.floor(totalSeconds / 60);
    const seconds = totalSeconds % 60;
    return `${minutes}:${String(seconds).padStart(2, "0")}`;
  }

  function render() {
    if (!statusEl) return;
    let remaining = 0;
    if (current.state === "active") {
      remaining = Math.max(0, Math.ceil((deadlineMs - Date.now()) / 1000));
      setUiStatus("focus.running", "Focus {{time}}{{topic}}", {
        time: formatTime(remaining),
        topic: current.topic ? ` — ${current.topic}` : "",
      });
      if (remaining === 0 && !finishing) {
        finishing = true;
        refreshStatus();
      }
    } else if (current.state === "paused") {
      remaining = Math.max(0, Math.ceil(Number(current.remaining_seconds) || 0));
      setUiStatus("focus.paused", "Paused {{time}}{{topic}}", {
        time: formatTime(remaining),
        topic: current.topic ? ` — ${current.topic}` : "",
      });
    } else if (current.state === "completed") {
      setUiStatus("focus.complete", "Focus complete");
    } else if (current.state === "aborted") {
      setUiStatus("focus.ended", "Focus ended");
    } else {
      setUiStatus("focus.idle", "Focus idle");
    }

    const engaged = current.state === "active" || current.state === "paused";
    if (startBtn) startBtn.disabled = engaged;
    if (pauseBtn) pauseBtn.disabled = current.state !== "active";
    if (resumeBtn) resumeBtn.disabled = current.state !== "paused";
    if (endBtn) endBtn.disabled = !engaged;
    if (focusViewToggle) focusViewToggle.disabled = !engaged;
    if (focusViewClock) focusViewClock.textContent = formatTime(remaining);
    if (focusViewTopic) setPlainText(focusViewTopic, current.topic || (i18n ? i18n.t("focus.noTask", "No task set") : "No task set"));
    if (focusViewStatus) setPlainText(focusViewStatus, statusEl.textContent);
    if (focusViewPause) focusViewPause.disabled = current.state !== "active";
    if (focusViewResume) focusViewResume.disabled = current.state !== "paused";
    if (focusViewEnd) focusViewEnd.disabled = !engaged;
  }

  function update(status) {
    if (!status || typeof status.state !== "string") return;
    current = status;
    finishing = false;
    deadlineMs = Date.now() + (Number(status.remaining_seconds) || 0) * 1000;
    render();
  }

  async function refreshStatus() {
    try {
      const response = await fetch("/focus");
      const data = await response.json();
      if (!response.ok) throw new Error(data.error || "Unable to read focus timer.");
      update(data);
    } catch (err) {
      finishing = false;
      setUiStatus("focus.timerError", "Unable to read focus timer.");
    }
  }

  async function sendAction(action, fields = {}) {
    try {
      const response = await fetch("/focus", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ action, ...fields }),
      });
      const data = await response.json();
      if (!response.ok) throw new Error(data.error || "Focus timer request failed.");
      update(data);
    } catch (err) {
      setPlainText(statusEl, err.message || (i18n ? i18n.t("focus.requestError", "Focus timer request failed.") : "Focus timer request failed."));
    }
  }

  if (startBtn) {
    startBtn.addEventListener("click", () => {
      sendAction("start", {
        duration_minutes: Number(durationInput && durationInput.value),
        topic: (topicInput && topicInput.value) || "",
      });
    });
  }
  if (pauseBtn) pauseBtn.addEventListener("click", () => sendAction("pause"));
  if (resumeBtn) resumeBtn.addEventListener("click", () => sendAction("resume"));
  if (endBtn) endBtn.addEventListener("click", () => sendAction("abort"));
  if (focusViewToggle && focusView) {
    focusViewToggle.addEventListener("click", () => {
      if (typeof focusView.showModal !== "function") {
        setUiStatus("focus.viewUnsupported", "Focus view is not supported by this browser.");
        return;
      }
      if (!focusView.open) {
        focusView.showModal();
        focusViewToggle.setAttribute("aria-expanded", "true");
        if (focusViewClose) focusViewClose.focus();
      }
    });
    focusView.addEventListener("close", () => {
      focusViewToggle.setAttribute("aria-expanded", "false");
      focusViewToggle.focus();
    });
    focusView.addEventListener("keydown", (event) => {
      if (event.key === "Escape") {
        event.preventDefault();
        focusView.close();
      }
    });
  }
  if (focusViewClose && focusView) focusViewClose.addEventListener("click", () => focusView.close());
  if (focusViewPause) focusViewPause.addEventListener("click", () => sendAction("pause"));
  if (focusViewResume) focusViewResume.addEventListener("click", () => sendAction("resume"));
  if (focusViewEnd) focusViewEnd.addEventListener("click", () => sendAction("abort"));

  window.setInterval(render, 1000);
  refreshStatus();
  window.addEventListener("jarvis:ui-translations-applied", render);

  window.JarvisFocus = { update, refreshStatus };
})();
