/* Two-way browser voice with a selectable BCP-47 speech language. */
(function () {
  const FINISH_MS = 900;
  const LOCAL_RECORDING_MS = 15000;
  const MAX_LOCAL_AUDIO_BYTES = 5 * 1024 * 1024;
  const VOICE_LANGUAGE_PRESETS = [
    "ar-SA", "de-DE", "en-GB", "es-ES", "fr-FR", "hi-IN", "id-ID", "it-IT",
    "ja-JP", "ko-KR", "nl-NL", "pl-PL", "pt-BR", "ru-RU", "tr-TR", "zh-CN",
  ];
  const params = new URLSearchParams(window.location.search);
  const isMuted = params.get("mute") === "1";

  let audioUnlocked = false;
  let pendingLine = null;
  let preferredVoice = null;
  let localSpeechFallbackAvailable = false;
  let localSystemSpeechActive = false;
  let localSpeechStopPromise = null;
  let localSpeechGeneration = 0;
  let recognition = null;
  let isListening = false;
  let finishTimer = null;
  let bufferedTranscript = "";
  let localRecorder = null;
  let localStream = null;
  let localChunks = [];
  let localStopTimer = null;
  let localRecordingStarting = false;
  let localTranscriptionPending = false;
  let localRecordingError = "";
  let localStopPromise = null;

  const micBtn = document.getElementById("mic-btn");
  const localTtsToggle = document.getElementById("local-tts-toggle");
  const localTtsStatus = document.getElementById("local-tts-status");
  const localWhisperToggle = document.getElementById("local-whisper-toggle");
  const languageSelect = document.getElementById("voice-language");
  const languageStatus = document.getElementById("voice-language-status");
  const i18n = window.JarvisI18n;
  let speechLanguage = null;

  function t(key, fallback, values = {}) {
    return i18n ? i18n.t(key, fallback, values) : fallback.replace(/\{\{([A-Za-z]+)\}\}/g, (_match, name) => String(values[name] ?? ""));
  }

  function setUiText(element, key, fallback, values = {}) {
    if (i18n) i18n.setText(element, key, fallback, values);
    else if (element) element.textContent = t(key, fallback, values);
  }

  function normalizeLanguageTag(value) {
    if (typeof value !== "string") return "";
    const tag = value.trim().replace(/_/g, "-");
    if (!/^[a-z]{2,3}(?:-[A-Za-z0-9]{2,8})*$/i.test(tag)) return "";
    try {
      return Intl.getCanonicalLocales(tag)[0] || "";
    } catch (_error) {
      return "";
    }
  }

  function availableLanguages() {
    const languages = new Set(VOICE_LANGUAGE_PRESETS);
    const navigator = window.navigator || {};
    for (const locale of [navigator.language, ...(navigator.languages || [])]) {
      const normalized = normalizeLanguageTag(locale);
      if (normalized) languages.add(normalized);
    }
    if (speechLanguage) languages.add(speechLanguage);
    if ("speechSynthesis" in window) {
      for (const voice of window.speechSynthesis.getVoices() || []) {
        const normalized = normalizeLanguageTag(voice.lang);
        if (normalized) languages.add(normalized);
      }
    }
    return [...languages].sort((left, right) => left.localeCompare(right));
  }

  function defaultLanguage(languages) {
    const browserLanguage = normalizeLanguageTag((window.navigator || {}).language);
    if (browserLanguage && !browserLanguage.toLowerCase().startsWith("en")) return browserLanguage;
    if (languages.includes("en-GB")) return "en-GB";
    if (languages.includes("en-US")) return "en-US";
    return browserLanguage || languages[0] || "en-GB";
  }

  function localeLabel(locale) {
    try {
      return new Intl.DisplayNames([locale], { type: "language" }).of(locale) || locale;
    } catch (_error) {
      return locale;
    }
  }

  function populateLanguageOptions() {
    const languages = availableLanguages();
    if (!speechLanguage) speechLanguage = defaultLanguage(languages);
    if (!languageSelect) return;

    const selected = languages.includes(speechLanguage) ? speechLanguage : defaultLanguage(languages);
    languageSelect.replaceChildren();
    for (const locale of languages) {
      const option = document.createElement("option");
      option.value = locale;
      option.textContent = `${localeLabel(locale)} (${locale})`;
      languageSelect.appendChild(option);
    }
    speechLanguage = selected;
    languageSelect.value = selected;
  }

  function selectedLanguage() {
    return speechLanguage || "en-GB";
  }

  function isEnglishLanguage() {
    const language = selectedLanguage().toLowerCase();
    return language === "en" || language.startsWith("en-");
  }

  function localWhisperSupportsSelectedLanguage() {
    const localVoice = window.JarvisLocalVoice;
    if (localVoice && typeof localVoice.supportsLanguage === "function") {
      return localVoice.supportsLanguage(selectedLanguage());
    }
    return isEnglishLanguage();
  }

  populateLanguageOptions();

  function localTtsOnly() {
    return Boolean(localTtsToggle && localTtsToggle.checked);
  }

  function pickVoice(requireLocal = localTtsOnly()) {
    if (!("speechSynthesis" in window)) return null;
    let voices = window.speechSynthesis.getVoices() || [];
    if (requireLocal) voices = voices.filter((voice) => voice.localService === true);
    if (!voices.length) return null;

    const locale = selectedLanguage().toLowerCase();
    const exactVoices = voices.filter((voice) => normalizeLanguageTag(voice.lang).toLowerCase() === locale);
    const languagePrefix = locale.split("-")[0];
    const sameLanguageVoices = voices.filter((voice) =>
      normalizeLanguageTag(voice.lang).toLowerCase().startsWith(`${languagePrefix}-`)
    );
    const matchingVoices = exactVoices.length ? exactVoices : sameLanguageVoices;
    if (!matchingVoices.length) return null;

    const gbVoices = matchingVoices.filter((voice) =>
      normalizeLanguageTag(voice.lang).toLowerCase().startsWith("en-gb")
    );
    const namedMale = gbVoices.find((v) =>
      /daniel|oliver|arthur|ryan|george|google uk english male/i.test(v.name)
    );
    return namedMale || gbVoices[0] || matchingVoices[0];
  }

  function updateLocalTtsStatus() {
    if (!localTtsStatus) return;
    if (!localTtsOnly()) {
      if (i18n) i18n.setPlainText(localTtsStatus, "");
      else localTtsStatus.textContent = "";
      return;
    }
    preferredVoice = pickVoice(true);
    if (preferredVoice || localSpeechFallbackAvailable) {
      setUiText(localTtsStatus, "voice.localSelected", "Local device voice selected.");
    } else {
      setUiText(
        localTtsStatus,
        "voice.noLocalVoice",
        "No local speech voice for {{locale}}; remote voices will not be used.",
        { locale: selectedLanguage() },
      );
    }
  }

  function updateLanguageStatus() {
    if (!languageStatus) return;
    const messages = [];
    if ("speechSynthesis" in window && !pickVoice(localTtsOnly()) && !(localTtsOnly() && localSpeechFallbackAvailable)) {
      messages.push(localTtsOnly()
        ? t("voice.noLocalVoice", "No local speech voice for {{locale}}; remote voices will not be used.", { locale: selectedLanguage() })
        : t("voice.noInstalledVoice", "No installed speech voice for {{locale}}; browser default may be used.", { locale: selectedLanguage() }));
    }

    if (localWhisperToggle && localWhisperToggle.checked) {
      messages.push(localWhisperSupportsSelectedLanguage()
        ? t("voice.whisperSupported", "Selected language is supported by the verified local model.")
        : t("voice.whisperUnsupported", "Selected language is not supported by the configured local Whisper model."));
    } else {
      messages.push(t("voice.browserRemote", "Browser speech recognition may use a remote service."));
    }
    const message = messages.join(" ");
    if (i18n) i18n.setPlainText(languageStatus, message);
    else languageStatus.textContent = message;
  }

  async function refreshLocalSpeechFallback() {
    localSpeechFallbackAvailable = false;
    try {
      const response = await fetch("/voice/speech/status", { cache: "no-store" });
      const data = await response.json();
      localSpeechFallbackAvailable = response.ok && data.available === true;
    } catch (_error) {
      localSpeechFallbackAvailable = false;
    }
    updateLocalTtsStatus();
    updateLanguageStatus();
    if (audioUnlocked && pendingLine && localSpeechFallbackAvailable) {
      const line = pendingLine;
      pendingLine = null;
      speak(line);
    }
  }

  if ("speechSynthesis" in window) {
    preferredVoice = pickVoice(false);
    window.speechSynthesis.onvoiceschanged = () => {
      populateLanguageOptions();
      preferredVoice = pickVoice();
      updateLocalTtsStatus();
      updateLanguageStatus();
      if (localTtsOnly() && !preferredVoice) void refreshLocalSpeechFallback();
    };
  }

  if (languageSelect) {
    languageSelect.addEventListener("change", () => {
      const locale = normalizeLanguageTag(languageSelect.value);
      if (!locale) return;
      speechLanguage = locale;
      stopSpeaking();
      preferredVoice = pickVoice();
      updateLocalTtsStatus();
      if (localTtsOnly() && !preferredVoice) void refreshLocalSpeechFallback();
      updateLanguageStatus();
      updateLanguageStatus();
    });
  }

  if (localTtsToggle) {
    localTtsToggle.addEventListener("change", async () => {
      stopSpeaking();
      localSpeechFallbackAvailable = false;
      preferredVoice = pickVoice();
      updateLocalTtsStatus();
      if (localTtsOnly() && !preferredVoice) await refreshLocalSpeechFallback();
    });
    updateLocalTtsStatus();
  }
  if (localWhisperToggle) {
    localWhisperToggle.addEventListener("change", updateLanguageStatus);
  }
  updateLanguageStatus();
  window.addEventListener("jarvis:ui-translations-applied", () => {
    updateLocalTtsStatus();
    updateLanguageStatus();
    if (isListening) setMicUI(true);
    else if (localTranscriptionPending && window.JarvisChat) {
      window.JarvisChat.setStatus(t("voice.transcribingLocally", "● transcribing locally…"), true);
    } else if (localRecordingStarting && window.JarvisChat) {
      window.JarvisChat.setStatus(t("voice.requestingMicrophone", "● requesting microphone…"), true);
    }
  });

  function unlockAudio() {
    if (audioUnlocked) return;
    audioUnlocked = true;
    if ("speechSynthesis" in window && !isMuted) {
      preferredVoice = pickVoice(localTtsOnly());
      if (!localTtsOnly() || preferredVoice) {
        // Prime speechSynthesis inside user gesture
        const prime = new SpeechSynthesisUtterance("");
        prime.volume = 0;
        if (preferredVoice) {
          prime.voice = preferredVoice;
          prime.lang = preferredVoice.lang;
        }
        window.speechSynthesis.speak(prime);
      }
    }
    if (pendingLine) {
      const line = pendingLine;
      pendingLine = null;
      speak(line);
    }
  }

  ["pointerdown", "keydown"].forEach((ev) => {
    window.addEventListener(ev, unlockAudio, { once: true, passive: true });
  });

  function stopSpeaking() {
    if ("speechSynthesis" in window) {
      window.speechSynthesis.cancel();
    }
    localSpeechGeneration += 1;
    void cancelLocalSystemSpeech();
  }

  function speak(text) {
    const clean = (text || "").trim();
    if (!clean || isMuted) return;
    const requireLocal = localTtsOnly();
    const voice = pickVoice(requireLocal);
    if (requireLocal && (!voice || voice.localService !== true)) {
      preferredVoice = null;
      updateLocalTtsStatus();
      if (!audioUnlocked) {
        pendingLine = clean;
        return;
      }
      if (localSpeechFallbackAvailable) return speakThroughLocalSystem(clean);
      return;
    }
    if (!("speechSynthesis" in window)) return;
    if (!audioUnlocked) {
      pendingLine = clean;
      return;
    }
    stopSpeaking();
    const utter = new SpeechSynthesisUtterance(clean);
    preferredVoice = voice;
    if (voice) utter.voice = voice;
    utter.lang = selectedLanguage();
    utter.rate = 1.02;
    utter.pitch = 0.96;
    window.speechSynthesis.speak(utter);
  }

  function splitLocalSpeech(text) {
    const chunks = [];
    let remaining = text;
    while (remaining.length > 1200) {
      let splitAt = remaining.lastIndexOf(" ", 1200);
      if (splitAt < 600) splitAt = 1200;
      chunks.push(remaining.slice(0, splitAt).trim());
      remaining = remaining.slice(splitAt).trimStart();
    }
    if (remaining) chunks.push(remaining);
    return chunks;
  }

  function cancelLocalSystemSpeech(keepalive = false) {
    if (localSpeechStopPromise) return localSpeechStopPromise;
    if (!localSystemSpeechActive) return Promise.resolve();
    localSystemSpeechActive = false;
    localSpeechStopPromise = fetch("/voice/speak/stop", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: "{}",
      keepalive,
    }).then(async (response) => {
      if (!response.ok) {
        const data = await response.json();
        throw new Error(data.error || "Local speech could not be stopped.");
      }
    }).catch((error) => {
      if (localTtsStatus) localTtsStatus.textContent = error.message || "Local speech could not be stopped.";
    }).finally(() => {
      localSpeechStopPromise = null;
    });
    return localSpeechStopPromise;
  }

  async function speakThroughLocalSystem(text) {
    const generation = ++localSpeechGeneration;
    await cancelLocalSystemSpeech();
    if (generation !== localSpeechGeneration) return;
    const language = selectedLanguage().split("-")[0].toLowerCase();
    for (const chunk of splitLocalSpeech(text)) {
      if (generation !== localSpeechGeneration) return;
      localSystemSpeechActive = true;
      try {
        const response = await fetch("/voice/speak", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ text: chunk, language }),
        });
        const data = await response.json();
        if (!response.ok) throw new Error(data.error || "Local speech output failed.");
        if (generation !== localSpeechGeneration) return;
      } catch (error) {
        if (generation === localSpeechGeneration && localTtsStatus) {
          localTtsStatus.textContent = error.message || "Local speech output failed.";
        }
        return;
      } finally {
        localSystemSpeechActive = false;
      }
    }
  }

  window.addEventListener("pagehide", () => {
    localSpeechGeneration += 1;
    void cancelLocalSystemSpeech(true);
  });

  function setMicUI(listening) {
    isListening = listening;
    if (micBtn) {
      micBtn.classList.toggle("listening", listening);
      micBtn.setAttribute("aria-pressed", String(listening));
    }
    if (window.JarvisChat) {
      window.JarvisChat.setStatus(listening ? t("voice.listening", "● listening…") : "", listening);
    }
  }

  function dispatchTranscript(text) {
    const clean = (text || "").trim();
    if (!clean) return;
    if (/^(stop|wait|quiet|shut up)\b/i.test(clean)) {
      stopSpeaking();
      return;
    }
    if (window.JarvisChat) {
      window.JarvisChat.submitQuestion(clean);
    }
  }

  function stopLocalTracks() {
    if (localStream) {
      localStream.getTracks().forEach((track) => track.stop());
      localStream = null;
    }
  }

  async function submitLocalRecording(recorder) {
    if (localStopTimer) clearTimeout(localStopTimer);
    localStopTimer = null;
    localRecorder = null;
    stopLocalTracks();
    setMicUI(false);
    if (localRecordingError) {
      const message = localRecordingError;
      localRecordingError = "";
      localChunks = [];
      if (window.JarvisChat) window.JarvisChat.showAnswer(message, []);
      return;
    }

    const mimeType = recorder.mimeType || (localChunks[0] && localChunks[0].type) || "";
    const contentType = mimeType.split(";", 1)[0].trim().toLowerCase();
    const blob = new Blob(localChunks, { type: mimeType });
    localChunks = [];
    if (!new Set(["audio/webm", "audio/ogg", "audio/wav", "audio/mp4"]).has(contentType)) {
      if (window.JarvisChat) window.JarvisChat.showAnswer(t("voice.unsupportedLocalFormat", "This browser produced an unsupported local audio format."), []);
      return;
    }
    if (blob.size < 16 || blob.size > MAX_LOCAL_AUDIO_BYTES) {
      if (window.JarvisChat) window.JarvisChat.showAnswer(t("voice.localAudioLimit", "Local recording is empty or exceeds the 5 MiB limit."), []);
      return;
    }

    localTranscriptionPending = true;
    if (micBtn) micBtn.disabled = true;
    if (window.JarvisChat) window.JarvisChat.setStatus(t("voice.transcribingLocally", "● transcribing locally…"), true);
    try {
      const response = await fetch("/hear", {
        method: "POST",
        headers: {
          "Content-Type": mimeType || contentType,
          "X-Jarvis-Language": selectedLanguage().split("-")[0].toLowerCase(),
        },
        body: blob,
      });
      const data = await response.json();
      if (!response.ok || typeof data.transcript !== "string") {
        throw new Error(data.error || t("voice.localTranscriptionFailed", "Local transcription failed."));
      }
      dispatchTranscript(data.transcript);
    } catch (error) {
      if (window.JarvisChat) {
        window.JarvisChat.showAnswer(error.message || t("voice.localWorkerUnavailable", "Local Whisper worker could not be reached."), []);
      }
    } finally {
      localTranscriptionPending = false;
      if (micBtn) micBtn.disabled = false;
      if (window.JarvisChat) window.JarvisChat.setStatus("", false);
    }
  }

  function stopLocalRecording() {
    if (localRecorder && localRecorder.state === "recording") {
      localRecorder.stop();
      return localStopPromise || Promise.resolve();
    }
    return localStopPromise || Promise.resolve();
  }

  async function startLocalListening() {
    if (localRecorder && localRecorder.state === "recording") return stopLocalRecording();
    if (localRecordingStarting || localTranscriptionPending) return;
    if (!localWhisperSupportsSelectedLanguage()) {
      if (window.JarvisChat) {
        window.JarvisChat.showAnswer(
          t("voice.localLanguageUnsupported", "The selected language is not supported by the configured local Whisper model. Choose a supported language; no audio was recorded."),
          []
        );
      }
      return;
    }
    const mediaDevices = window.navigator && window.navigator.mediaDevices;
    const MediaRecorderType = window.MediaRecorder;
    if (!mediaDevices || typeof mediaDevices.getUserMedia !== "function" || !MediaRecorderType) {
      if (window.JarvisChat) window.JarvisChat.showAnswer(t("voice.recordingUnavailable", "Local recording is unavailable in this browser."), []);
      return;
    }

    localRecordingStarting = true;
    if (micBtn) micBtn.disabled = true;
    if (window.JarvisChat) window.JarvisChat.setStatus(t("voice.requestingMicrophone", "● requesting microphone…"), true);
    try {
      localStream = await mediaDevices.getUserMedia({ audio: true });
      const mimeType = ["audio/webm;codecs=opus", "audio/ogg;codecs=opus", "audio/wav", "audio/mp4"]
        .find((candidate) => !MediaRecorderType.isTypeSupported || MediaRecorderType.isTypeSupported(candidate));
      const recorder = new MediaRecorderType(localStream, mimeType ? { mimeType } : {});
      localRecorder = recorder;
      localChunks = [];
      localRecordingError = "";
      let resolveStop;
      localStopPromise = new Promise((resolve) => { resolveStop = resolve; });
      recorder.ondataavailable = (event) => {
        if (event.data && event.data.size) localChunks.push(event.data);
      };
      recorder.onerror = () => {
        localRecordingError = t("voice.localRecordingFailed", "Local microphone recording failed.");
        if (recorder.state === "recording") recorder.stop();
      };
      recorder.onstop = () => {
        submitLocalRecording(recorder)
          .catch(() => {
            if (window.JarvisChat) window.JarvisChat.showAnswer(t("voice.localTranscriptionFailed", "Local transcription failed."), []);
          })
          .finally(() => {
            resolveStop();
            localStopPromise = null;
          });
      };
      recorder.start();
      localRecordingStarting = false;
      if (micBtn) micBtn.disabled = false;
      setMicUI(true);
      if (window.JarvisChat) window.JarvisChat.setStatus(t("voice.listeningLocally", "● listening locally…"), true);
      localStopTimer = setTimeout(() => {
        if (localRecorder && localRecorder.state === "recording") localRecorder.stop();
      }, LOCAL_RECORDING_MS);
    } catch (error) {
      localRecordingStarting = false;
      localRecorder = null;
      localStopPromise = null;
      localChunks = [];
      stopLocalTracks();
      if (micBtn) micBtn.disabled = false;
      if (window.JarvisChat) {
        const message = error && error.name === "NotAllowedError"
          ? t("voice.permissionDenied", "Microphone permission was denied. Allow microphone access and try again.")
          : t("voice.localRecordingStartFailed", "Unable to start local microphone recording.");
        window.JarvisChat.showAnswer(message, []);
        window.JarvisChat.setStatus("", false);
      }
    }
  }

  function startListening() {
    unlockAudio();
    stopSpeaking();

    if (localRecorder && localRecorder.state === "recording") return stopLocalRecording();
    if (localWhisperToggle && localWhisperToggle.checked) return startLocalListening();

    const SpeechRec = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!SpeechRec) {
      if (window.JarvisChat) {
        window.JarvisChat.showAnswer(
          t("voice.browserRecognitionRequired", "Speech recognition requires Google Chrome or Microsoft Edge."),
          []
        );
      }
      return;
    }

    if (isListening && recognition) {
      recognition.stop();
      return;
    }

    recognition = new SpeechRec();
    recognition.lang = selectedLanguage();
    recognition.interimResults = true;
    recognition.continuous = true;
    bufferedTranscript = "";

    recognition.onstart = () => setMicUI(true);

    recognition.onresult = (event) => {
      let combined = "";
      for (let i = 0; i < event.results.length; i++) {
        combined += event.results[i][0].transcript + " ";
      }
      bufferedTranscript = combined.trim();

      if (/^(stop|wait)\b/i.test(bufferedTranscript)) {
        stopSpeaking();
        if (finishTimer) clearTimeout(finishTimer);
        recognition.stop();
        bufferedTranscript = "";
        return;
      }

      if (finishTimer) clearTimeout(finishTimer);
      finishTimer = setTimeout(() => {
        const finalText = bufferedTranscript;
        bufferedTranscript = "";
        if (recognition && isListening) recognition.stop();
        dispatchTranscript(finalText);
      }, FINISH_MS);
    };

    recognition.onerror = () => {
      if (finishTimer) clearTimeout(finishTimer);
      finishTimer = null;
      bufferedTranscript = "";
      setMicUI(false);
      if (window.JarvisChat) {
        window.JarvisChat.showAnswer(
          t("voice.recognitionFailed", "Speech recognition failed. Check browser microphone permission and try again."),
          []
        );
      }
    };

    recognition.onend = () => {
      if (finishTimer) clearTimeout(finishTimer);
      setMicUI(false);
      if (bufferedTranscript) {
        const finalText = bufferedTranscript;
        bufferedTranscript = "";
        dispatchTranscript(finalText);
      }
    };

    try {
      recognition.start();
    } catch (_error) {
      bufferedTranscript = "";
      setMicUI(false);
      if (window.JarvisChat) {
        window.JarvisChat.showAnswer(t("voice.recognitionStartFailed", "Unable to start speech recognition. Try again, sir."), []);
      }
    }
  }

  if (micBtn) {
    micBtn.addEventListener("click", startListening);
  }

  window.JarvisVoice = {
    speak,
    stopSpeaking,
    startListening,
    startLocalListening,
    unlockAudio,
    getSpeechLanguage: selectedLanguage,
    refreshLanguageStatus: updateLanguageStatus,
  };
})();
