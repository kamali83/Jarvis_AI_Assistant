/* Side panel controller — strictly text-only rendering (never innerHTML on note data). */
(function () {
  const panel = document.getElementById("side-panel");
  const groupEl = document.getElementById("panel-group");
  const titleEl = document.getElementById("panel-title");
  const excerptEl = document.getElementById("panel-excerpt");
  const neighborsEl = document.getElementById("panel-neighbors");
  const closeBtn = document.getElementById("panel-close");

  function closePanel() {
    panel.classList.remove("open");
  }

  closeBtn.addEventListener("click", closePanel);

  function openNodePanel(node, neighborNodes, onSelectNeighbor) {
    if (!node) return;
    groupEl.textContent = node.group || "general";
    titleEl.textContent = node.label || `Note #${node.id}`;
    excerptEl.textContent = node.excerpt || "";

    neighborsEl.textContent = "";
    if (!neighborNodes || neighborNodes.length === 0) {
      const empty = document.createElement("span");
      empty.style.color = "#8aa4c4";
      empty.style.fontSize = "12px";
      empty.textContent = "No direct links";
      neighborsEl.appendChild(empty);
    } else {
      neighborNodes.forEach((n) => {
        const btn = document.createElement("button");
        btn.type = "button";
        btn.className = "neighbor-chip";
        btn.textContent = n.label;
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
