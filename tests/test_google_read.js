const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

function loadGoogleRead(authorizationUrl, calendarEnabled = true) {
  const requests = [];
  const assigned = [];
  const elements = {
    "google-read-connect": {
      disabled: true,
      addEventListener(_event, handler) { this.click = handler; },
    },
    "google-read-status": { textContent: "" },
  };
  const fetch = async (url) => {
    requests.push(url);
    const data = url === "/tools"
      ? { tools: [
        { id: "google.gmail.search", enabled: true },
        { id: "google.calendar.list_events", enabled: calendarEnabled },
      ] }
      : url === "/google/readonly/oauth/start"
        ? { authorization_url: authorizationUrl }
        : { connected: false, scopes: [], read_only: true };
    return { ok: true, json: async () => data };
  };
  const window = { addEventListener() {}, location: { assign: (url) => assigned.push(url) } };
  const source = fs.readFileSync(path.join(__dirname, "../viewer/js/google-read.js"), "utf8");
  vm.runInNewContext(source, {
    window,
    document: { getElementById: (id) => elements[id] || null },
    fetch,
    URL,
  });
  return { window, elements, requests, assigned };
}

test("Google read connection waits for user action and requires enabled read tools", async () => {
  const state = loadGoogleRead("https://accounts.google.com/o/oauth2/v2/auth?state=opaque");
  await state.window.JarvisGoogleRead.refreshStatus();

  assert.equal(state.elements["google-read-connect"].disabled, false);
  assert.match(state.elements["google-read-status"].textContent, /not connected/);
  assert.equal(state.requests.includes("/google/readonly/oauth/start"), false);

  await state.elements["google-read-connect"].click();
  assert.equal(state.assigned.length, 1);
  assert.equal(new URL(state.assigned[0]).hostname, "accounts.google.com");
});

test("Google read connection refuses an unexpected authorization host", async () => {
  const state = loadGoogleRead("https://attacker.example/authorize");
  await state.window.JarvisGoogleRead.refreshStatus();
  await state.elements["google-read-connect"].click();

  assert.deepEqual(state.assigned, []);
  assert.match(state.elements["google-read-status"].textContent, /unexpected authorization URL/);
  assert.equal(state.elements["google-read-connect"].disabled, false);
});

test("Google read connection stays disabled unless both read tools are enabled", async () => {
  const state = loadGoogleRead("https://accounts.google.com/authorize", false);
  await state.window.JarvisGoogleRead.refreshStatus();

  assert.equal(state.elements["google-read-connect"].disabled, true);
  assert.match(state.elements["google-read-status"].textContent, /disabled/);
});
