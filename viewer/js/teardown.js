/* Read-only, local summary of the current JARVIS viewer; never collects page text or screenshots. */
(function () {
  const openButton = document.getElementById("teardown-open");
  const dialog = document.getElementById("teardown-dialog");
  const closeButton = document.getElementById("teardown-close");
  const refreshButton = document.getElementById("teardown-refresh");
  const reportElement = document.getElementById("teardown-report");
  const i18n = window.JarvisI18n;
  const MAX_RESOURCE_ENTRIES = 2048;
  let runtimeErrorCount = 0;

  function setUiText(element, key, fallback) {
    if (i18n) i18n.setText(element, key, fallback);
    else if (element) element.textContent = fallback;
  }

  function setPlainText(element, text) {
    if (i18n) i18n.setPlainText(element, text);
    else if (element) element.textContent = text;
  }

  window.addEventListener("error", () => { runtimeErrorCount += 1; });
  window.addEventListener("unhandledrejection", () => { runtimeErrorCount += 1; });

  function resourceSummary() {
    const entries = (window.performance && window.performance.getEntriesByType("resource")) || [];
    const hosts = new Set();
    const resourceTypes = {};
    let sameOriginCount = 0;
    let externalCount = 0;
    const sample = entries.slice(-MAX_RESOURCE_ENTRIES);
    for (const entry of sample) {
      try {
        const resource = new URL(entry.name, window.location.href);
        if (resource.origin === window.location.origin) sameOriginCount += 1;
        else {
          externalCount += 1;
          hosts.add(resource.hostname);
        }
        const type = typeof entry.initiatorType === "string" ? entry.initiatorType.slice(0, 32) : "other";
        resourceTypes[type] = (resourceTypes[type] || 0) + 1;
      } catch (_error) {
        resourceTypes.other = (resourceTypes.other || 0) + 1;
      }
    }
    return {
      total_count: entries.length,
      sampled_count: sample.length,
      same_origin_count: sameOriginCount,
      external_count: externalCount,
      external_hosts: [...hosts].sort().slice(0, 16),
      initiator_types: resourceTypes,
    };
  }

  async function serverSummary() {
    try {
      const response = await fetch("/teardown/diag", { headers: { Accept: "application/json" } });
      if (!response.ok) return { available: false };
      const data = await response.json();
      return {
        available: true,
        mode: data.mode === "observe_only" ? "observe_only" : "unknown",
        checks: data.checks && typeof data.checks === "object" ? data.checks : {},
        providers_probed: data.providers_probed === true,
      };
    } catch (_error) {
      return { available: false };
    }
  }

  async function refresh() {
    if (!reportElement) return;
    const resources = resourceSummary();
    const server = await serverSummary();
    const report = {
      report_type: "local_jarvis_page_summary",
      origin: window.location.origin,
      path: window.location.pathname,
      viewport: {
        width: window.innerWidth,
        height: window.innerHeight,
      },
      dom_counts: {
        scripts: document.scripts.length,
        images: document.images.length,
        canvases: document.querySelectorAll("canvas").length,
        iframes: document.querySelectorAll("iframe").length,
        forms: document.forms.length,
      },
      resources,
      runtime_error_count: runtimeErrorCount,
      server,
      captured_user_content: false,
      screenshot_captured: false,
    };
    setPlainText(reportElement, JSON.stringify(report, null, 2));
  }

  if (openButton && dialog) {
    openButton.addEventListener("click", () => {
      if (typeof dialog.showModal !== "function") {
        setUiText(reportElement, "teardown.dialogUnsupported", "Read-only inspection requires native dialog support.");
        return;
      }
      if (!dialog.open) dialog.showModal();
      refresh();
    });
  }
  if (closeButton && dialog) closeButton.addEventListener("click", () => dialog.close());
  if (refreshButton) refreshButton.addEventListener("click", refresh);
  setUiText(reportElement, "teardown.initial", "Click Refresh report to inspect this page.");

  window.JarvisTeardown = { refresh };
})();
