/* Explicit, separate OAuth connection for read-only Google workflow tools. */
(function () {
  const connectBtn = document.getElementById("google-read-connect");
  const status = document.getElementById("google-read-status");
  const i18n = window.JarvisI18n;
  const TOOL_IDS = ["google.gmail.search", "google.calendar.list_events"];

  function setStatus(message) {
    if (i18n) i18n.setPlainText(status, message);
    else if (status) status.textContent = message;
  }

  function setStatusKey(key, fallback) {
    if (i18n) i18n.setText(status, key, fallback);
    else if (status) status.textContent = fallback;
  }

  async function requestJson(url) {
    const response = await fetch(url);
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || (i18n ? i18n.t("google.readOnlyUnavailable", "Google read-only status is unavailable.") : "Google read-only status is unavailable."));
    return data;
  }

  async function refreshStatus() {
    try {
      const [connection, registry] = await Promise.all([
        requestJson("/google/readonly/oauth/status"),
        requestJson("/tools"),
      ]);
      const enabled = TOOL_IDS.every((toolId) => registry.tools.some((tool) => tool.id === toolId && tool.enabled));
      if (!enabled) {
        setStatusKey("google.toolsDisabled", "Read-only tools are disabled in config.json");
      } else {
        setStatusKey(connection.connected ? "google.connectedReadOnly" : "google.notConnectedReadOnly", connection.connected
          ? "Google connected · read-only scopes"
          : "Google read-only access not connected");
      }
      if (connectBtn) connectBtn.disabled = !enabled || Boolean(connection.connected);
    } catch (error) {
      setStatus(error.message || "Unable to read Google connection status.");
    }
  }

  if (connectBtn) {
    connectBtn.addEventListener("click", async () => {
      connectBtn.disabled = true;
      try {
        const response = await fetch("/google/readonly/oauth/start");
        const data = await response.json();
        if (!response.ok) throw new Error(data.error || (i18n ? i18n.t("google.authorizationFailed", "Unable to start Google authorization.") : "Unable to start Google authorization."));
        const authorizationUrl = new URL(data.authorization_url);
        if (
          authorizationUrl.origin !== "https://accounts.google.com" ||
          authorizationUrl.pathname !== "/o/oauth2/v2/auth" ||
          authorizationUrl.username ||
          authorizationUrl.password
        ) {
          throw new Error("Google returned an unexpected authorization URL.");
        }
        window.location.assign(authorizationUrl.href);
      } catch (error) {
        setStatus(error.message || "Unable to start Google authorization.");
        connectBtn.disabled = false;
      }
    });
  }

  window.JarvisGoogleRead = { refreshStatus };
  window.addEventListener("jarvis:ui-translations-applied", refreshStatus);
  refreshStatus();
})();
