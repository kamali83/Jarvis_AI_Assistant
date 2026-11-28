const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

function loadGalaxy() {
  const graphData = {
    nodes: Array.from({ length: 5 }, (_, id) => ({
      id,
      label: `Note ${id}`,
      group: "general",
      x: id * 10 + 1,
      y: id * 10 + 2,
      z: id * 10 + 3,
    })),
    links: [
      { source: 0, target: 1 },
      { source: 1, target: 2 },
      { source: 2, target: 3 },
      { source: 3, target: 4 },
      { source: 0, target: 4 },
    ],
  };
  const graphCalls = { cameras: [], data: null, values: null };
  const timers = [];
  const graphMethods = new Set([
    "backgroundColor", "graphData", "nodeLabel", "nodeColor", "nodeVal", "nodeOpacity",
    "linkColor", "linkWidth", "linkDirectionalParticles", "linkDirectionalParticleWidth",
    "linkDirectionalParticleSpeed", "onNodeClick",
  ]);
  const values = {};
  const container = { addEventListener() {} };
  const elements = {
    "galaxy-container": container,
    "hud-stats": { textContent: "" },
    legend: { textContent: "", appendChild() {} },
  };
  const Graph = {};
  for (const method of graphMethods) {
    Graph[method] = function (value) {
      if (arguments.length === 0) return values[method];
      values[method] = value;
      if (method === "graphData") graphCalls.data = value;
      if (method === "onNodeClick") graphCalls.onNodeClick = value;
      return Graph;
    };
  }
  graphCalls.values = values;
  Graph.scene = () => null;
  Graph.camera = () => ({ position: { x: 1, y: 2, z: 3 } });
  Graph.cameraPosition = (...args) => graphCalls.cameras.push(args);
  const panels = [];
  const window = {
    JarvisPanel: { openNodePanel: (node, neighbors) => panels.push({ node, neighbors }) },
  };
  const source = fs.readFileSync(path.join(__dirname, "../viewer/js/galaxy.js"), "utf8");
  vm.runInNewContext(source, {
    window,
    document: {
      getElementById: (id) => elements[id] || null,
      createElement: () => ({ style: {}, appendChild() {} }),
    },
    GRAPH: graphData,
    ForceGraph3D: () => () => Graph,
    requestAnimationFrame() {},
    setTimeout(callback, delay) { timers.push({ callback, delay }); return timers.length; },
    clearTimeout() {},
    Math,
    Set,
    Array,
  });
  return { galaxy: window.JarvisGalaxy, graphCalls, panels, timers };
}

test("one to three sources fly to the top source and expose its neighbors", () => {
  const { galaxy, graphCalls, panels } = loadGalaxy();
  galaxy.revealSources([1, 2]);

  assert.deepEqual([...galaxy.highlightNodes].sort(), [0, 1, 2]);
  assert.equal(graphCalls.cameras.length, 1);
  assert.equal(panels.length, 1);
  assert.equal(panels[0].node.id, 1);
  assert.deepEqual(panels[0].neighbors.map((node) => node.id).sort(), [0, 2]);
});

test("four or more sources light the cluster without camera dive", () => {
  const { galaxy, graphCalls, panels } = loadGalaxy();
  galaxy.revealSources([0, 1, 2, 3]);

  assert.deepEqual([...galaxy.highlightNodes].sort(), [0, 1, 2, 3]);
  assert.equal(galaxy.highlightLinks.size, 3);
  assert.equal(graphCalls.cameras.length, 0);
  assert.equal(panels.length, 1);
  assert.equal(panels[0].node.id, 0);
});

test("empty source results do not move camera or open a panel", () => {
  const { galaxy, graphCalls, panels } = loadGalaxy();
  galaxy.revealSources([]);

  assert.equal(graphCalls.cameras.length, 0);
  assert.equal(panels.length, 0);
});

test("live note insertion reindexes existing nodes, links, and anchor IDs", () => {
  const { galaxy, graphCalls, panels, timers } = loadGalaxy();
  const wasInserted = galaxy.addNodeLive(
    { id: 0, label: "New capture", group: "captures", excerpt: "Fresh note" },
    2,
    [{ source: 0, target: 2 }],
  );

  assert.equal(wasInserted, true);
  assert.deepEqual(galaxy.graphData.nodes.map((node) => node.id), [0, 1, 2, 3, 4, 5]);
  assert.equal(galaxy.graphData.nodes[0].label, "New capture");
  assert.equal(galaxy.graphData.nodes[1].label, "Note 0");
  assert.equal(galaxy.graphData.nodes[2].label, "Note 1");
  assert.equal(galaxy.graphData.nodes[3].label, "Note 2");
  assert.deepEqual(
    galaxy.graphData.links.slice(0, 5).map((link) => [link.source, link.target]),
    [[1, 2], [2, 3], [3, 4], [4, 5], [1, 5]],
  );
  assert.ok(Math.abs(galaxy.graphData.nodes[0].x - galaxy.graphData.nodes[2].x) <= 9);
  assert.ok(Math.abs(galaxy.graphData.nodes[0].y - galaxy.graphData.nodes[2].y) <= 9);
  assert.ok(Math.abs(galaxy.graphData.nodes[0].z - galaxy.graphData.nodes[2].z) <= 9);
  assert.equal(timers[0].delay, 350);
  timers[0].callback();
  assert.equal(graphCalls.cameras.length, 1);
  assert.equal(panels.at(-1).node.id, 0);
  assert.equal(graphCalls.data.nodes[0].id, 0);
  assert.equal(graphCalls.data.nodes[0].label, "New capture");
  assert.equal(typeof graphCalls.onNodeClick, "function");
  const nodeSize = graphCalls.data.nodes[0];
  const graphNodeVal = graphCalls.values.nodeVal;
  assert.equal(graphNodeVal(nodeSize), 24);
  const pulseTimer = timers.find((timer) => timer.delay === 1200);
  assert.ok(pulseTimer);
  pulseTimer.callback();
  assert.equal(graphNodeVal(nodeSize), 14);
});

test("live insertion refuses invalid IDs without mutating the graph", () => {
  const { galaxy, graphCalls } = loadGalaxy();
  assert.equal(galaxy.addNodeLive({ id: 9, label: "Invalid" }, null, []), false);
  assert.equal(galaxy.graphData.nodes.length, 5);
  assert.equal(graphCalls.data.nodes.length, 5);
});
