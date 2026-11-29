/* 3D Knowledge Galaxy — ForceGraph3D + Three.js starfield + glow + idle drift */
(function () {
  const GROUP_COLORS = {
    strategy: "#58c4ff",
    clients: "#38e8b0",
    finance: "#f6b93b",
    operations: "#a78bfa",
    team: "#fb7185",
    captures: "#fde047",
    general: "#94a3b8",
  };

  function colorForGroup(group) {
    return GROUP_COLORS[group] || "#58c4ff";
  }

  const graphSource = typeof GRAPH !== "undefined" && GRAPH ? GRAPH : {};
  const graphData = {
    nodes: (Array.isArray(graphSource.nodes) ? graphSource.nodes : []).map((n) => ({ ...n })),
    links: (Array.isArray(graphSource.links) ? graphSource.links : []).map((l) => ({ ...l })),
  };

  const highlightNodes = new Set();
  const highlightLinks = new Set();
  let selectedNode = null;
  let pulseNodeId = null;
  let userInteracting = false;
  let idleDriftEnabled = true;
  let idleResumeTimer = null;

  function linkEndpointId(ep) {
    return typeof ep === "object" && ep !== null ? ep.id : ep;
  }

  function getNeighbors(nodeId) {
    const neighborIds = new Set();
    const adjLinks = [];
    graphData.links.forEach((link) => {
      const s = linkEndpointId(link.source);
      const t = linkEndpointId(link.target);
      if (s === nodeId) {
        neighborIds.add(t);
        adjLinks.push(link);
      } else if (t === nodeId) {
        neighborIds.add(s);
        adjLinks.push(link);
      }
    });
    return { neighborIds, adjLinks };
  }

  function updateStatsAndLegend() {
    const statsEl = document.getElementById("hud-stats");
    if (statsEl) {
      const values = { notes: graphData.nodes.length, links: graphData.links.length };
      if (window.JarvisI18n) {
        window.JarvisI18n.setText(statsEl, "status.stats", "{{notes}} notes · {{links}} links", values);
      } else {
        statsEl.textContent = `${values.notes} notes · ${values.links} links`;
      }
    }
    const legendEl = document.getElementById("legend");
    if (!legendEl) return;
    legendEl.textContent = "";
    const groups = Array.from(new Set(graphData.nodes.map((n) => n.group))).sort();
    groups.forEach((g) => {
      const item = document.createElement("span");
      item.className = "legend-item";
      const swatch = document.createElement("span");
      swatch.className = "legend-swatch";
      const col = colorForGroup(g);
      swatch.style.background = col;
      swatch.style.boxShadow = `0 0 8px ${col}`;
      const label = document.createElement("span");
      label.textContent = g;
      item.appendChild(swatch);
      item.appendChild(label);
      legendEl.appendChild(item);
    });
  }

  const container = document.getElementById("galaxy-container");
  const Graph = ForceGraph3D()(container)
    .backgroundColor("#020409")
    .graphData(graphData)
    .nodeLabel((node) => `${node.label} [${node.group}]`)
    .nodeColor((node) => {
      if (highlightNodes.size === 0) return colorForGroup(node.group);
      return highlightNodes.has(node.id) ? "#ffffff" : colorForGroup(node.group);
    })
    .nodeVal((node) => {
      if (pulseNodeId === node.id) return 24;
      if (selectedNode && selectedNode.id === node.id) return 14;
      if (highlightNodes.has(node.id)) return 9;
      return 4;
    })
    .nodeOpacity(0.95)
    .linkColor((link) => (highlightLinks.has(link) ? "#58c4ff" : "rgba(130, 175, 220, 0.22)"))
    .linkWidth((link) => (highlightLinks.has(link) ? 2.2 : 0.6))
    .linkDirectionalParticles((link) => (highlightLinks.has(link) ? 3 : 0))
    .linkDirectionalParticleWidth(2.2)
    .linkDirectionalParticleSpeed(0.008)
    .onNodeClick((node) => focusOnNode(node, true));

  // Add cinematic starfield using bundled Three.js if available
  if (window.THREE && typeof Graph.scene === "function") {
    const THREE = window.THREE;
    const starCount = 1800;
    const positions = new Float32Array(starCount * 3);
    for (let i = 0; i < starCount; i++) {
      const r = 450 + Math.random() * 1400;
      const theta = Math.random() * Math.PI * 2;
      const phi = Math.acos(2 * Math.random() - 1);
      positions[i * 3] = r * Math.sin(phi) * Math.cos(theta);
      positions[i * 3 + 1] = r * Math.sin(phi) * Math.sin(theta);
      positions[i * 3 + 2] = r * Math.cos(phi);
    }
    const geo = new THREE.BufferGeometry();
    geo.setAttribute("position", new THREE.BufferAttribute(positions, 3));
    const mat = new THREE.PointsMaterial({
      color: 0xcbe4ff,
      size: 1.8,
      transparent: true,
      opacity: 0.75,
      sizeAttenuation: true,
    });
    const stars = new THREE.Points(geo, mat);
    Graph.scene().add(stars);
  }

  function refreshHighlight() {
    Graph.nodeColor(Graph.nodeColor())
      .nodeVal(Graph.nodeVal())
      .linkColor(Graph.linkColor())
      .linkWidth(Graph.linkWidth())
      .linkDirectionalParticles(Graph.linkDirectionalParticles());
  }

  function flyCameraTo(node, distance = 120) {
    if (!node || typeof node.x !== "number") return;
    pauseIdleBriefly(5000);
    const distRatio = 1 + distance / Math.hypot(node.x || 1, node.y || 1, node.z || 1);
    Graph.cameraPosition(
      { x: node.x * distRatio, y: node.y * distRatio, z: node.z * distRatio },
      { x: node.x, y: node.y, z: node.z },
      1100
    );
  }

  function resetCamera() {
    selectedNode = null;
    highlightNodes.clear();
    highlightLinks.clear();
    refreshHighlight();
    Graph.cameraPosition({ x: 0, y: 0, z: 420 }, { x: 0, y: 0, z: 0 }, 750);
    pauseIdleBriefly(6000);
  }

  function focusOnNode(node, openPanel = true) {
    if (!node) return;
    selectedNode = node;
    highlightNodes.clear();
    highlightLinks.clear();
    highlightNodes.add(node.id);

    const { neighborIds, adjLinks } = getNeighbors(node.id);
    neighborIds.forEach((id) => highlightNodes.add(id));
    adjLinks.forEach((l) => highlightLinks.add(l));
    refreshHighlight();

    flyCameraTo(node, 115);

    if (openPanel && window.JarvisPanel) {
      const neighborNodes = graphData.nodes.filter((n) => neighborIds.has(n.id));
      window.JarvisPanel.openNodePanel(node, neighborNodes, (nextNode) => focusOnNode(nextNode, true));
    }
  }

  function pauseIdleBriefly(ms = 4000) {
    userInteracting = true;
    if (idleResumeTimer) clearTimeout(idleResumeTimer);
    idleResumeTimer = setTimeout(() => {
      userInteracting = false;
    }, ms);
  }

  function toggleIdleDrift() {
    idleDriftEnabled = !idleDriftEnabled;
    if (!idleDriftEnabled) {
      userInteracting = true;
      if (idleResumeTimer) clearTimeout(idleResumeTimer);
      idleResumeTimer = null;
    } else {
      userInteracting = false;
    }
    return idleDriftEnabled;
  }

  ["pointerdown", "wheel", "touchstart"].forEach((ev) => {
    container.addEventListener(ev, () => pauseIdleBriefly(6000), { passive: true });
  });

  // Slow idle orbital drift
  let angle = 0;
  function animateDrift() {
    if (idleDriftEnabled && !userInteracting) {
      angle += 0.0014;
      const cam = Graph.camera();
      if (cam) {
        const radius = Math.hypot(cam.position.x, cam.position.z) || 340;
        Graph.cameraPosition({
          x: radius * Math.sin(angle),
          y: cam.position.y,
          z: radius * Math.cos(angle),
        });
      }
    }
    requestAnimationFrame(animateDrift);
  }

  updateStatsAndLegend();
  requestAnimationFrame(animateDrift);

  function highlightCluster(nodeIds) {
    const idSet = new Set(nodeIds);
    selectedNode = null;
    highlightNodes.clear();
    highlightLinks.clear();
    idSet.forEach((id) => highlightNodes.add(id));
    graphData.links.forEach((link) => {
      const s = linkEndpointId(link.source);
      const t = linkEndpointId(link.target);
      if (idSet.has(s) && idSet.has(t)) {
        highlightLinks.add(link);
      }
    });
    refreshHighlight();
  }

  function revealSources(nodeIds) {
    if (!Array.isArray(nodeIds) || nodeIds.length === 0) return;
    if (nodeIds.length >= 4) {
      highlightCluster(nodeIds);
      const topNode = graphData.nodes[nodeIds[0]];
      if (topNode && window.JarvisPanel) {
        const { neighborIds } = getNeighbors(topNode.id);
        const neighborNodes = graphData.nodes.filter((n) => neighborIds.has(n.id));
        window.JarvisPanel.openNodePanel(topNode, neighborNodes, (nextNode) => focusOnNode(nextNode, true));
      }
      return;
    }
    const topNode = graphData.nodes[nodeIds[0]];
    if (topNode) {
      focusOnNode(topNode, true);
    }
  }

  function addNodeLive(newNode, anchorId, newLinks) {
    if (!newNode || !Number.isInteger(newNode.id) || newNode.id < 0 || newNode.id > graphData.nodes.length) {
      return false;
    }
    if (!graphData.nodes.every((node, index) => node.id === index)) return false;

    const insertionId = newNode.id;
    const oldAnchorId = Number.isInteger(anchorId) && anchorId >= insertionId ? anchorId - 1 : anchorId;
    const anchor = Number.isInteger(oldAnchorId)
      ? graphData.nodes.find((node) => node.id === oldAnchorId)
      : null;
    const bornNode = {
      ...newNode,
      x: anchor && typeof anchor.x === "number" ? anchor.x + (Math.random() - 0.5) * 18 : 0,
      y: anchor && typeof anchor.y === "number" ? anchor.y + (Math.random() - 0.5) * 18 : 0,
      z: anchor && typeof anchor.z === "number" ? anchor.z + (Math.random() - 0.5) * 18 : 0,
    };

    graphData.nodes.forEach((node) => {
      if (node.id >= insertionId) node.id += 1;
    });
    graphData.links.forEach((link) => {
      const sourceId = linkEndpointId(link.source);
      const targetId = linkEndpointId(link.target);
      link.source = sourceId >= insertionId ? sourceId + 1 : sourceId;
      link.target = targetId >= insertionId ? targetId + 1 : targetId;
    });
    graphData.nodes.splice(insertionId, 0, bornNode);
    const shiftedHighlights = Array.from(highlightNodes, (id) => id >= insertionId ? id + 1 : id);
    highlightNodes.clear();
    shiftedHighlights.forEach((id) => highlightNodes.add(id));

    if (Array.isArray(newLinks)) {
      newLinks.forEach((lnk) => {
        graphData.links.push({ source: lnk.source, target: lnk.target });
      });
    }

    Graph.graphData(graphData);
    updateStatsAndLegend();

    // Brief glow pulse + fly camera to the newly born star
    setTimeout(() => {
      const liveNode = graphData.nodes.find((n) => n.id === bornNode.id) || bornNode;
      pulseNodeId = liveNode.id;
      focusOnNode(liveNode, true);
      refreshHighlight();
      setTimeout(() => {
        if (pulseNodeId === liveNode.id) {
          pulseNodeId = null;
          refreshHighlight();
        }
      }, 1200);
    }, 350);
    return true;
  }

  window.JarvisGalaxy = {
    Graph,
    graphData,
    focusOnNode,
    resetCamera,
    highlightCluster,
    revealSources,
    addNodeLive,
    highlightNodes,
    highlightLinks,
    refreshHighlight,
    updateStatsAndLegend,
    colorForGroup,
    toggleIdleDrift,
  };
})();
