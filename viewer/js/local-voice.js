/* Read-only readiness display for the separately managed loopback Whisper worker. */
(function () {
  const toggle = document.getElementById("local-whisper-toggle");
  const status = document.getElementById("local-voice-status");
  let supportedLanguages = ["en"];
  let lastStatus = null;
  let lastError = "";
  const i18n = window.JarvisI18n;

  function setStatusText(key, fallback, values = {}) {
    if (i18n) i18n.setText(status, key, fallback, values);
    else if (status) status.textContent = fallback.replace(/\{\{([A-Za-z]+)\}\}/g, (_match, name) => String(values[name] ?? ""));
  }

  function renderStatus(data) {
    if (!toggle || !status || !data) return;
    supportedLanguages = Array.isArray(data.supported_languages)
      ? [...new Set(data.supported_languages.filter((code) => typeof code === "string" && /^[a-z]{2,3}$/.test(code)))]
      : ["en"];
    const ready = data.ready === true;
    toggle.disabled = !ready;
    if (!ready) toggle.checked = false;
    if (ready) {
      setStatusText("voice.loopbackLanguages", "Whisper audio stays on loopback ({{languages}}); recognized text still follows the configured chat model.", {
        languages: supportedLanguages.join(", "),
      });
    } else if (data.worker_running) {
      setStatusText("voice.workerModelNotReady", "Whisper worker is running but its local model is not ready.");
    } else if (data.worker_state_available) {
      setStatusText("voice.workerNotReachable", "Worker state exists but the process is not reachable; restart the worker.");
    } else {
      setStatusText("voice.startWorker", "Start the optional Python 3.12 voice worker with a local model to enable Whisper.");
    }
  }

  function supportsLanguage(locale) {
    const code = typeof locale === "string" ? locale.trim().toLowerCase().split("-")[0] : "";
    return supportedLanguages.includes(code);
  }

  async function refreshStatus() {
    if (!toggle || !status) return;
    try {
      const response = await fetch("/voice/status");
      const data = await response.json();
      if (!response.ok) throw new Error(data.error || "Local voice status is unavailable.");
      lastStatus = data;
      lastError = "";
      renderStatus(data);
    } catch (error) {
      lastStatus = null;
      lastError = error.message || "Unable to read local Whisper status.";
      toggle.disabled = true;
      toggle.checked = false;
      supportedLanguages = [];
      if (i18n) i18n.setPlainText(status, lastError);
      else status.textContent = lastError;
    }
    if (window.JarvisVoice && typeof window.JarvisVoice.refreshLanguageStatus === "function") {
      window.JarvisVoice.refreshLanguageStatus();
    }
  }

  window.JarvisLocalVoice = { refreshStatus, supportsLanguage, supportedLanguages: () => [...supportedLanguages] };
  window.addEventListener("jarvis:ui-translations-applied", () => {
    if (lastStatus) renderStatus(lastStatus);
    else if (lastError) {
      if (i18n) i18n.setPlainText(status, lastError);
      else if (status) status.textContent = lastError;
    }
  });
  refreshStatus();
})();
