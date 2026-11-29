/* Local-only hand tracking. Camera access starts only after the user presses Start. */
(function () {
  const MODEL_URL = "/vendor/mediapipe/hand_landmarker.task";
  const ASSET_MANIFEST_URL = "/vendor/mediapipe/assets.json";
  const WASM_ROOT = "/vendor/mediapipe/wasm";
  const EXPECTED_MODEL_SHA256 = "fbc2a30080c3c557093b5ddfc334698132eb341044ccee322ccf8bcf3607cde1";
  const MAX_MODEL_BYTES = 10 * 1024 * 1024;
  const FRAME_INTERVAL_MS = 120;
  const CONNECTIONS = [
    [0, 1], [1, 2], [2, 3], [3, 4],
    [0, 5], [5, 6], [6, 7], [7, 8],
    [0, 9], [9, 10], [10, 11], [11, 12],
    [0, 13], [13, 14], [14, 15], [15, 16],
    [0, 17], [17, 18], [18, 19], [19, 20],
    [5, 9], [9, 13], [13, 17],
  ];

  const openButton = document.getElementById("holo-btn");
  const dialog = document.getElementById("holo-dialog");
  const startButton = document.getElementById("holo-start");
  const stopButton = document.getElementById("holo-stop");
  const closeButton = document.getElementById("holo-close");
  const statusElement = document.getElementById("holo-status");
  const video = document.getElementById("holo-video");
  const canvas = document.getElementById("holo-canvas");
  const context = canvas && canvas.getContext("2d");
  const i18n = window.JarvisI18n;

  function t(key, fallback, values = {}) {
    return i18n ? i18n.t(key, fallback, values) : fallback.replace(/\{\{([A-Za-z]+)\}\}/g, (_match, name) => String(values[name] ?? ""));
  }

  function setUiStatus(key, fallback, values = {}) {
    if (i18n) i18n.setText(statusElement, key, fallback, values);
    else if (statusElement) statusElement.textContent = t(key, fallback, values);
  }

  let stream = null;
  let landmarker = null;
  let animationFrame = 0;
  let lastFrameAt = 0;
  let running = false;
  let starting = false;
  let attemptId = 0;
  let previousActionGesture = null;
  let lastGestureActionAt = -Infinity;
  const PINCH_ACTION_COOLDOWN_MS = 1200;

  function classifyGesture(landmarks) {
    if (!Array.isArray(landmarks) || landmarks.length < 21) return "No hand";
    const thumb = landmarks[4];
    const index = landmarks[8];
    const distance = Math.hypot(thumb.x - index.x, thumb.y - index.y);
    if (distance < 0.05) return "Pinch";
    const wrist = landmarks[0];
    const extended = [
      [6, 8], [10, 12], [14, 16], [18, 20],
    ].map(([pip, tip]) => {
      const pipDistance = Math.hypot(landmarks[pip].x - wrist.x, landmarks[pip].y - wrist.y);
      const tipDistance = Math.hypot(landmarks[tip].x - wrist.x, landmarks[tip].y - wrist.y);
      return tipDistance > pipDistance * 1.15;
    });
    if (extended[0] && extended[1] && !extended[2] && !extended[3]) return "Peace";
    return "Hand tracked";
  }

  function processLandmarks(hands, timestamp = Date.now()) {
    const gestures = hands.map(classifyGesture);
    const actionGesture = gestures.find((gesture) => gesture === "Pinch" || gesture === "Peace") || null;
    let actionStatus = "";
    if (
      actionGesture
      && actionGesture !== previousActionGesture
      && timestamp - lastGestureActionAt >= PINCH_ACTION_COOLDOWN_MS
    ) {
      const galaxy = window.JarvisGalaxy;
      if (actionGesture === "Pinch" && galaxy && typeof galaxy.toggleIdleDrift === "function") {
        const enabled = galaxy.toggleIdleDrift();
        actionStatus = t(enabled ? "holo.orbitResumed" : "holo.orbitPaused", enabled ? "Orbit resumed" : "Orbit paused");
        lastGestureActionAt = timestamp;
      } else if (actionGesture === "Peace" && galaxy && typeof galaxy.resetCamera === "function") {
        galaxy.resetCamera();
        actionStatus = t("holo.cameraReset", "Camera reset");
        lastGestureActionAt = timestamp;
      } else {
        actionStatus = t("holo.gestureUnavailable", "Gesture control unavailable");
      }
    }
    previousActionGesture = actionGesture;
    return { gestures, actionStatus };
  }

  function drawLandmarks(hands) {
    if (!context || !canvas || !video) return;
    const width = video.videoWidth || 640;
    const height = video.videoHeight || 480;
    if (canvas.width !== width || canvas.height !== height) {
      canvas.width = width;
      canvas.height = height;
    }
    context.clearRect(0, 0, width, height);
    context.lineWidth = Math.max(2, width / 320);
    context.strokeStyle = "#58c4ff";
    context.fillStyle = "#f6b93b";

    for (const hand of hands) {
      for (const [from, to] of CONNECTIONS) {
        const first = hand[from];
        const second = hand[to];
        context.beginPath();
        context.moveTo(first.x * width, first.y * height);
        context.lineTo(second.x * width, second.y * height);
        context.stroke();
      }
      for (const landmark of hand) {
        context.beginPath();
        context.arc(landmark.x * width, landmark.y * height, context.lineWidth * 1.5, 0, Math.PI * 2);
        context.fill();
      }
    }
  }

  async function loadLandmarker() {
    const manifestResponse = await fetch(ASSET_MANIFEST_URL, { cache: "no-store" });
    if (!manifestResponse.ok) {
      throw new Error(t("holo.assetsRequired", "Run the local HOLO asset setup before starting."));
    }
    const manifest = await manifestResponse.json();
    if (
      manifest.package !== "@mediapipe/tasks-vision"
      || manifest.version !== "1.2.3"
      || manifest.model?.sha256 !== EXPECTED_MODEL_SHA256
    ) {
      throw new Error(t("holo.manifestMismatch", "Local HOLO asset manifest does not match the pinned version."));
    }

    const modelResponse = await fetch(MODEL_URL, { cache: "no-store" });
    if (!modelResponse.ok) throw new Error(t("holo.modelReadFailed", "The local hand-tracking model could not be read."));
    const modelBuffer = await modelResponse.arrayBuffer();
    if (modelBuffer.byteLength === 0 || modelBuffer.byteLength > MAX_MODEL_BYTES) {
      throw new Error(t("holo.modelSizeInvalid", "The local hand-tracking model has an invalid size."));
    }
    if (!window.crypto || !window.crypto.subtle) {
      throw new Error(t("holo.cryptoUnavailable", "This browser cannot verify the local hand-tracking model."));
    }
    const digest = await window.crypto.subtle.digest("SHA-256", modelBuffer);
    const actualHash = [...new Uint8Array(digest)]
      .map((value) => value.toString(16).padStart(2, "0"))
      .join("");
    if (actualHash !== EXPECTED_MODEL_SHA256) {
      throw new Error(t("holo.modelHashMismatch", "The local hand-tracking model failed its SHA-256 check."));
    }

    const { FilesetResolver, HandLandmarker } = await import("/vendor/mediapipe/vision_bundle.mjs");
    const vision = await FilesetResolver.forVisionTasks(WASM_ROOT);
    return HandLandmarker.createFromOptions(vision, {
      baseOptions: { modelAssetBuffer: new Uint8Array(modelBuffer), delegate: "CPU" },
      runningMode: "VIDEO",
      numHands: 2,
      minHandDetectionConfidence: 0.55,
      minHandPresenceConfidence: 0.55,
      minTrackingConfidence: 0.55,
    });
  }

  function stopCamera() {
    attemptId += 1;
    starting = false;
    running = false;
    if (animationFrame) cancelAnimationFrame(animationFrame);
    animationFrame = 0;
    if (landmarker) {
      landmarker.close();
      landmarker = null;
    }
    if (stream) {
      stream.getTracks().forEach((track) => track.stop());
      stream = null;
    }
    if (video) {
      video.pause();
      video.srcObject = null;
    }
    if (context && canvas) context.clearRect(0, 0, canvas.width, canvas.height);
    if (startButton) startButton.disabled = false;
    if (stopButton) stopButton.disabled = true;
  }

  function closeDialog() {
    stopCamera();
    if (dialog && dialog.open) dialog.close();
  }

  function renderLoop(timestamp) {
    if (!running || !landmarker || !video) return;
    animationFrame = requestAnimationFrame(renderLoop);
    if (video.readyState < 2 || timestamp - lastFrameAt < FRAME_INTERVAL_MS) return;
    lastFrameAt = timestamp;
    try {
      const result = landmarker.detectForVideo(video, timestamp);
      const hands = Array.isArray(result.landmarks) ? result.landmarks : [];
      drawLandmarks(hands);
      const { gestures, actionStatus } = processLandmarks(hands, timestamp);
      if (hands.length === 0) {
        setUiStatus("holo.noHands", "No hands detected. Frames remain in this browser.{{action}}", {
          action: actionStatus ? ` ${actionStatus}.` : "",
        });
      } else {
        const labels = {
          "No hand": ["holo.noHand", "No hand"],
          Pinch: ["holo.pinch", "Pinch"],
          Peace: ["holo.peace", "Peace"],
          "Hand tracked": ["holo.handTracked", "Hand tracked"],
        };
        const translatedGestures = gestures.map((gesture) => {
          const entry = labels[gesture];
          return entry ? t(entry[0], entry[1]) : gesture;
        });
        setUiStatus("holo.handDetected", "{{count}} hand(s) detected · {{gestures}} · local only{{action}}", {
          count: hands.length,
          gestures: translatedGestures.join(", "),
          action: actionStatus ? ` · ${actionStatus}` : "",
        });
      }
    } catch (_error) {
      stopCamera();
      setUiStatus("holo.inferenceStopped", "Local hand tracking stopped after an inference error.");
    }
  }

  async function startCamera() {
    if (starting || running) return;
    const currentAttempt = ++attemptId;
    starting = true;
    if (startButton) startButton.disabled = true;
    setUiStatus("holo.loadingModel", "Loading the verified local hand-tracking model…");
    let loadedLandmarker = null;
    try {
      loadedLandmarker = await loadLandmarker();
      if (currentAttempt !== attemptId || !dialog?.open) {
        loadedLandmarker.close();
        return;
      }
      const mediaDevices = window.navigator && window.navigator.mediaDevices;
      if (!mediaDevices || typeof mediaDevices.getUserMedia !== "function") {
        throw new Error(t("holo.cameraUnavailable", "Camera access is unavailable in this browser."));
      }
      stream = await mediaDevices.getUserMedia({
        video: { width: { ideal: 640, max: 640 }, height: { ideal: 480, max: 480 }, frameRate: { ideal: 15, max: 15 } },
        audio: false,
      });
      if (currentAttempt !== attemptId || !dialog?.open) {
        stream.getTracks().forEach((track) => track.stop());
        stream = null;
        loadedLandmarker.close();
        return;
      }
      landmarker = loadedLandmarker;
      loadedLandmarker = null;
      video.srcObject = stream;
      await video.play();
      if (currentAttempt !== attemptId || !dialog?.open) {
        stopCamera();
        return;
      }
      starting = false;
      running = true;
      if (stopButton) stopButton.disabled = false;
      setUiStatus("holo.active", "Local hand tracking active. No audio is captured and frames are not uploaded.");
      animationFrame = requestAnimationFrame(renderLoop);
    } catch (error) {
      if (loadedLandmarker) loadedLandmarker.close();
      stopCamera();
      const message = error && typeof error.message === "string" ? error.message : "Unknown setup error.";
      setUiStatus("holo.startFailed", "Unable to start local hand tracking: {{error}}", { error: message });
    }
  }

  if (openButton && dialog) {
    openButton.addEventListener("click", () => {
      if (typeof dialog.showModal !== "function") {
        setUiStatus("holo.dialogUnsupported", "Local HOLO requires a browser with native dialog support.");
        return;
      }
      if (!dialog.open) {
        setUiStatus("holo.cameraOffStart", "Camera is off. Start tracking to request camera permission.");
        dialog.showModal();
      }
    });
    dialog.addEventListener("close", () => {
      stopCamera();
      setUiStatus("holo.cameraOffLocal", "Camera is off. Frames are processed locally when tracking is active.");
    });
    dialog.addEventListener("cancel", (event) => {
      event.preventDefault();
      closeDialog();
    });
  }
  if (startButton) startButton.addEventListener("click", startCamera);
  if (stopButton) stopButton.addEventListener("click", () => {
    stopCamera();
    setUiStatus("holo.trackingStopped", "Tracking stopped. Camera is off.");
  });
  if (closeButton) closeButton.addEventListener("click", closeDialog);
  document.addEventListener("visibilitychange", () => {
    if (document.hidden && dialog && dialog.open) closeDialog();
  });
  window.addEventListener("pagehide", stopCamera);

  window.JarvisHolo = { start: startCamera, stop: stopCamera, classifyGesture, processLandmarks };
})();
