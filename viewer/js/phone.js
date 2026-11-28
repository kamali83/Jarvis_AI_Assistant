/* User-initiated, read-only Retell call-status lookup. */
(function () {
  const configStatus = document.getElementById("phone-config-status");
  const callIdInput = document.getElementById("phone-call-id");
  const checkButton = document.getElementById("phone-check-status");
  const resultStatus = document.getElementById("phone-result");

  async function refreshConfiguration() {
    if (!configStatus) return;
    try {
      const response = await fetch("/phone/status");
      const data = await response.json();
      if (!response.ok) throw new Error(data.error || "Retell configuration status is unavailable.");
      configStatus.textContent = data.configured === true
        ? `Configured · destination ${data.destination_hint || "masked"}`
        : data.error || "Retell is not configured.";
    } catch (error) {
      configStatus.textContent = error.message || "Unable to read Retell configuration.";
    }
  }

  async function checkCallStatus() {
    const callId = (callIdInput && callIdInput.value || "").trim();
    if (!/^[A-Za-z0-9_-]{1,128}$/.test(callId)) {
      if (resultStatus) resultStatus.textContent = "Enter a valid Retell call ID.";
      return;
    }
    if (checkButton) checkButton.disabled = true;
    if (resultStatus) resultStatus.textContent = "Checking status…";
    try {
      const response = await fetch(`/phone/calls/${encodeURIComponent(callId)}`);
      const data = await response.json();
      if (!response.ok) throw new Error(data.error || "Call status is unavailable.");
      const duration = Number.isInteger(data.duration_ms) ? ` · ${Math.round(data.duration_ms / 1000)}s` : "";
      resultStatus.textContent = `${data.call_status}${duration}`;
    } catch (error) {
      if (resultStatus) resultStatus.textContent = error.message || "Call status is unavailable.";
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
  refreshConfiguration();
  window.JarvisPhone = { refreshConfiguration, checkCallStatus };
})();
