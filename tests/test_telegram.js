const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

function loadTelegram(configured, enabled) {
  const requests = [];
  const element = { textContent: "" };
  const fetch = async (url) => {
    requests.push(url);
    const data = url === "/tools"
      ? { tools: [{ id: "telegram.send_message", enabled }] }
      : configured
        ? { configured: true, destination_hint: "…6789" }
        : { configured: false, error: "Configure Telegram credentials in the environment." };
    return { ok: true, json: async () => data };
  };
  const window = { addEventListener() {} };
  const source = fs.readFileSync(path.join(__dirname, "../viewer/js/telegram.js"), "utf8");
  vm.runInNewContext(source, {
    window,
    document: { getElementById: (id) => id === "telegram-status" ? element : null },
    fetch,
  });
  return { window, element, requests };
}

test("Telegram UI shows masked destination and approval gate without sending", async () => {
  const state = loadTelegram(true, true);
  await state.window.JarvisTelegram.refreshStatus();

  assert.match(state.element.textContent, /…6789/);
  assert.match(state.element.textContent, /explicit approval/);
  assert.deepEqual(state.requests, ["/telegram/status", "/tools", "/telegram/status", "/tools"]);
  assert.equal(state.requests.some((url) => url.includes("send")), false);
});

test("Telegram UI reports missing local configuration without exposing secrets", async () => {
  const state = loadTelegram(false, false);
  await state.window.JarvisTelegram.refreshStatus();

  assert.match(state.element.textContent, /Configure Telegram credentials/);
  assert.equal(state.element.textContent.includes("bot"), false);
});
