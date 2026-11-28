/* Explicit, separate OAuth connection for read-only Google workflow tools. */
(function () {
  const connectBtn = document.getElementById("google-read-connect");
  const status = document.getElementById("google-read-status");
  const TOOL_IDS = ["google.gmail.search", "google.calendar.list_events"];

  function setStatus(message) {
    if (status) status.textContent = message;
  }

  async function requestJson(url) {
    const response = await fetch(url);
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || "Google read-only status is unavailable.");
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
        setStatus("Read-only tools are disabled in config.json");
      } else {
        setStatus(connection.connected ? "Google connected · read-only scopes" : "Google read-only access not connected");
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
        if (!response.ok) throw new Error(data.error || "Unable to start Google authorization.");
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
  refreshStatus();
})();
