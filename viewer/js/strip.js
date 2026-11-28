/* Reflex Strip + Model Chip + Screen Sight capture controller */
(function () {
  const stripEl = document.getElementById("reflex-strip");
  const modelChip = document.getElementById("model-chip");
  const filmingPill = document.getElementById("filming-pill");
  const sightBtn = document.getElementById("sight-btn");
  const i18n = window.JarvisI18n;

  function t(key, fallback) {
    return i18n ? i18n.t(key, fallback) : fallback;
  }

  let screenStream = null;

  function renderStrip(data) {
    if (!stripEl || !data || !data.prepass) return;
    const ans = data.prepass.answers || {};
    const vault = data.vault || {};
    const judge = data.judge || {};
    const cost = typeof data.prepass.cost_usd === "number" ? data.prepass.cost_usd.toFixed(6) : "0.000000";

    stripEl.textContent = "";
    const chips = [
      `lane: ${ans.lane || "?"}`,
      `complete: ${Math.round((ans.complete || 0) * 100)}%`,
      `addr: ${Math.round((ans.addressed || 0) * 100)}%`,
      `stakes: ${Math.round((ans.stakes || 0) * 100)}%`,
      `vault: ${vault.verdict || "n/a"} (${vault.extent || 0})`,
      `${data.prepass.ms || 0}ms · $${cost}`,
    ];
    chips.forEach((label) => {
      const chip = document.createElement("span");
      chip.className = "strip-chip";
      chip.textContent = label;
      stripEl.appendChild(chip);
    });
    if (judge.blocked) {
      const warn = document.createElement("span");
      warn.className = "strip-chip strip-warn";
      warn.textContent = t("strip.judgeBlocked", "JUDGE BLOCKED UNBACKED CLAIM");
      stripEl.appendChild(warn);
    }
    stripEl.classList.add("visible");
  }

  function updateModelChip(modelMeta) {
    if (!modelChip || !modelMeta) return;
    modelChip.textContent = modelMeta.label || modelMeta.model || "Opus";
  }

  function updateFilmingPill(filming) {
    if (!filmingPill || !filming) return;
    filmingPill.classList.toggle("active", Boolean(filming.recording_mode));
  }

  async function captureAndAsk(question) {
    try {
      if (!screenStream || !screenStream.active) {
        screenStream = await navigator.mediaDevices.getDisplayMedia({ video: true, audio: false });
      }
      const track = screenStream.getVideoTracks()[0];
      if (!track || track.readyState !== "live") {
        throw new Error("Screen share ended.");
      }
      const video = document.createElement("video");
      video.srcObject = screenStream;
      await video.play();
      const canvas = document.createElement("canvas");
      canvas.width = Math.min(1280, video.videoWidth || 1280);
      canvas.height = Math.round((canvas.width / (video.videoWidth || 1280)) * (video.videoHeight || 720));
      const ctx = canvas.getContext("2d");
      ctx.drawImage(video, 0, 0, canvas.width, canvas.height);
      video.srcObject = null;
      const jpegDataUrl = canvas.toDataURL("image/jpeg", 0.82);

      if (window.JarvisChat) window.JarvisChat.setStatus(t("chat.analyzingScreen", "● analyzing screen…"), true);
      const res = await fetch("/see", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ image: jpegDataUrl, question: question || "What am I looking at?" }),
      });
      const data = await res.json();
      if (window.JarvisChat) {
        window.JarvisChat.setStatus("", false);
        window.JarvisChat.showAnswer(data.answer || data.error || "Unable to read screen.", []);
      }
      if (window.JarvisVoice && data.answer) {
        window.JarvisVoice.speak(data.answer);
      }
    } catch (err) {
      if (window.JarvisChat) {
        window.JarvisChat.setStatus("", false);
        window.JarvisChat.showAnswer(t("chat.screenCanceled", "Screen share was cancelled or ended, sir."), []);
      }
    }
  }

  if (sightBtn) {
    sightBtn.addEventListener("click", () => captureAndAsk("What am I looking at?"));
  }

  // Load initial model & filming state
  fetch("/model")
    .then((r) => r.json())
    .then(updateModelChip)
    .catch(() => {});
  fetch("/filming")
    .then((r) => r.json())
    .then(updateFilmingPill)
    .catch(() => {});

  window.JarvisStrip = {
    renderStrip,
    updateModelChip,
    updateFilmingPill,
    captureAndAsk,
  };
})();
