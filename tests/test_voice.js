const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

function loadVoice(search = "", localTtsOnly = false, voices = [
  { name: "American Voice", lang: "en-US" },
  { name: "British Voice", lang: "en-GB" },
], localWhisper = false, localAudio = {}) {
  const handlers = {};
  const timers = new Map();
  const spoken = [];
  const submitted = [];
  const messages = [];
  const statuses = [];
  const recognitions = [];
  const localTtsToggle = {
    checked: localTtsOnly,
    addEventListener(_event, handler) { this.changeHandler = handler; },
  };
  const localTtsStatus = { textContent: "" };
  const languageStatus = { textContent: "" };
  const languageSelect = {
    value: "",
    options: [],
    addEventListener(_event, handler) { this.changeHandler = handler; },
    replaceChildren() { this.options = []; },
    appendChild(option) { this.options.push(option); },
  };
  const localWhisperToggle = {
    checked: localWhisper,
    addEventListener(_event, handler) { this.changeHandler = handler; },
  };
  const micButton = {
    classList: { toggle() {} },
    setAttribute() {},
    addEventListener(_event, handler) { this.clickHandler = handler; },
  };
  class Utterance {
    constructor(text) { this.text = text; }
  }
  class Recognition {
    constructor() {
      recognitions.push(this);
    }
    start() {
      if (this.failStart) throw new Error("recognition could not start");
      this.onstart();
    }
    stop() {
      this.onend();
    }
  }
  const window = {
    location: { search },
    addEventListener(event, handler) { handlers[event] = handler; },
    speechSynthesis: {
      getVoices: () => voices,
      speak(utterance) { spoken.push(utterance); },
      cancel() {},
    },
    SpeechRecognition: Recognition,
    MediaRecorder: localAudio.MediaRecorder,
    navigator: {
      language: "en-US",
      languages: ["en-US"],
      ...(localAudio.navigator || {}),
    },
    JarvisChat: {
      setStatus(text) { statuses.push(text); },
      showAnswer(text) { messages.push(text); },
      submitQuestion(text) { submitted.push(text); },
    },
    JarvisLocalVoice: {
      supportsLanguage(locale) {
        const supported = localAudio.supportedLanguages || ["en"];
        return supported.includes(String(locale).toLowerCase().split("-")[0]);
      },
    },
  };
  const document = {
    getElementById: (id) => id === "mic-btn"
      ? micButton
      : id === "local-tts-toggle"
        ? localTtsToggle
        : id === "local-tts-status"
          ? localTtsStatus
          : id === "voice-language"
            ? languageSelect
            : id === "voice-language-status"
              ? languageStatus
          : id === "local-whisper-toggle"
            ? localWhisperToggle
          : null,
    createElement: () => ({ value: "", textContent: "" }),
  };
  const fetch = localAudio.fetch || (async () => ({ ok: false, json: async () => ({}) }));
  const source = fs.readFileSync(path.join(__dirname, "../viewer/js/voice.js"), "utf8");
  vm.runInNewContext(source, {
    window,
    document,
    fetch,
    Blob,
    URLSearchParams,
    SpeechSynthesisUtterance: Utterance,
    setTimeout(callback) {
      timers.set(timers.size + 1, callback);
      return timers.size;
    },
    clearTimeout(id) { timers.delete(id); },
  });
  return {
    window, handlers, timers, spoken, submitted, messages, statuses, recognitions, micButton,
    localTtsToggle, localTtsStatus, localWhisperToggle, languageSelect, languageStatus,
  };
}

test("voice unlock speaks pending line using a British voice", () => {
  const state = loadVoice();
  state.window.JarvisVoice.speak("A pending answer.");
  assert.equal(state.spoken.length, 0);
  state.handlers.pointerdown();
  assert.equal(state.spoken.length, 2);
  assert.equal(state.spoken[1].text, "A pending answer.");
  assert.equal(state.spoken[1].voice.lang, "en-GB");
});

test("microphone transcript is buffered then routed to the shared chat handler", () => {
  const state = loadVoice();
  state.micButton.clickHandler();
  const recognition = state.recognitions[0];
  recognition.onresult({ results: [[{ transcript: "What are our retainer tiers" }]] });
  assert.deepEqual(state.statuses, ["● listening…"]);
  assert.equal(state.timers.size, 1);
  [...state.timers.values()][0]();
  assert.deepEqual(state.submitted, ["What are our retainer tiers"]);
});

test("recognition errors discard partial transcripts and show guidance", () => {
  const state = loadVoice();
  state.micButton.clickHandler();
  const recognition = state.recognitions[0];
  recognition.onresult({ results: [[{ transcript: "partial private text" }]] });
  recognition.onerror({ error: "not-allowed" });
  recognition.onend();
  assert.deepEqual(state.submitted, []);
  assert.match(state.messages.at(-1), /microphone permission/);
});

test("mute query prevents speech output", () => {
  const state = loadVoice("?mute=1");
  state.handlers.pointerdown();
  state.window.JarvisVoice.speak("This should remain silent.");
  assert.deepEqual(state.spoken, []);
});

test("local TTS mode only selects a locally provided voice", () => {
  const state = loadVoice("", true, [
    { name: "Remote British Voice", lang: "en-GB", localService: false },
    { name: "Local British Voice", lang: "en-GB", localService: true },
  ]);
  state.window.JarvisVoice.unlockAudio();
  state.window.JarvisVoice.speak("Local speech only.");

  const answer = state.spoken.find((utterance) => utterance.text === "Local speech only.");
  assert.equal(answer.voice.name, "Local British Voice");
  assert.equal(answer.voice.localService, true);
  assert.match(state.localTtsStatus.textContent, /Local device voice/);
});

test("local TTS does not fall back to a remote voice when no local voice exists", () => {
  const state = loadVoice("", true, [
    { name: "Remote British Voice", lang: "en-GB", localService: false },
  ]);
  state.window.JarvisVoice.unlockAudio();
  state.window.JarvisVoice.speak("Keep this local.");

  assert.deepEqual(state.spoken, []);
  assert.match(state.localTtsStatus.textContent, /remote voices will not be used/);
});

test("selected browser language controls speech output and recognition", () => {
  const spanishVoice = { name: "Spanish Voice", lang: "es-ES", localService: true };
  const state = loadVoice("", false, [
    { name: "British Voice", lang: "en-GB" },
    spanishVoice,
  ]);
  state.languageSelect.value = "es-ES";
  state.languageSelect.changeHandler();
  assert.equal(state.window.JarvisVoice.getSpeechLanguage(), "es-ES");

  state.window.JarvisVoice.unlockAudio();
  state.window.JarvisVoice.speak("Hola.");
  const spoken = state.spoken.find((utterance) => utterance.text === "Hola.");
  assert.equal(spoken.lang, "es-ES");
  assert.equal(spoken.voice, spanishVoice);

  state.micButton.clickHandler();
  assert.equal(state.recognitions[0].lang, "es-ES");
  assert.match(state.languageStatus.textContent, /remote service/);
});

test("local English-only Whisper refuses non-English recording before microphone access", async () => {
  let microphoneRequests = 0;
  const state = loadVoice("", false, [], true, {
    navigator: { mediaDevices: { getUserMedia: async () => { microphoneRequests += 1; } } },
  });
  state.languageSelect.value = "es-ES";
  state.languageSelect.changeHandler();

  await state.window.JarvisVoice.startLocalListening();

  assert.equal(microphoneRequests, 0);
  assert.match(state.messages.at(-1), /not supported by the configured local Whisper model/);
});

test("local Whisper mode records on push-to-talk, posts to loopback, then routes the transcript", async () => {
  const stoppedTracks = [];
  const stream = { getTracks: () => [{ stop() { stoppedTracks.push(true); } }] };
  const requests = [];
  class FakeMediaRecorder {
    static isTypeSupported(type) { return type === "audio/webm;codecs=opus"; }
    constructor(_stream, options) {
      this.mimeType = options.mimeType;
      this.state = "inactive";
      FakeMediaRecorder.latest = this;
    }
    start() { this.state = "recording"; }
    stop() {
      this.state = "inactive";
      this.onstop();
    }
  }
  const state = loadVoice("", false, [], true, {
    MediaRecorder: FakeMediaRecorder,
    navigator: { mediaDevices: { getUserMedia: async () => stream } },
    fetch: async (url, options) => {
      requests.push({ url, options });
      return { ok: true, json: async () => ({ transcript: "Local transcript", language: "en" }) };
    },
  });

  await state.window.JarvisVoice.startListening();
  const recorder = FakeMediaRecorder.latest;
  recorder.ondataavailable({ data: new Blob(["valid local audio bytes"], { type: recorder.mimeType }) });
  await state.window.JarvisVoice.startListening();

  assert.equal(requests.length, 1);
  assert.equal(requests[0].url, "/hear");
  assert.equal(requests[0].options.method, "POST");
  assert.match(requests[0].options.headers["Content-Type"], /audio\/webm/);
  assert.equal(requests[0].options.headers["X-Jarvis-Language"], "en");
  assert.deepEqual(state.submitted, ["Local transcript"]);
  assert.equal(stoppedTracks.length, 1);
});

test("local Whisper can record a language listed by the verified worker profile", async () => {
  const stream = { getTracks: () => [{ stop() {} }] };
  const requests = [];
  class FakeMediaRecorder {
    static isTypeSupported(type) { return type === "audio/webm;codecs=opus"; }
    constructor(_stream, options) {
      this.mimeType = options.mimeType;
      this.state = "inactive";
      FakeMediaRecorder.latest = this;
    }
    start() { this.state = "recording"; }
    stop() { this.state = "inactive"; this.onstop(); }
  }
  const state = loadVoice("", false, [], true, {
    supportedLanguages: ["en", "es"],
    MediaRecorder: FakeMediaRecorder,
    navigator: { mediaDevices: { getUserMedia: async () => stream } },
    fetch: async (url, options) => {
      requests.push({ url, options });
      return { ok: true, json: async () => ({ transcript: "Hola", language: "es" }) };
    },
  });
  state.languageSelect.value = "es-ES";
  state.languageSelect.changeHandler();

  await state.window.JarvisVoice.startLocalListening();
  const recorder = FakeMediaRecorder.latest;
  recorder.ondataavailable({ data: new Blob(["valid local audio bytes"], { type: recorder.mimeType }) });
  await state.window.JarvisVoice.startLocalListening();

  assert.equal(requests[0].options.headers["X-Jarvis-Language"], "es");
  assert.deepEqual(state.submitted, ["Hola"]);
});
