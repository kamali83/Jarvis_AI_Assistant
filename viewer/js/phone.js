/* User-initiated, read-only Retell call-status lookup. */
(function () {
  const configStatus = document.getElementById("phone-config-status");
  const callIdInput = document.getElementById("phone-call-id");
  const checkButton = document.getElementById("phone-check-status");
  const resultStatus = document.getElementById("phone-result");
  const i18n = window.JarvisI18n;
  let lastConfiguration = null;
  let lastCallStatus = null;

  function t(key, fallback, values = {}) {
    return i18n ? i18n.t(key, fallback, values) : fallback.replace(/\{\{([A-Za-z]+)\}\}/g, (_match, name) => String(values[name] ?? ""));
  }

  function setUiText(element, key, fallback, values = {}) {
    if (i18n) i18n.setText(element, key, fallback, values);
    else if (element) element.textContent = t(key, fallback, values);
  }

  function setPlainText(element, value) {
    if (i18n) i18n.setPlainText(element, value);
    else if (element) element.textContent = value == null ? "" : String(value);
  }

  function renderConfiguration(data) {
    if (!configStatus || !data) return;
    if (data.configured === true) {
      setUiText(configStatus, "phone.configured", "Configured · destination {{destination}}", {
        destination: data.destination_hint || "masked",
      });
    } else if (data.error) {
      setPlainText(configStatus, data.error);
    } else {
      setUiText(configStatus, "phone.notConfigured", "Retell is not configured.");
    }
  }

  function renderCallStatus(data) {
    if (!resultStatus || !data) return;
    const keys = {
      registered: "phone.registered",
      not_connected: "phone.notConnected",
      ongoing: "phone.ongoing",
      ended: "phone.ended",
      error: "phone.callError",
    };
    const status = keys[data.call_status]
      ? t(keys[data.call_status], data.call_status)
      : data.call_status;
    const duration = Number.isInteger(data.duration_ms)
      ? t("phone.duration", " · {{seconds}}s", { seconds: Math.round(data.duration_ms / 1000) })
      : "";
    setUiText(resultStatus, "phone.callStatus", "{{status}}{{duration}}", { status, duration });
  }

  async function refreshConfiguration() {
    if (!configStatus) return;
    try {
      const response = await fetch("/phone/status");
      const data = await response.json();
      if (!response.ok) throw new Error(data.error || t("phone.statusUnavailable", "Retell configuration status is unavailable."));
      lastConfiguration = data;
      renderConfiguration(data);
    } catch (error) {
      lastConfiguration = null;
      setPlainText(configStatus, error.message || t("phone.configReadFailed", "Unable to read Retell configuration."));
    }
  }

  async function checkCallStatus() {
    const callId = (callIdInput && callIdInput.value || "").trim();
    if (!/^[A-Za-z0-9_-]{1,128}$/.test(callId)) {
      setUiText(resultStatus, "phone.validCallId", "Enter a valid Retell call ID.");
      return;
    }
    if (checkButton) checkButton.disabled = true;
    setUiText(resultStatus, "phone.checkingStatus", "Checking status…");
    try {
      const response = await fetch(`/phone/calls/${encodeURIComponent(callId)}`);
      const data = await response.json();
      if (!response.ok) throw new Error(data.error || t("phone.callStatusUnavailable", "Call status is unavailable."));
      lastCallStatus = data;
      renderCallStatus(data);
    } catch (error) {
      lastCallStatus = null;
      setPlainText(resultStatus, error.message || t("phone.callStatusUnavailable", "Call status is unavailable."));
    } finally {
      if (checkButton) checkButton.disabled = false;
    }
  }

  if (checkButton) checkButton.addEventListener("click", checkCallStatus);
  if (callIdInput) callIdInput.addEventListener("keydown", (event) => {
    if (event.key === "Enter") {
      event.preventDefault();
      checkCallStatus();
    }
  });
  window.addEventListener("jarvis:ui-translations-applied", () => {
    if (lastConfiguration) renderConfiguration(lastConfiguration);
    if (lastCallStatus) renderCallStatus(lastCallStatus);
  });
  refreshConfiguration();
  window.JarvisPhone = { refreshConfiguration, checkCallStatus };
})();
