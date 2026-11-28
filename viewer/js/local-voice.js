/* Read-only readiness display for the separately managed loopback Whisper worker. */
(function () {
  const toggle = document.getElementById("local-whisper-toggle");
  const status = document.getElementById("local-voice-status");
  let supportedLanguages = ["en"];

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
      supportedLanguages = Array.isArray(data.supported_languages)
        ? [...new Set(data.supported_languages.filter((code) => typeof code === "string" && /^[a-z]{2,3}$/.test(code)))]
        : ["en"];
      const ready = data.ready === true;
      toggle.disabled = !ready;
      if (!ready) toggle.checked = false;
      status.textContent = ready
        ? `Whisper audio stays on loopback (${supportedLanguages.join(", ")}); recognized text still follows the configured chat model.`
        : data.worker_running
          ? "Whisper worker is running but its local model is not ready."
          : data.worker_state_available
            ? "Worker state exists but the process is not reachable; restart the worker."
            : "Start the optional Python 3.12 voice worker with a local model to enable Whisper.";
    } catch (error) {
      toggle.disabled = true;
      toggle.checked = false;
      supportedLanguages = [];
      status.textContent = error.message || "Unable to read local Whisper status.";
    }
    if (window.JarvisVoice && typeof window.JarvisVoice.refreshLanguageStatus === "function") {
      window.JarvisVoice.refreshLanguageStatus();
    }
  }

  window.JarvisLocalVoice = { refreshStatus, supportsLanguage, supportedLanguages: () => [...supportedLanguages] };
  refreshStatus();
})();
