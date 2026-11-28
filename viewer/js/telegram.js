/* Display Telegram readiness without exposing credentials or sending messages. */
(function () {
  const status = document.getElementById("telegram-status");
  const i18n = window.JarvisI18n;
  let lastState = null;

  function setUiText(key, fallback, values = {}) {
    if (i18n) i18n.setText(status, key, fallback, values);
    else if (status) status.textContent = fallback.replace(/\{\{([A-Za-z]+)\}\}/g, (_match, name) => String(values[name] ?? ""));
  }

  async function requestJson(url) {
    const response = await fetch(url);
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || "Telegram status is unavailable.");
    return data;
  }

  function renderStatus(state) {
    if (!status || !state) return;
    const { telegram, registry } = state;
    if (!telegram.configured) {
      if (telegram.error) {
        if (i18n) i18n.setPlainText(status, telegram.error);
        else status.textContent = telegram.error;
      } else setUiText("telegram.configure", "Configure the Telegram bot token and destination in the environment.");
      return;
    }
    const tool = registry.tools.find((entry) => entry.id === "telegram.send_message");
    if (!tool || !tool.enabled) {
      setUiText("telegram.configuredDisabled", "Telegram configured for {{destination}}; send tool disabled in config.json.", {
        destination: telegram.destination_hint || "masked",
      });
      return;
    }
    setUiText("telegram.ready", "Telegram ready for {{destination}}; each message requires explicit approval.", {
      destination: telegram.destination_hint || "masked",
    });
  }

  async function refreshStatus() {
    if (!status) return;
    try {
      const [telegram, registry] = await Promise.all([
        requestJson("/telegram/status"),
        requestJson("/tools"),
      ]);
      lastState = { telegram, registry };
      renderStatus(lastState);
    } catch (error) {
      lastState = null;
      if (i18n) i18n.setPlainText(status, error.message || "Unable to read Telegram status.");
      else status.textContent = error.message || "Unable to read Telegram status.";
    }
  }

  window.JarvisTelegram = { refreshStatus };
  window.addEventListener("jarvis:ui-translations-applied", () => {
    if (lastState) renderStatus(lastState);
  });
  refreshStatus();
})();
