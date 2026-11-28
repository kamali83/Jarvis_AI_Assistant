/* Explicit, user-managed persistent memory controls. */
(function () {
  const toggleBtn = document.getElementById("memory-toggle");
  const panel = document.getElementById("memory-panel");
  const statusEl = document.getElementById("memory-status");
  const enabledInput = document.getElementById("memory-enabled");
  const cloudInput = document.getElementById("memory-cloud-context");
  const retentionInput = document.getElementById("memory-retention");
  const consentInput = document.getElementById("memory-consent");
  const cloudConsentInput = document.getElementById("memory-cloud-consent");
  const sensitiveConsentInput = document.getElementById("memory-sensitive-consent");
  const textInput = document.getElementById("memory-text");
  const typeInput = document.getElementById("memory-type");
  const itemsEl = document.getElementById("memory-list");
  const saveSettingsBtn = document.getElementById("memory-save-settings");
  const saveBtn = document.getElementById("memory-save");
  const clearAllBtn = document.getElementById("memory-clear-all");
  const i18n = window.JarvisI18n;
  let secureStoreReady = false;
  let memoryCount = 0;
  let lastStatus = null;

  function t(key, fallback, values = {}) {
    return i18n ? i18n.t(key, fallback, values) : fallback.replace(/\{\{([A-Za-z]+)\}\}/g, (_match, name) => String(values[name] ?? ""));
  }

  function memoryTypeLabel(type) {
    const typeKeys = {
      semantic: "memory.fact",
      preference: "memory.preference",
      episode: "memory.episode",
      project: "memory.project",
      lesson: "memory.lesson",
    };
    return typeKeys[type] ? t(typeKeys[type], type) : type;
  }

  function setStatus(message) {
    if (i18n) i18n.setPlainText(statusEl, message);
    else if (statusEl) statusEl.textContent = message;
  }

  function setStatusKey(key, fallback, values = {}) {
    if (i18n) i18n.setText(statusEl, key, fallback, values);
    else if (statusEl) statusEl.textContent = t(key, fallback, values);
  }

  async function requestJson(url, options) {
    const response = await fetch(url, options);
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || t("memory.requestFailed", "Memory request failed."));
    return data;
  }

  function postJson(url, payload) {
    return requestJson(url, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
  }

  function renderItems(items) {
    itemsEl.textContent = "";
    memoryCount = items.length;
    clearAllBtn.disabled = memoryCount === 0;
    items.forEach((item) => {
      const card = document.createElement("section");
      card.className = "memory-item";
      const meta = document.createElement("span");
      meta.className = "memory-item-meta";
      const memoryType = memoryTypeLabel(item.memory_type);
      const dateLocale = i18n ? i18n.currentLocale() : undefined;
      const created = new Date(item.created_at * 1000).toLocaleString(dateLocale);
      const expires = new Date(item.expires_at * 1000).toLocaleDateString(dateLocale);
      if (i18n) i18n.setText(meta, "memory.meta", "{{type}} · {{created}} · expires {{expires}}", { type: memoryType, created, expires });
      else meta.textContent = `${memoryType} · ${created} · expires ${expires}`;
      const editor = document.createElement("textarea");
      editor.className = "memory-field memory-text";
      editor.maxLength = 4000;
      editor.value = item.text;
      editor.dataset.memoryType = item.memory_type;
      editor.setAttribute("aria-label", t("memory.editAria", "Edit {{type}} memory", { type: memoryType }));
      const actions = document.createElement("div");
      actions.className = "memory-actions";
      const updateBtn = document.createElement("button");
      updateBtn.type = "button";
      updateBtn.className = "focus-action";
      if (i18n) i18n.setText(updateBtn, "memory.saveCorrection", "Save correction");
      else updateBtn.textContent = "Save correction";
      updateBtn.addEventListener("click", async () => {
        updateBtn.disabled = true;
        try {
          await postJson("/memory/update", {
            id: item.id,
            text: editor.value,
            confirm: true,
            sensitive_consent: Boolean(sensitiveConsentInput.checked),
          });
          setStatusKey("memory.updated", "Memory updated; active conversation history cleared.");
          await refresh(true);
        } catch (error) {
          setStatus(error.message || t("memory.updateFailed", "Memory update failed."));
        } finally {
          updateBtn.disabled = false;
        }
      });
      const deleteBtn = document.createElement("button");
      deleteBtn.type = "button";
      deleteBtn.className = "focus-action";
      if (i18n) i18n.setText(deleteBtn, "memory.delete", "Delete");
      else deleteBtn.textContent = "Delete";
      deleteBtn.addEventListener("click", async () => {
        if (!window.confirm(t("memory.deleteConfirm", "Delete this saved memory?"))) return;
        deleteBtn.disabled = true;
        try {
          await postJson("/memory/delete", { id: item.id, confirm: true });
          setStatusKey("memory.deleted", "Memory deleted; active conversation history cleared.");
          await refresh(true);
        } catch (error) {
          setStatus(error.message || t("memory.deleteFailed", "Memory deletion failed."));
        } finally {
          deleteBtn.disabled = false;
        }
      });
      actions.append(updateBtn, deleteBtn);
      card.append(meta, editor, actions);
      itemsEl.appendChild(card);
    });
  }

  function renderStatusText(status) {
    if (status.secure_keyring_backend_supported) {
      setStatusKey("memory.encryptedStatus", "Encrypted memory {{state}} · {{count}} item(s)", {
        state: t(status.enabled ? "memory.stateEnabled" : "memory.stateDisabled", status.enabled ? "enabled" : "disabled"),
        count: Number(status.count) || 0,
      });
    } else {
      setStatusKey("memory.keyringUnavailable", "Supported OS keyring backend not detected; memory remains disabled");
    }
  }

  function renderStatus(status) {
    lastStatus = status;
    secureStoreReady = Boolean(status.secure_keyring_backend_supported);
    enabledInput.checked = Boolean(status.enabled);
    cloudInput.checked = Boolean(status.allow_cloud_context);
    retentionInput.value = String(status.retention_days || 90);
    consentInput.checked = Boolean(status.enabled);
    cloudConsentInput.checked = Boolean(status.allow_cloud_context);
    enabledInput.disabled = !secureStoreReady;
    saveSettingsBtn.disabled = !secureStoreReady;
    saveBtn.disabled = !secureStoreReady || !status.enabled;
    renderStatusText(status);
  }

  async function refresh(loadItems = false) {
    try {
      const status = await requestJson("/memory/status");
      renderStatus(status);
      if (loadItems) {
        const memories = await requestJson("/memory");
        renderItems(memories.items || []);
      }
    } catch (error) {
      setStatus(error.message || t("memory.loadFailed", "Unable to load saved memories."));
      if (saveBtn) saveBtn.disabled = true;
      if (saveSettingsBtn) saveSettingsBtn.disabled = true;
    }
  }

  if (toggleBtn && panel) {
    toggleBtn.addEventListener("click", () => {
      panel.hidden = !panel.hidden;
      toggleBtn.setAttribute("aria-expanded", String(!panel.hidden));
      if (!panel.hidden) refresh(true);
    });
  }

  saveSettingsBtn.addEventListener("click", async () => {
    saveSettingsBtn.disabled = true;
    try {
      const data = await postJson("/memory/settings", {
        enabled: enabledInput.checked,
        retention_days: Number(retentionInput.value),
        allow_cloud_context: cloudInput.checked,
        consent: consentInput.checked,
        cloud_consent: cloudConsentInput.checked,
      });
      setStatusKey("memory.settingsSaved", "Memory settings saved · {{count}} item(s)", {
        count: Number(data.status.count) || 0,
      });
      await refresh(true);
    } catch (error) {
      setStatus(error.message || t("memory.settingsSaveFailed", "Memory settings were not saved."));
    } finally {
      saveSettingsBtn.disabled = !secureStoreReady;
    }
  });

  saveBtn.addEventListener("click", async () => {
    saveBtn.disabled = true;
    try {
      await postJson("/memory/save", {
        text: textInput.value,
        memory_type: typeInput.value,
        confirm: true,
        sensitive_consent: sensitiveConsentInput.checked,
      });
      textInput.value = "";
      setStatusKey("memory.saved", "Memory saved encrypted on this device.");
      await refresh(true);
    } catch (error) {
      setStatus(error.message || t("memory.saveFailed", "Memory was not saved."));
    } finally {
      saveBtn.disabled = !secureStoreReady || !enabledInput.checked;
    }
  });

  clearAllBtn.addEventListener("click", async () => {
    if (!window.confirm(t("memory.clearConfirm", "Permanently delete every memory and its encryption key?"))) return;
    clearAllBtn.disabled = true;
    try {
      await postJson("/memory/delete-all", { confirm: true });
      setStatusKey("memory.allDeleted", "All encrypted memories and their key were deleted.");
      await refresh(true);
    } catch (error) {
      setStatus(error.message || t("memory.clearFailed", "Memory could not be completely deleted."));
    } finally {
      clearAllBtn.disabled = memoryCount === 0;
    }
  });

  window.addEventListener("jarvis:ui-translations-applied", () => {
    if (lastStatus) renderStatusText(lastStatus);
    itemsEl.querySelectorAll("textarea[data-memory-type]").forEach((editor) => {
      editor.setAttribute("aria-label", t("memory.editAria", "Edit {{type}} memory", {
        type: memoryTypeLabel(editor.dataset.memoryType),
      }));
    });
  });
  refresh();
})();
