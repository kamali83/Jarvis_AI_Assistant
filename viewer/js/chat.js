/* Sleek bottom chat bar controller */
(function () {
  const form = document.getElementById("ask-form");
  const input = document.getElementById("ask-input");
  const answerCard = document.getElementById("answer-card");
  const answerText = document.getElementById("answer-text");
  const answerMeta = document.getElementById("answer-meta");
  const feedbackControls = document.getElementById("answer-feedback");
  const feedbackStatus = document.getElementById("feedback-status");
  const feedbackButtons = [
    document.getElementById("feedback-helpful"),
    document.getElementById("feedback-not-helpful"),
  ].filter(Boolean);
  const agentResponses = document.getElementById("agent-responses");
  const agentOptions = document.getElementById("agent-options");
  const synthesizeToggle = document.getElementById("synthesize-toggle");
  const statusLine = document.getElementById("status-line");

  const sessionId = "sess-" + Math.random().toString(36).slice(2, 10);
  let activeFeedbackId = null;

  function setStatus(text, active) {
    if (!statusLine) return;
    statusLine.textContent = text || "";
    statusLine.classList.toggle("active", Boolean(active));
  }

  function renderAgentResponses(responses, synthesis) {
    if (!agentResponses) return;
    agentResponses.textContent = "";
    const entries = Array.isArray(responses) ? responses.slice() : [];
    if (synthesis) {
      entries.push({
        id: `Synthesis · ${synthesis.agent_id || "agent"}`,
        status: synthesis.status,
        answer: synthesis.answer,
        error: synthesis.error,
      });
    }
    entries.forEach((entry) => {
      const card = document.createElement("section");
      card.className = "agent-response";
      const title = document.createElement("p");
      title.className = "agent-response-title";
      title.textContent = `${entry.id || "Agent"}${entry.model ? ` · ${entry.model}` : ""}`;
      const body = document.createElement("p");
      body.className = "agent-response-body";
      body.textContent = entry.status === "ok" ? entry.answer || "" : entry.error || "No response.";
      card.append(title, body);
      agentResponses.appendChild(card);
    });
    agentResponses.classList.toggle("visible", entries.length > 0);
  }

  function showAnswer(text, nodes, responses, synthesis, feedbackId, feedbackUnavailable) {
    answerText.textContent = text;
    activeFeedbackId = typeof feedbackId === "string" ? feedbackId : null;
    if (feedbackControls) feedbackControls.hidden = !activeFeedbackId && !feedbackUnavailable;
    if (feedbackStatus) feedbackStatus.textContent = feedbackUnavailable ? "Feedback is temporarily unavailable." : "";
    feedbackButtons.forEach((button) => { button.disabled = Boolean(feedbackUnavailable); });
    if (Array.isArray(nodes) && nodes.length > 0 && window.JarvisGalaxy) {
      const labels = nodes
        .map((id) => window.JarvisGalaxy.graphData.nodes[id])
        .filter(Boolean)
        .map((n) => n.label);
      answerMeta.textContent = labels.length ? "Sources: " + labels.join(" · ") : "";
    } else {
      answerMeta.textContent = "";
    }
    answerCard.classList.add("visible");
    renderAgentResponses(responses, synthesis);
  }

  const REMEMBER_RE = /^\s*(?:remember\s+that|note\s+to\s+self|don['’]?t\s+let\s+me\s+forget|log\s+this)\b/i;

  async function submitRemember(rawText) {
    setStatus("● recording note…", true);
    try {
      const res = await fetch("/remember", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ text: rawText }),
      });
      const data = await res.json();
      if (!res.ok || !data.ok) {
        showAnswer(data.error || "Unable to save note, sir.", []);
        setStatus("", false);
        return;
      }
      if (window.JarvisGalaxy && data.node) {
        const inserted = window.JarvisGalaxy.addNodeLive(data.node, data.anchor_id, data.links);
        if (!inserted) {
          const message = "The note was saved, but the galaxy could not synchronize. Reload the page to refresh it, sir.";
          showAnswer(message, []);
          setStatus("", false);
          return;
        }
      }
      const reply = data.reply || "Noted and indexed, sir.";
      showAnswer(reply, data.node ? [data.node.id] : []);
      setStatus("", false);
      if (window.JarvisVoice) {
        window.JarvisVoice.speak(reply);
      }
    } catch (err) {
      showAnswer("Failed to reach /remember endpoint.", []);
      setStatus("", false);
    }
  }

  async function submitQuestion(question) {
    const trimmed = (question || "").trim();
    if (!trimmed) return;

    if (REMEMBER_RE.test(trimmed)) {
      await submitRemember(trimmed);
      return;
    }

    setStatus("● thinking…", true);
    try {
      const res = await fetch("/chat", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          question: trimmed,
          session_id: sessionId,
          synthesize: Boolean(synthesizeToggle && synthesizeToggle.checked),
          language: window.JarvisVoice ? window.JarvisVoice.getSpeechLanguage() : "en-GB",
        }),
      });
      const data = await res.json();
      if (!res.ok) {
        if (data.focus && window.JarvisFocus) window.JarvisFocus.update(data.focus);
        showAnswer(data.error || "Request failed.", [], data.agent_responses || []);
        setStatus("", false);
        return;
      }
      showAnswer(
        data.answer || "",
        data.nodes || [],
        data.agent_responses || [],
        data.synthesis,
        data.feedback_id,
        data.feedback_unavailable
      );
      setStatus("", false);
      if (data.focus && window.JarvisFocus) window.JarvisFocus.update(data.focus);
      if (window.JarvisStrip) {
        window.JarvisStrip.renderStrip(data);
        if (data.model) window.JarvisStrip.updateModelChip(data.model);
        if (data.filming) window.JarvisStrip.updateFilmingPill(data.filming);
      }

      async function submitFeedback(rating) {
        if (!activeFeedbackId) return;
        const feedbackId = activeFeedbackId;
        feedbackButtons.forEach((button) => { button.disabled = true; });
        try {
          const response = await fetch("/feedback", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ feedback_id: feedbackId, rating }),
          });
          const data = await response.json();
          if (!response.ok || !data.ok) throw new Error("Feedback submission failed");
          activeFeedbackId = null;
          if (feedbackStatus) feedbackStatus.textContent = "Thank you for the feedback.";
        } catch (_error) {
          feedbackButtons.forEach((button) => { button.disabled = false; });
          if (feedbackStatus) feedbackStatus.textContent = "Feedback could not be saved locally. You can retry.";
        }
      }

      const helpfulButton = document.getElementById("feedback-helpful");
      const notHelpfulButton = document.getElementById("feedback-not-helpful");
      if (helpfulButton) helpfulButton.addEventListener("click", () => submitFeedback("helpful"));
      if (notHelpfulButton) notHelpfulButton.addEventListener("click", () => submitFeedback("not_helpful"));
      if (window.JarvisGalaxy && Array.isArray(data.nodes) && data.nodes.length > 0) {
        window.JarvisGalaxy.revealSources(data.nodes);
      }
      if (window.JarvisVoice && data.answer) {
        window.JarvisVoice.speak(data.answer);
      }
    } catch (err) {
      showAnswer("Unable to reach JARVIS server.", []);
      setStatus("", false);
    }
  }

  fetch("/agents")
    .then(async (res) => {
      const data = await res.json();
      if (!res.ok) {
        throw new Error([data.error, data.detail].filter(Boolean).join(": ") || "Agent configuration is unavailable.");
      }
      return data;
    })
    .then((data) => {
      if (agentOptions && data && data.synthesis_available) {
        agentOptions.classList.add("visible");
      }
    })
    .catch((err) => showAnswer(`Agent configuration: ${err.message}`, []));

  if (form) {
    form.addEventListener("submit", (e) => {
      e.preventDefault();
      const q = input.value;
      input.value = "";
      submitQuestion(q);
    });
  }

  // Boot greeting with real note count
  window.addEventListener("DOMContentLoaded", () => {
    const count =
      window.JarvisGalaxy && Array.isArray(window.JarvisGalaxy.graphData.nodes)
        ? window.JarvisGalaxy.graphData.nodes.length
        : 0;
    const greeting = `Good evening, sir. ${count} notes indexed, all present and accounted for.`;
    showAnswer(greeting, []);
    if (window.JarvisVoice) {
      window.JarvisVoice.speak(greeting);
    }
  });

  window.JarvisChat = {
    submitQuestion,
    showAnswer,
    setStatus,
  };
})();
