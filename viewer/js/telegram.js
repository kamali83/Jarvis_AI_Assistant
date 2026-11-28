/* Display Telegram readiness without exposing credentials or sending messages. */
(function () {
  const status = document.getElementById("telegram-status");

  async function requestJson(url) {
    const response = await fetch(url);
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || "Telegram status is unavailable.");
    return data;
  }

  async function refreshStatus() {
    if (!status) return;
    try {
      const [telegram, registry] = await Promise.all([
        requestJson("/telegram/status"),
        requestJson("/tools"),
      ]);
      if (!telegram.configured) {
        status.textContent = telegram.error || "Configure the Telegram bot token and destination in the environment.";
        return;
      }
      const tool = registry.tools.find((entry) => entry.id === "telegram.send_message");
      if (!tool || !tool.enabled) {
        status.textContent = `Telegram configured for ${telegram.destination_hint}; send tool disabled in config.json.`;
        return;
      }
      status.textContent = `Telegram ready for ${telegram.destination_hint}; each message requires explicit approval.`;
    } catch (error) {
      status.textContent = error.message || "Unable to read Telegram status.";
    }
  }

  window.JarvisTelegram = { refreshStatus };
  refreshStatus();
})();
