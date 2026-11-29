/* Side panel controller — strictly text-only rendering (never innerHTML on note data). */
(function () {
  const panel = document.getElementById("side-panel");
  const groupEl = document.getElementById("panel-group");
  const titleEl = document.getElementById("panel-title");
  const excerptEl = document.getElementById("panel-excerpt");
  const neighborsEl = document.getElementById("panel-neighbors");
  const closeBtn = document.getElementById("panel-close");
  const i18n = window.JarvisI18n;

  function setUiText(element, key, fallback) {
    if (i18n) i18n.setText(element, key, fallback);
    else if (element) element.textContent = fallback;
  }

  function setContentText(element, value) {
    if (i18n) i18n.setPlainText(element, value);
    else if (element) element.textContent = value == null ? "" : String(value);
  }

  setUiText(titleEl, "panel.selectNode", "Select a node");

  function closePanel() {
    panel.classList.remove("open");
  }

  closeBtn.addEventListener("click", closePanel);

  function openNodePanel(node, neighborNodes, onSelectNeighbor) {
    if (!node) return;
    setContentText(groupEl, node.group || "general");
    setContentText(titleEl, node.label || i18n?.t("panel.noteFallback", "Note {{id}}", { id: node.id }) || `Note #${node.id}`);
    setContentText(excerptEl, node.excerpt || "");

    setContentText(neighborsEl, "");
    if (!neighborNodes || neighborNodes.length === 0) {
      const empty = document.createElement("span");
      empty.style.color = "#8aa4c4";
      empty.style.fontSize = "12px";
      setUiText(empty, "panel.noDirectLinks", "No direct links");
      neighborsEl.appendChild(empty);
    } else {
      neighborNodes.forEach((n) => {
        const btn = document.createElement("button");
        btn.type = "button";
        btn.className = "neighbor-chip";
        setContentText(btn, n.label);
        btn.addEventListener("click", () => {
          if (typeof onSelectNeighbor === "function") {
            onSelectNeighbor(n);
          }
        });
        neighborsEl.appendChild(btn);
      });
    }

    panel.classList.add("open");
  }

  window.JarvisPanel = {
    openNodePanel,
    closePanel,
  };
})();
