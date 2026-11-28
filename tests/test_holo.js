const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

function loadHolo(galaxy = null) {
  const listeners = {};
  let cameraRequests = 0;
  let networkRequests = 0;
  const ids = [
    "holo-btn", "holo-dialog", "holo-start", "holo-stop", "holo-close", "holo-status",
    "holo-video", "holo-canvas",
  ];
  const elements = Object.fromEntries(ids.map((id) => [id, {
    disabled: false,
    handlers: {},
    open: false,
    textContent: "",
    width: 0,
    height: 0,
    srcObject: null,
    addEventListener(event, handler) { this.handlers[event] = handler; },
    click() { if (!this.disabled) this.handlers.click?.({}); },
    showModal() { this.open = true; },
    close() {
      this.open = false;
      this.handlers.close?.();
    },
    getContext() { return { clearRect() {}, beginPath() {}, moveTo() {}, lineTo() {}, stroke() {}, arc() {}, fill() {} }; },
    pause() {},
  }]));
  const document = {
    hidden: false,
    getElementById: (id) => elements[id] || null,
    addEventListener(event, handler) { listeners[event] = handler; },
  };
  const window = {
    navigator: { mediaDevices: { getUserMedia: async () => { cameraRequests += 1; } } },
    addEventListener(event, handler) { listeners[event] = handler; },
    JarvisGalaxy: galaxy,
  };
  const fetch = async () => { networkRequests += 1; throw new Error("unexpected network use"); };
  const source = fs.readFileSync(path.join(__dirname, "../viewer/js/holo.js"), "utf8");
  vm.runInNewContext(source, {
    window,
    document,
    fetch,
    requestAnimationFrame() { return 1; },
    cancelAnimationFrame() {},
  });
  return { elements, listeners, window, get cameraRequests() { return cameraRequests; }, get networkRequests() { return networkRequests; } };
}

test("opening HOLO controls does not request camera access or transfer frames", () => {
  const state = loadHolo();
  state.elements["holo-btn"].click();

  assert.equal(state.elements["holo-dialog"].open, true);
  assert.match(state.elements["holo-status"].textContent, /Camera is off/);
  assert.equal(state.cameraRequests, 0);
  assert.equal(state.networkRequests, 0);

  state.elements["holo-close"].click();
  assert.equal(state.elements["holo-dialog"].open, false);
  assert.equal(state.cameraRequests, 0);
});

test("pinch gesture toggles only decorative orbit and is edge-triggered with cooldown", () => {
  let enabled = true;
  let toggles = 0;
  const state = loadHolo({
    toggleIdleDrift() {
      toggles += 1;
      enabled = !enabled;
      return enabled;
    },
  });
  const landmarks = Array.from({ length: 21 }, () => ({ x: 0, y: 0 }));
  landmarks[4] = { x: 0.2, y: 0.2 };
  landmarks[8] = { x: 0.22, y: 0.22 };

  const first = state.window.JarvisHolo.processLandmarks([landmarks], 1000);
  assert.deepEqual(first.gestures, ["Pinch"]);
  assert.equal(first.actionStatus, "Orbit paused");
  state.window.JarvisHolo.processLandmarks([landmarks], 1500);
  assert.equal(toggles, 1);

  const released = state.window.JarvisHolo.processLandmarks([], 1600);
  assert.deepEqual(released.gestures, []);
  const second = state.window.JarvisHolo.processLandmarks([landmarks], 2200);
  assert.equal(second.actionStatus, "Orbit resumed");
  assert.equal(toggles, 2);
  assert.equal(state.cameraRequests, 0);
});

test("peace gesture resets only the galaxy camera and is not repeated while held", () => {
  let resets = 0;
  const state = loadHolo({
    resetCamera() { resets += 1; },
  });
  const landmarks = Array.from({ length: 21 }, () => ({ x: 0.5, y: 0.8 }));
  landmarks[0] = { x: 0.5, y: 0.8 };
  landmarks[4] = { x: 0.2, y: 0.2 };
  landmarks[6] = { x: 0.45, y: 0.55 };
  landmarks[8] = { x: 0.42, y: 0.3 };
  landmarks[10] = { x: 0.5, y: 0.5 };
  landmarks[12] = { x: 0.5, y: 0.25 };
  landmarks[14] = { x: 0.55, y: 0.55 };
  landmarks[16] = { x: 0.55, y: 0.6 };
  landmarks[18] = { x: 0.6, y: 0.6 };
  landmarks[20] = { x: 0.6, y: 0.65 };

  const detected = state.window.JarvisHolo.processLandmarks([landmarks], 1500);
  assert.equal(detected.gestures[0], "Peace");
  assert.equal(detected.actionStatus, "Camera reset");
  state.window.JarvisHolo.processLandmarks([landmarks], 3000);
  assert.equal(resets, 1);
  assert.equal(state.cameraRequests, 0);
});
