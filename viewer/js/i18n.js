(function () {
  const CACHE_KEY = "jarvis.ui.translation-cache.v1";
  const LOCALE_KEY = "jarvis.ui.locale";
  const AGENT_KEY = "jarvis.ui.translation-agent";
  const MAX_CACHE_ENTRIES = 3000;
  const PLACEHOLDER_RE = /\{\{([A-Za-z][A-Za-z0-9_]{0,63})\}\}/g;
  const HTML_TAG_RE = /<\/?\s*[A-Za-z][^>]*>/;
  const uiLanguageSelect = document.getElementById("ui-language");
  const agentSelect = document.getElementById("ui-translation-agent");
  const consentInput = document.getElementById("ui-translation-consent");
  const translateButton = document.getElementById("ui-translate-button");
  const statusElement = document.getElementById("ui-translation-status");
  const dynamicBindings = new Map();

  let catalog = null;
  let locale = "en-GB";
  let agentId = "";
  let cache = { entries: {} };
  let persistentStorageAvailable = true;

  function safeStorageGet(key) {
    try {
      return window.localStorage.getItem(key);
    } catch (_error) {
      persistentStorageAvailable = false;
      return null;
    }
  }

  function safeStorageSet(key, value) {
    try {
      window.localStorage.setItem(key, value);
      return true;
    } catch (_error) {
      persistentStorageAvailable = false;
      return false;
    }
  }

  function normalizeLocale(value) {
    if (typeof value !== "string") return "";
    try {
      return Intl.getCanonicalLocales(value.replace(/_/g, "-"))[0] || "";
    } catch (_error) {
      return "";
    }
  }

  function chooseInitialLocale(locales) {
    const stored = normalizeLocale(safeStorageGet(LOCALE_KEY));
    if (locales.includes(stored)) return stored;
    const browserTag = normalizeLocale((window.navigator || {}).language);
    if (locales.includes(browserTag)) return browserTag;
    const base = browserTag.split("-")[0].toLowerCase();
    return locales.find((item) => item.split("-")[0].toLowerCase() === base) || "en-GB";
  }

  function readCache() {
    const raw = safeStorageGet(CACHE_KEY);
    if (!raw) return;
    try {
      const parsed = JSON.parse(raw);
      if (
        parsed && typeof parsed === "object" && parsed.version === 1
        && parsed.entries && typeof parsed.entries === "object" && !Array.isArray(parsed.entries)
      ) {
        cache = parsed;
      }
    } catch (_error) {
      cache = { entries: {} };
    }
  }

  function sanitizeCache() {
    if (!catalog) return;
    Object.entries(cache.entries).forEach(([key, entry]) => {
      const [version, entryLocale, entryAgent, messageKey] = key.split(":");
      const source = catalog.messages[messageKey];
      if (
        version !== String(catalog.version)
        || !catalog.locales.includes(entryLocale)
        || !/^(?:legacy|[A-Za-z0-9][A-Za-z0-9._-]{0,63})$/.test(entryAgent || "")
        || typeof source !== "string"
        || !entry || typeof entry !== "object"
        || !isSafeTranslation(entry.value, source)
      ) delete cache.entries[key];
    });
  }

  function cacheKey(targetLocale, targetAgent, key) {
    return `${catalog.version}:${targetLocale}:${targetAgent}:${key}`;
  }

  function bootstrapValues(targetLocale = locale) {
    return catalog?.bootstrap?.[targetLocale] || {};
  }

  function translationFor(targetLocale, targetAgent, key) {
    if (!catalog) return null;
    const bootstrap = bootstrapValues(targetLocale);
    if (typeof bootstrap[key] === "string") return bootstrap[key];
    const entry = cache.entries[cacheKey(targetLocale, targetAgent, key)];
    return entry && typeof entry.value === "string" ? entry.value : null;
  }

  function translationComplete(targetLocale = locale, targetAgent = agentId) {
    if (!catalog) return false;
    if (targetLocale === "en-GB") return true;
    if (!targetAgent) return false;
    const bootstrap = bootstrapValues(targetLocale);
    return Object.keys(catalog.messages).every((key) =>
      typeof bootstrap[key] === "string"
      || Boolean(cache.entries[cacheKey(targetLocale, targetAgent, key)]?.value)
    );
  }

  function interpolate(template, values) {
    return template.replace(PLACEHOLDER_RE, (placeholder, name) =>
      Object.prototype.hasOwnProperty.call(values || {}, name) ? String(values[name]) : placeholder
    );
  }

  function t(key, fallback = "", values = {}) {
    const source = catalog?.messages?.[key] || fallback || key;
    const translated = translationFor(locale, agentId, key);
    const text = locale === "en-GB"
      ? source
      : translationComplete()
        ? translated || source
        : bootstrapValues(locale)[key] || source;
    return interpolate(text, values);
  }

  function setText(element, key, fallback, values = {}) {
    if (!element) return;
    dynamicBindings.set(element, { key, fallback, values });
    element.textContent = t(key, fallback, values);
  }

  function setPlainText(element, value) {
    if (!element) return;
    dynamicBindings.delete(element);
    element.textContent = value == null ? "" : String(value);
  }

  function applyStaticText() {
    if (!catalog) return;
    document.querySelectorAll("[data-i18n]").forEach((element) => {
      const key = element.getAttribute("data-i18n");
      if (!key || !catalog.messages[key] || element.children.length > 0) return;
      element.textContent = t(key, catalog.messages[key]);
    });
    [
      ["data-i18n-placeholder", "placeholder"],
      ["data-i18n-aria-label", "aria-label"],
      ["data-i18n-title", "title"],
    ].forEach(([dataAttribute, targetAttribute]) => {
      document.querySelectorAll(`[${dataAttribute}]`).forEach((element) => {
        const key = element.getAttribute(dataAttribute);
        if (key && catalog.messages[key]) {
          element.setAttribute(targetAttribute, t(key, catalog.messages[key]));
        }
      });
    });
    dynamicBindings.forEach((binding, element) => {
      if (element.isConnected) element.textContent = t(binding.key, binding.fallback, binding.values);
      else dynamicBindings.delete(element);
    });
    document.documentElement.lang = translationComplete() ? locale : "en";
    window.dispatchEvent(new CustomEvent("jarvis:ui-translations-applied", {
      detail: { locale, complete: translationComplete() },
    }));
  }

  function isSafeTranslation(value, source) {
    if (typeof value !== "string" || !value.trim() || value.length > 2000 || HTML_TAG_RE.test(value)) return false;
    if ([...value].some((char) => char.charCodeAt(0) < 32 && char !== "\n" && char !== "\t")) return false;
    const sourceTokens = [...source.matchAll(PLACEHOLDER_RE)].map((match) => match[0]).sort();
    const translatedTokens = [...value.matchAll(PLACEHOLDER_RE)].map((match) => match[0]).sort();
    return sourceTokens.length === translatedTokens.length
      && sourceTokens.every((token, index) => token === translatedTokens[index]);
  }

  function writeCache() {
    const entries = Object.entries(cache.entries);
    if (entries.length > MAX_CACHE_ENTRIES) {
      entries.sort((left, right) => (left[1].lastUsed || 0) - (right[1].lastUsed || 0));
      entries.slice(0, entries.length - MAX_CACHE_ENTRIES).forEach(([key]) => delete cache.entries[key]);
    }
    cache.version = 1;
    return safeStorageSet(CACHE_KEY, JSON.stringify(cache));
  }

  function addCachedTranslations(targetLocale, targetAgent, translations) {
    const now = Date.now();
    const entries = Object.entries(translations);
    if (entries.some(([key, value]) => !catalog.messages[key] || !isSafeTranslation(value, catalog.messages[key]))) {
      throw new Error("Translation response contained an unsafe UI string.");
    }
    entries.forEach(([key, value]) => {
      cache.entries[cacheKey(targetLocale, targetAgent, key)] = { value: value.trim(), lastUsed: now };
    });
    return writeCache();
  }

  function populateLocaleSelect() {
    if (!uiLanguageSelect || !catalog) return;
    uiLanguageSelect.replaceChildren();
    for (const item of catalog.locales) {
      let label = item;
      try {
        label = new Intl.DisplayNames([item], { type: "language" }).of(item) || item;
      } catch (_error) {
        label = item;
      }
      const option = document.createElement("option");
      option.value = item;
      option.textContent = `${label} (${item})`;
      uiLanguageSelect.appendChild(option);
    }
    locale = chooseInitialLocale(catalog.locales);
    uiLanguageSelect.value = locale;
  }

  async function populateAgentSelect() {
    if (!agentSelect) return;
    agentSelect.replaceChildren();
    try {
      const response = await fetch("/agents", { cache: "no-store" });
      if (!response.ok) throw new Error("No configured translation model is available.");
      const manifest = await response.json();
      const agents = Array.isArray(manifest.agents) ? manifest.agents : [];
      if (manifest.mode === "parallel" && agents.length) {
        agents.forEach((agent) => {
          if (!agent || typeof agent.id !== "string" || typeof agent.model !== "string") return;
          const option = document.createElement("option");
          option.value = agent.id;
          option.textContent = `${agent.id} — ${agent.model} (${agent.provider})`;
          agentSelect.appendChild(option);
        });
      } else if (manifest.mode === "legacy") {
        const option = document.createElement("option");
        option.value = "legacy";
        option.textContent = t("ui.legacyAgent", "Legacy configured model");
        agentSelect.appendChild(option);
      }
      if (!agentSelect.options.length) throw new Error("No configured translation model is available.");
      const stored = safeStorageGet(AGENT_KEY);
      agentId = [...agentSelect.options].some((option) => option.value === stored)
        ? stored
        : agentSelect.options[0].value;
      agentSelect.value = agentId;
      setLocale(locale);
    } catch (_error) {
      agentId = "";
      const option = document.createElement("option");
      option.value = "";
      option.textContent = t("ui.noAgent", "No configured model");
      agentSelect.appendChild(option);
      updateControls();
      if (statusElement) setText(statusElement, "ui.noModel", "Configure a translation model before translating the interface.");
    }
  }

  function saveSelection(key, value) {
    safeStorageSet(key, value);
  }

  function updateControls() {
    if (translateButton) {
      translateButton.disabled = !agentId || locale === "en-GB" || !consentInput?.checked;
    }
  }

  function setLocale(nextLocale) {
    if (!catalog || !catalog.locales.includes(nextLocale)) return;
    locale = nextLocale;
    saveSelection(LOCALE_KEY, locale);
    applyStaticText();
    if (translationComplete()) {
      if (statusElement) setText(statusElement, "ui.cached", "Using the saved translation for {{locale}}.", { locale });
    } else if (locale !== "en-GB") {
      if (statusElement) setText(statusElement, "ui.translationRequired", "Most interface text is still in English. Translate it to apply this language.");
    } else if (statusElement) {
      setText(statusElement, "ui.ready", "Choose a language and model, agree to the disclosure, then translate. English remains active until translation succeeds.");
    }
    updateControls();
  }

  async function translateSelectedLocale() {
    if (!catalog || !agentId) {
      if (statusElement) setText(statusElement, "ui.noModel", "Configure a translation model before translating the interface.");
      return;
    }
    if (locale === "en-GB") {
      applyStaticText();
      if (statusElement) setText(statusElement, "ui.ready", "The interface is already in English.");
      return;
    }
    if (!consentInput?.checked) {
      if (statusElement) setText(statusElement, "ui.needsConsent", "Agree to the interface-only disclosure before translating.");
      return;
    }

    const targetLocale = locale;
    const targetAgent = agentId;
    const bootstrapKeys = new Set(Object.keys(catalog.bootstrap?.[targetLocale] || {}));
    const missing = Object.keys(catalog.messages).filter((key) =>
      !bootstrapKeys.has(key) && !cache.entries[cacheKey(targetLocale, targetAgent, key)]
    );
    if (!missing.length) {
      applyStaticText();
      if (statusElement) setText(statusElement, "ui.cached", "Using the saved translation for {{locale}}.", { locale });
      updateControls();
      return;
    }

    if (translateButton) translateButton.disabled = true;
    if (statusElement) setText(statusElement, "ui.translating", "Translating fixed interface labels…");
    try {
      for (let offset = 0; offset < missing.length; offset += catalog.max_keys_per_request) {
        const keys = missing.slice(offset, offset + catalog.max_keys_per_request);
        const response = await fetch("/xlate", {
          method: "POST",
          cache: "no-store",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ locale: targetLocale, agent_id: targetAgent, keys }),
        });
        const body = await response.json();
        if (!response.ok) throw new Error(typeof body.error === "string" ? body.error : "Translation request failed.");
        if (
          body.locale !== targetLocale
          || body.version !== catalog.version
          || !body.translations
          || Object.keys(body.translations).length !== keys.length
          || keys.some((key) => !Object.prototype.hasOwnProperty.call(body.translations, key))
        ) throw new Error("Translation response did not match the requested interface messages.");
        addCachedTranslations(targetLocale, targetAgent, body.translations);
      }
      if (!translationComplete(targetLocale, targetAgent)) throw new Error("The translation is incomplete; retry to finish it.");
      if (locale === targetLocale && agentId === targetAgent) applyStaticText();
      if (statusElement && locale === targetLocale && agentId === targetAgent) {
        const key = persistentStorageAvailable ? "ui.completed" : "ui.cacheUnavailable";
        setText(statusElement, key, persistentStorageAvailable
          ? "Interface translated. Model-generated text may need review."
          : "Translation applied, but this browser could not save it locally.");
      }
    } catch (error) {
      const message = error instanceof Error ? error.message : "Translation failed. The interface remains in English.";
      if (statusElement) statusElement.textContent = message;
    } finally {
      updateControls();
    }
  }

  window.JarvisI18n = {
    t,
    setText,
    setPlainText,
    apply: applyStaticText,
    currentLocale: () => locale,
  };

  if (uiLanguageSelect) {
    uiLanguageSelect.addEventListener("change", () => setLocale(uiLanguageSelect.value));
  }
  if (agentSelect) {
    agentSelect.addEventListener("change", () => {
      agentId = agentSelect.value;
      saveSelection(AGENT_KEY, agentId);
      setLocale(locale);
    });
  }
  if (consentInput) consentInput.addEventListener("change", updateControls);
  if (translateButton) translateButton.addEventListener("click", translateSelectedLocale);

  readCache();
  fetch("/i18n/catalog", { cache: "no-store" })
    .then((response) => {
      if (!response.ok) throw new Error("The interface translation catalog is unavailable.");
      return response.json();
    })
    .then((data) => {
      if (
        !data || data.version !== 1 || !Array.isArray(data.locales)
        || !data.messages || typeof data.messages !== "object"
        || !data.bootstrap || typeof data.bootstrap !== "object"
        || !Number.isInteger(data.max_keys_per_request) || data.max_keys_per_request < 1
      ) throw new Error("The interface translation catalog is invalid.");
      catalog = data;
      sanitizeCache();
      populateLocaleSelect();
      applyStaticText();
      populateAgentSelect();
      if (locale !== "en-GB" && !translationComplete()) {
        setText(statusElement, "ui.translationRequired", "Most interface text is still in English. Translate it to apply this language.");
      }
    })
    .catch((error) => {
      if (statusElement) statusElement.textContent = error.message || "Interface localization is unavailable.";
    });

  function t(key, fallback = "", values = {}) {
    const source = catalog?.messages?.[key] || fallback || key;
    const bootstrap = catalog?.bootstrap?.[locale]?.[key];
    const cached = cache.entries[cacheKey(locale, agentId, key)]?.value;
    const useCache = locale === "en-GB" || translationComplete();
    const text = useCache ? (cached || bootstrap || source) : (bootstrap || source);
    return text.replace(PLACEHOLDER_RE, (placeholder, name) =>
      Object.prototype.hasOwnProperty.call(values || {}, name) ? String(values[name]) : placeholder
    );
  }
})();
