/* Explicit preview-and-confirm UI for draft-only Gmail access. */
(function () {
  const toggleBtn = document.getElementById("gmail-toggle");
  const connectBtn = document.getElementById("gmail-connect");
  const panel = document.getElementById("gmail-panel");
  const status = document.getElementById("gmail-status");
  const toInput = document.getElementById("gmail-to");
  const subjectInput = document.getElementById("gmail-subject");
  const bodyInput = document.getElementById("gmail-body");
  const previewBtn = document.getElementById("gmail-preview-button");
  const confirmBtn = document.getElementById("gmail-confirm-button");
  const previewEl = document.getElementById("gmail-preview");
  const i18n = window.JarvisI18n;
  let approvalId = null;

  function setStatus(message) {
    if (i18n) i18n.setPlainText(status, message);
    else if (status) status.textContent = message;
  }

  function setStatusKey(key, fallback, values = {}) {
    if (i18n) i18n.setText(status, key, fallback, values);
    else if (status) status.textContent = fallback.replace(/\{\{([A-Za-z]+)\}\}/g, (_match, name) => String(values[name] ?? ""));
  }

  function setPreviewText(value) {
    if (i18n) i18n.setPlainText(previewEl, value);
    else if (previewEl) previewEl.textContent = value;
  }

  async function requestJson(url, options) {
    const response = await fetch(url, options);
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || (i18n ? i18n.t("gmail.requestFailed", "Gmail request failed.") : "Gmail request failed."));
    return data;
  }

  async function refreshStatus() {
    try {
      const [data, registry] = await Promise.all([
        requestJson("/google/oauth/status"),
        requestJson("/tools"),
      ]);
      const enabled = registry.tools.some((tool) =>
        ["google.gmail.create_draft", "google.gmail.create_draft_from_plan"].includes(tool.id) && tool.enabled
      );
      if (!enabled) {
        setStatusKey("gmail.toolDisabled", "Gmail draft tool is disabled in config.json");
      } else {
        setStatusKey(data.connected ? "gmail.connectedDrafts" : "gmail.notConnected", data.connected
          ? "Gmail connected · drafts only"
          : "Gmail not connected");
      }
      if (connectBtn) connectBtn.disabled = !enabled || Boolean(data.connected);
    } catch (error) {
      setStatus(error.message || "Unable to read Gmail connection status.");
    }
  }

  if (toggleBtn && panel) {
    toggleBtn.addEventListener("click", () => {
      panel.hidden = !panel.hidden;
      toggleBtn.setAttribute("aria-expanded", String(!panel.hidden));
    });
  }

  if (connectBtn) {
    connectBtn.addEventListener("click", async () => {
      connectBtn.disabled = true;
      try {
        const data = await requestJson("/google/oauth/start");
        window.location.assign(data.authorization_url);
      } catch (error) {
        setStatus(error.message || "Unable to start Gmail authorization.");
        connectBtn.disabled = false;
      }
    });
  }

  if (previewBtn) {
    previewBtn.addEventListener("click", async () => {
      if (!panel.reportValidity()) return;
      previewBtn.disabled = true;
      confirmBtn.disabled = true;
      approvalId = null;
      try {
        const data = await requestJson("/google/drafts", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            action: "preview",
            to: toInput.value,
            subject: subjectInput.value,
            body: bodyInput.value,
          }),
        });
        setPreviewText(`To: ${data.preview.to}\nSubject: ${data.preview.subject}\n\n${data.preview.body}`);
        previewEl.hidden = false;
        if (data.tool_enabled && data.approval) {
          approvalId = data.approval.approval_id;
          confirmBtn.disabled = false;
          setStatusKey("gmail.previewConfirm", "Review the preview, then confirm within {{seconds}} seconds.", {
            seconds: data.expires_in_seconds,
          });
        } else {
          approvalId = null;
          setStatusKey("gmail.previewDisabled", "Preview ready; the Gmail draft tool must be enabled in config.json before confirmation.");
        }
      } catch (error) {
        setPreviewText("");
        previewEl.hidden = true;
        setStatus(error.message || "Unable to create draft preview.");
      } finally {
        previewBtn.disabled = false;
      }
    });
  }

  if (confirmBtn) {
    confirmBtn.addEventListener("click", async () => {
      if (!approvalId) return;
      confirmBtn.disabled = true;
      const confirmedApproval = approvalId;
      approvalId = null;
      try {
        const result = await requestJson("/google/drafts", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ action: "confirm", approval_id: confirmedApproval, confirm: true }),
        });
        if (i18n) i18n.setText(previewEl, "gmail.draftCreated", "Draft created in Gmail Drafts. It was not sent.");
        else previewEl.textContent = "Draft created in Gmail Drafts. It was not sent.";
        setStatusKey("gmail.draftSaved", "Draft saved · {{id}}", { id: result.draft_id });
      } catch (error) {
        setStatus(error.message || "Draft creation failed. Check Gmail Drafts before retrying.");
      }
    });
  }

  window.addEventListener("jarvis:ui-translations-applied", refreshStatus);
  refreshStatus();
})();
