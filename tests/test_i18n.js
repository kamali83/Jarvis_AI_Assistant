const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const ROOT = path.dirname(__dirname);
const SOURCE = fs.readFileSync(path.join(ROOT, "viewer", "js", "i18n.js"), "utf8");

function createElement(initial = {}) {
  return {
    textContent: "",
    value: "",
    disabled: false,
    checked: false,
    children: [],
    options: [],
    isConnected: true,
    attributes: { ...(initial.attributes || {}) },
    addEventListener(event, callback) { this.handlers ||= {}; this.handlers[event] = callback; },
    replaceChildren() { this.children = []; this.options = []; },
    appendChild(child) { this.children.push(child); this.options.push(child); },
    getAttribute(name) { return this.attributes[name] || null; },
    setAttribute(name, value) { this.attributes[name] = value; },
  };
}

function loadI18n(storage, calls, catalog) {
  const elements = [
    createElement({ attributes: { "data-i18n": "ui.language" } }),
    createElement({ attributes: { "data-i18n": "hello" } }),
  ];
  const controls = {
    "ui-language": createElement(),
    "ui-translation-agent": createElement(),
    "ui-translation-consent": createElement(),
    "ui-translate-button": createElement(),
    "ui-translation-status": createElement(),
  };
  const window = {
    navigator: { language: "es-ES" },
    localStorage: storage,
    dispatchEvent() {},
  };
  const document = {
    documentElement: { lang: "en" },
    getElementById: (id) => controls[id] || null,
    createElement: () => createElement(),
    querySelectorAll(selector) {
      if (selector === "[data-i18n]") return elements;
      return [];
    },
  };
  class CustomEvent {
    constructor(type, options) { this.type = type; this.detail = options?.detail; }
  }
  async function fetch(url, options = {}) {
    calls.push({ url, options });
    if (url === "/i18n/catalog") return { ok: true, json: async () => catalog };
    if (url === "/agents") return {
      ok: true,
      json: async () => ({
        mode: "parallel",
        agents: [{ id: "local", provider: "openai_compatible", model: "test-model" }],
      }),
    };
    if (url === "/xlate") {
      const request = JSON.parse(options.body);
      const translations = Object.fromEntries(request.keys.map((key) => [
        key,
        key === "greeting" ? "Hola {{name}}" : "Hola",
      ]));
      return {
        ok: true,
        json: async () => ({ locale: request.locale, version: catalog.version, translations }),
      };
    }
    throw new Error(`Unexpected request ${url}`);
  }
  vm.runInNewContext(SOURCE, { window, document, fetch, CustomEvent, Intl, Date, Map, Set, Object, Array, JSON, Error, String, RegExp });
  return { window, document, controls, elements };
}

function createStorage() {
  const entries = new Map();
  return {
    getItem(key) { return entries.get(key) ?? null; },
    setItem(key, value) { entries.set(key, String(value)); },
  };
}

const catalog = {
  version: 1,
  locales: ["en-GB", "es-ES"],
  max_keys_per_request: 1,
  messages: {
    "ui.language": "Interface language",
    hello: "Hello",
    greeting: "Hello {{name}}",
  },
  bootstrap: { "es-ES": { "ui.language": "Idioma de la interfaz" } },
};

test("model translation requires consent, applies safely, and reuses local cache", async () => {
  const storage = createStorage();
  const calls = [];
  const state = loadI18n(storage, calls, catalog);
  assert.equal(state.window.JarvisI18n.t("hello", "Hello"), "Hello");
  state.window.JarvisI18n.setText(state.elements[1], "hello", "Hello");
  assert.equal(state.elements[1].textContent, "Hello");
  await new Promise((resolve) => setTimeout(resolve, 0));

  assert.equal(state.controls["ui-language"].value, "es-ES");
  assert.equal(state.elements[0].textContent, "Idioma de la interfaz");
  assert.equal(state.elements[1].textContent, "Hello");
  const translateClick = state.controls["ui-translate-button"].handlers.click;
  await translateClick();
  assert.equal(calls.filter((call) => call.url === "/xlate").length, 0);

  state.controls["ui-translation-consent"].checked = true;
  state.controls["ui-translation-consent"].handlers.change();
  await translateClick();
  assert.deepEqual(calls.filter((call) => call.url === "/xlate").map((call) => JSON.parse(call.options.body).keys), [["hello"], ["greeting"]]);
  assert.equal(state.elements[1].textContent, "Hola");
  assert.equal(state.window.JarvisI18n.t("greeting", "Hello {{name}}", { name: "JARVIS" }), "Hola JARVIS");
  assert.equal(state.document.documentElement.lang, "es-ES");

  const reloadCalls = [];
  const reloaded = loadI18n(storage, reloadCalls, catalog);
  await new Promise((resolve) => setTimeout(resolve, 0));
  assert.equal(reloaded.elements[1].textContent, "Hola");
  assert.equal(reloadCalls.filter((call) => call.url === "/xlate").length, 0);
});
