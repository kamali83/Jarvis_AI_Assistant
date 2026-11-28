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
  let approvalId = null;

  function setStatus(message) {
    if (status) status.textContent = message;
  }

  async function requestJson(url, options) {
    const response = await fetch(url, options);
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || "Gmail request failed.");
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
        setStatus("Gmail draft tool is disabled in config.json");
      } else {
        setStatus(data.connected ? "Gmail connected · drafts only" : "Gmail not connected");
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
        previewEl.textContent = `To: ${data.preview.to}\nSubject: ${data.preview.subject}\n\n${data.preview.body}`;
        previewEl.hidden = false;
        if (data.tool_enabled && data.approval) {
          approvalId = data.approval.approval_id;
          confirmBtn.disabled = false;
          setStatus(`Review the preview, then confirm within ${data.expires_in_seconds} seconds.`);
        } else {
          approvalId = null;
          setStatus("Preview ready; the Gmail draft tool must be enabled in config.json before confirmation.");
        }
      } catch (error) {
        previewEl.textContent = "";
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
        previewEl.textContent = "Draft created in Gmail Drafts. It was not sent.";
        setStatus(`Draft saved · ${result.draft_id}`);
      } catch (error) {
        setStatus(error.message || "Draft creation failed. Check Gmail Drafts before retrying.");
      }
    });
  }

  refreshStatus();
})();
