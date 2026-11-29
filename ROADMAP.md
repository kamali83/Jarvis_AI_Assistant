# JARVIS — Single Canonical Blueprint & Roadmap

> The one complete plan for building **JARVIS**, a voice-controlled AI second brain over a personal
> markdown vault, with phone, vision, reflex-speed decisions, and bare-hand gesture control.
> Self-contained: this file folds in every feature, option, named threshold, model id, voice route,
> security law and tool from a deep read of the 11 prompt-pack PDFs — no other file is needed. It is
> a plan, not code.

---

## Hosted source and CI status — 2026-11-29

- The repository is private. Source import [PR #1](https://github.com/kamali83/Jarvis_AI_Assistant/pull/1) and documentation/license inventory [PR #5](https://github.com/kamali83/Jarvis_AI_Assistant/pull/5) are merged. Licensing follow-up [PR #6](https://github.com/kamali83/Jarvis_AI_Assistant/pull/6) and opt-in UI localization [PR #7](https://github.com/kamali83/Jarvis_AI_Assistant/pull/7) remain open; their changes are not in `main` until reviewed and merged.
- The owner confirmed a single-user, loopback-only deployment and accepted the logged-in OS account as the trust boundary. Application authentication is therefore not part of this deployment; LAN/public exposure and multi-user use remain out of scope.
- Hosted [CI runs #72](https://github.com/kamali83/Jarvis_AI_Assistant/actions/runs/46286206277) and [#73](https://github.com/kamali83/Jarvis_AI_Assistant/actions/runs/46286212795) passed on PR #7 commit `f91db8c`; [run #76](https://github.com/kamali83/Jarvis_AI_Assistant/actions/runs/46293949056) passed on the local TTS feature commit `c4cea60`. The workflows cover Python 3.10, 3.12, 3.14 and Node.js 22, including the Semgrep job. The pinned Semgrep CE 1.187.0 container verifies positive/negative fixtures and scans 16 first-party browser modules for dynamic evaluation and HTML insertion sinks; this is targeted pattern analysis, not full framework/dataflow SAST. Bandit 1.9.4 gates high/high Python findings. Gitleaks scans full history; `.gitleaksignore` contains three exact, owner-approved synthetic-fixture fingerprints with an enforced expiry of 2027-05-28. The current fixture uses the low-entropy placeholder `test-key`; history remains intact and the full-history scan passes with those exact suppressions.
- Safe preflight now uses temporary synthetic graph and notes fixtures for HTTP readiness checks. When private notes are absent from a source-only checkout, graph freshness is explicitly skipped rather than reading ignored local graph data.
- The authorized [release-candidate run #1](https://github.com/kamali83/Jarvis_AI_Assistant/actions/runs/46187668793) built and uploaded a private source candidate from `main` commit `1ce0d15`; tests, SBOM, and the runtime license gate passed. The artifact expires 2026-12-12. Provenance attestation failed: GitHub reported that attestations are unavailable for user-owned private repositories, despite the confirmed Enterprise Cloud plan. No visibility change or public release occurred. The candidate is unsigned; the owner chose to defer signing and keep the repository private. Open PRs #6 and #7 are still not merged into `main` and are not included in that candidate.
- The owner selected to keep the optional voice stack out of releases until the PyAV/FFmpeg and MPL-2.0 licensing questions receive vendor/legal clarification. No permissive-only or redistribution clearance is implied; local development use remains separate from release approval.

### UI localization status

- The viewer now supports opt-in, model-assisted translation of its fixed catalogued interface strings across the 16 configured locale presets. The user selects the language and configured model, accepts a disclosure, and starts translation explicitly. Only allowlisted catalog text is sent; chat content, notes, answers, memories, and speech transcripts are excluded. Validated translations are cached in browser storage. This does not translate user content or guarantee translation quality, and it does not replace human review of critical wording.
- Speech-language selection remains separate from interface translation. The current integrated browser reports no Web Speech voices; an opt-in same-origin loopback fallback to Speech Dispatcher with the `espeak-ng` output module is implemented and a test phrase was heard on this machine. This fallback is not bundled and only works when both local packages are installed and available. Live integration actions, other-device validation, human translation review, release signing, and voice-stack licensing disposition remain outstanding. The selected local-only target intentionally has no application login; remote or multi-user access is out of scope.

### Physical-device validation — 2026-11-28 and 2026-11-29

- With user confirmation that the current devices are physical, the local camera test detected one hand. A five-second microphone capture produced a non-empty English transcript through the loopback Whisper worker; `/chat` was intercepted with a local test response, so no configured model/provider received it. Transcript content was not inspected, and the camera/worker/server were stopped after testing. On 2026-11-29, local `espeak-ng` output was verified directly and through the new opt-in browser-to-loopback fallback; the user confirmed hearing the browser-routed test phrase. The browser itself still reports no installed Web Speech voices; other browsers/devices remain unverified.
- The owner authorized Google read-only checks, one Gmail draft, one Telegram test message, and one billable Retell call, and confirmed the targets are authorized. On 2026-11-29, local status checks showed both Google OAuth connections disconnected while Telegram and Retell were configured; all five approved tool IDs remain enabled in the ignored, mode-0600 `config.json`. One Telegram test message was sent through JARVIS's approval API and returned a successful receipt. One approved Retell call attempt returned HTTP 502 without a call ID; the owner later confirmed a call record exists in Retell history. The call status remains unverified; do not retry, and use the Retell call-status panel with the history call ID if needed. No Google API access or Gmail draft was performed. The OpenAI direct endpoint rejected `max_tokens` for the configured model and requested `max_completion_tokens`; the adapter now selects that field for `api.openai.com` and retains `max_tokens` for other compatible endpoints. Targeted regression tests pass; end-to-end verification requires restarting the server with the updated code. Never paste credentials into chat.
- Local validation on 2026-11-29 passed 184 Python tests and 40 browser tests after the TTS fallback change. Earlier safe preflight produced 22 PASS, 0 FAIL, and 2 WARN; the warnings are intentional skips of Gmail-preview and planner probes because the selected tools are enabled. Bandit found zero high/high findings. Semgrep matched all six unsafe positive fixtures, ignored the safe fixture, and found zero targeted sinks in the 16 first-party browser modules. Full-history Gitleaks passed with three exact synthetic-fixture fingerprints suppressed until expiry on 2027-05-28.

## Implementation assessment snapshot — 2026-11-27

This dated snapshot is archival baseline only. Its counts, capability observations, and verification statements are as of 2026-11-27; use the current hosted status above and PR descriptions for present state.

This is a static inspection of the checked-out files, not a claim that live providers or hardware integrations were exercised.

The six foundational prompts in `JARVIS-Prompt-Pack.pdf` have been implemented and regression-tested: galaxy, grounded chat, browser voice, source reveal, butler persona, and live note capture. The broader optional integrations later in this roadmap remain separate work.

### Confirmed working surface

- The present application is a Python standard-library HTTP server, a static browser viewer, and a Markdown notes vault. `build.py` generates the graph data; `server.py` implements `/chat`, `/feedback`, `/hear`, `/voice/status`, `/remember`, `/see`, `/model`, `/filming`, `/focus`, `/memory/*`, `/workflows/*`, `/triage`, `/tools`, `/google/*`, `/telegram/status`, and `/phone/status`, plus reflex diagnostics.
- Implemented components include local BM25-style note retrieval with title weighting and parsed-note caching, a local focus timer, draft-only and read-only Google OAuth/PKCE connectors, an outbound-only fixed-destination Telegram sender, an optional Python 3.12 loopback Whisper worker, and a typed tool registry with explicit approval and argument-free audit events; Anthropic/OpenRouter/Ollama clients; runtime model switching; reflex/prepass/vault/judge/governor modules; browser speech with local-only TTS selection; graph navigation; and single-frame screen capture. Tool definitions are trusted in-process code, default disabled, and schema-validated; Gmail draft and Telegram writes are approval-gated, while read-only Gmail/Calendar tools run only from user-started workflows. Browser validation also fixed the graph-data binding mismatch that previously rendered an empty galaxy.
- Persistent memory now exists as an opt-in SQLite store with AES-GCM encrypted payloads, OS-keyring key management, project-scoped local ranking, retention, and user view/edit/delete controls. It does not retain raw chat automatically, does not retrain models, and only reaches cloud models after separate consent. The code-registered tool registry is allowlisted and disabled by default; its workflow planner produces validated sequential plans, with local read-only steps gated by user start and writes by per-step approval. There is no dynamic plugin/MCP loader.
- Completed answers now offer an explicit helpful/not-helpful control. The local feedback log records only bounded response metadata and ratings, never prompts, answers, notes, or model outputs; `core.evaluation` computes deterministic offline summaries by model and mode. This is a satisfaction signal, not an objective correctness benchmark.
- `core.retrieval_evaluation` runs a bounded synthetic benchmark against the actual lexical ranker and reports recall@k, mean reciprocal rank, and expected-abstention accuracy. Its fixture uses no private vault content and no model calls; objective answer correctness, provider quality, and performance on a curated private-note benchmark remain unmeasured.
- `requirements.txt`, `requirements-security.txt`, and `requirements-voice.txt` are hash-locked. `pip-audit` audits the runtime, CI security tools, and optional voice dependencies; CycloneDX SBOMs cover runtime and voice. The default runtime license gate is permissive-only. CI runs Bandit 1.9.4 (high/high Python), digest-pinned offline Semgrep CE with local JavaScript rules, and checksum-verified Gitleaks 8.30.1 across full Git history with redacted output. `.gitleaksignore` scopes exactly three fingerprints to the owner-confirmed synthetic Retell test fixture and has an enforced expiry of 2027-05-28; no history rewrite is used. The CI security-tool license inventory records its MPL-2.0 `certifi` dependency. The owner chose to keep voice out of releases pending `tqdm` MPL-2.0 and PyAV/FFmpeg notice review. A private candidate passed tests/SBOM/runtime licensing, but GitHub rejected attestation for this user-owned private repository; signing remains deferred and no public release exists. Semgrep scans source locally with repository rules and metrics disabled; Gitleaks does not upload source. Advisory metadata requests contain package names and versions.
- Optional Python 3.12 loopback Whisper supports user-provisioned SHA-256-verified models, bounded audio, temporary-file cleanup, and private worker authentication/state. A current, user-confirmed physical camera test detected one hand. A five-second physical-microphone capture produced a non-empty English transcript through the local worker; `/chat` was intercepted, so no provider received it. The browser exposed no installed local speech voices, so speaker playback was not attempted. Other hardware and browsers, and full offline chat, remain untested. Current provider readiness is blocked: the selected tool IDs are enabled locally, but both Google connections are disconnected, Telegram is unconfigured, and Retell credentials are unavailable; no live provider request was made. The `3d-force-graph@1.73.3` CDN SRI is pinned and its 33-package production license closure is inventoried. Focus remains a reversible local timer; OS locking/attention monitoring and broad desktop controls remain absent. HOLO gestures only control decorative orbit and camera reset. Desktop inspection remains metadata-only. The source has an MIT license, but no public release has been made.
- The server intentionally binds to loopback and has no user authentication or multi-user authorization. Keep it local-only; do not expose it on a LAN or public interface without an explicit security design.

### Current component and trust-boundary map

```mermaid
flowchart LR
    B[Browser UI<br/>galaxy · chat · voice · focus · Gmail preview]
    S[Loopback HTTP server<br/>Host/Origin checks · bounded workers]
    W[Workflow planner<br/>strict JSON · enabled tools only]
    R[Reflex and request router]
    N[Markdown vault<br/>parsed-note cache · BM25 ranking]
    M[Legacy model or parallel model agents]
    T[Typed tool registry<br/>disabled unless allowlisted]
    A[One-time approval gate<br/>schema validation · audit metadata]
    V[Local vault search tool<br/>read-only · schema-checked output]
    G[Gmail draft connector<br/>OAuth PKCE · compose-only scope]
    GR[Google read connector<br/>separate OAuth PKCE · Gmail/Calendar read-only]
    TG[Telegram sender<br/>environment credential · fixed target · approval]
    VW[Local Whisper worker<br/>Python 3.12 · CPU INT8 · local model]
    MM[Opt-in memory service<br/>AES-GCM · OS keyring · local ranking]
    DB[(SQLite<br/>encrypted payloads · project tags)]
    H[In-memory session history]
    L[Local JSONL diagnostics]
    E[External providers<br/>configured LLM · optional Jev · Google]

    B -->|same-origin requests| S
    B -->|user task + explicit plan request| S --> W
    W -->|validated plan; no execution| B
    S --> R
    R --> N
    N -->|matched note text| M
    R --> H
    R -->|consented retrieval| MM --> DB
    B -->|explicit save/manage| S
    S --> MM
    R --> L
    M -->|answer| S
    S --> B
    S --> T --> A --> G
    S --> T --> V --> N
    S --> T --> GR --> E
    S --> T --> TG --> E
    B -->|explicit push-to-talk audio| S -->|verified loopback worker instance| VW
    VW -->|temporary transcript| S
    M -. no direct tool execution .-> T
    M -->|configured question/context| E
    G -->|confirmed draft fields only| E
```

### Review findings and evidence

| Area | Finding | Current impact / control |
|---|---|---|
| Trust boundary | HTTP is loopback-only and has no user authentication. | The owner selected a single-user local deployment and accepted the OS account as the boundary. Host/Origin checks do not authenticate other local processes; never expose the listener to a LAN/public network or use it for multiple OS users. |
| Conversation memory | Short-term chat history is RAM-only; durable memory is explicit, opt-in, encrypted, and project-scoped. | User can inspect, edit, delete, set retention, and separately consent to cloud retrieval. Raw conversations are not automatically retained; memory payloads are AES-GCM encrypted with a key held in the OS keyring. |
| Retrieval and prompts | Markdown notes and saved memories are serialized as structured JSON context. | System instructions mark them untrusted, and memory reaches cloud agents only with separate consent. Prompt-injection defenses remain probabilistic; continue adversarial tests before expanding agent capabilities. |
| Tool execution | Registry includes code-registered Gmail draft, Gmail metadata search, Calendar event listing, outbound Telegram text, and local vault search; tools default off and external writes require one-time approval. | Read-only Google access requires both tool IDs enabled and explicit user-started workflow execution; Telegram sends only to the fixed configured destination and require approval after the full message is shown. Audit logs record lifecycle metadata, not arguments. No arbitrary shell, dynamic plugin import, or MCP execution exists. |
| External data | Legacy LLM calls, optional Jev reflex requests, vision, Google OAuth/API calls, Telegram messages, explicit Gmail draft creation, and optionally approved Retell calls can cross the machine boundary. | No live Google, Telegram, or Retell call was made. Retell receives the headline and notes only after the user starts a workflow and approves the external write; destination and caller numbers come from environment configuration. Whisper audio is sent only over loopback to the optional local worker, while recognized text then follows the configured chat model path. Gmail scope can read full messages at Google, but Jarvis requests only metadata and a short snippet; Calendar is primary-calendar-only and read-only. Telegram message text is sent only after write approval. Search/task input goes to the selected planner provider at planning time; fetched Google account results are not sent to models during execution. |
| Credentials | Legacy provider key is in root `config.json` (0600, ignored); Google credentials are environment-configured; refresh tokens and ephemeral worker state are stored under ignored `tokens/` with 0600 permissions. | Values are not served or logged. Root config and refresh token storage remain plaintext at rest protected by filesystem permissions, not encryption; worker state is removed on normal shutdown. |
| Supply chain / operations | CI actions are SHA-pinned; Dependabot proposes weekly updates; runtime, scanner, and optional voice dependencies are hash-locked and audited; SBOMs/license reports are retained as CI artifacts. Bandit, targeted Semgrep JavaScript patterns, and redacted full-history Gitleaks scans run in CI. The default runtime is permissive-gated; optional voice remains excluded from releases pending license review. | Private candidate build passed, but GitHub attestation is unavailable for this user-owned private repository; signing is deferred. No public release exists. PyAV's bundled FFmpeg notices remain unresolved. Current dependency audits found no known vulnerabilities, but advisory data changes. CI gates do not prove security; three reviewed synthetic fixture fingerprints remain allowlisted until 2027-05-28. |
| Optional CLI backend | Direct chat calls now run `claude -p` with tools/MCP disabled, safe/restricted mode, user/project customizations and slash commands disabled, and session persistence off. | Requires Claude Code v2.1.248+. Machine-managed hooks may still apply; the installed CLI was not invoked. Workflow planning and UI translation remain disabled until backend-specific output budgets are enforced. API-based adapters remain preferred. |

### Prioritized implementation plan

| Priority | Work | Evidence / exit criteria |
|---|---|---|
| P0 | Define and enforce the local trust boundary; review historical utterance logs and external reflex data flow; verify configured provider/model availability. | New reflex entries no longer store utterance text, the log API and watcher withhold legacy text, and provider failures are sanitized. Older local JSONL files are not rewritten. The server remains unauthenticated and local-only; configured Jev sends the utterance externally. The local legacy model setting now matches the registry; actual remote model availability is unverified because no live request was made. |
| P1 | Bound server memory and make state behavior testable. | Per-session history and HTTP workers are capped; session IDs and client socket durations are bounded. The typed tool registry now validates schemas, loads an explicit `enabled_tools` allowlist, requires one-use approvals, redacts credential-shaped result fields, and audits lifecycle metadata without logging arguments. Tools remain loopback-only; no arbitrary code or dynamic plugins are loaded. |
| P1 | Keep vault retrieval responsive as notes grow. | Parsed Markdown records are cached by relative path, modification time, size, and inode; the cache refreshes when notes are added, edited, or deleted. Add scale benchmarks with larger synthetic vaults before selecting a vector index. |
| P1 | Add controlled cross-conversation memory. | Implemented with opt-in project-scoped memory, encrypted text, explicit capture/consent, cloud-sharing consent, retention, and view/edit/delete. Current retrieval is local BM25-style ranking; build an evaluation set before considering embeddings or automatic memory extraction. |
| P1 | Establish reproducible engineering checks. | Offline tests, `pip check`, hash-locked installs, `pip-audit`, permissive runtime license gate, Bandit high/high, offline Semgrep CE JavaScript rules, full-history Gitleaks scan with three exact expiring synthetic-fixture fingerprints, and safe preflight run in CI on Python 3.10/3.12/3.14 and Node.js 22. Actions are SHA-pinned; Dependabot proposes weekly updates; SBOM/license evidence is retained for 30 days. A private source candidate built successfully, but user-owned private GitHub attestations failed and signing is deferred. Optional voice license inventory remains a release blocker. Keep live preflight opt-in. |
| P2 | Improve grounded-answer quality and provider reliability. | BM25-style ranking, title weighting, note caching, and deterministic abstention when retrieval is empty are implemented and tested. Explicit local feedback and a synthetic offline retrieval benchmark now provide initial signals; build a curated correctness/grounding benchmark before tuning, then measure hybrid semantic retrieval, carry source provenance into per-answer claims, and test judge false positives/negatives. |
| P3 | Complete authorized live integration checks and incrementally extend integrations. | Gmail/Google/Telegram/Retell connectors have mocked tests, approval gates, and bounded outputs. The owner authorized live checks, and local `enabled_tools` now includes the five selected IDs; execution is blocked until a configured JARVIS process is reachable with Google OAuth connected and Telegram/Retell credentials available. No provider request has been made. Agent creation, inbound calls, webhook handling, and other channels remain absent. |

Model IDs, provider capabilities, API availability, and all live integrations remain unverified until tested against their current official interfaces. No cloud request or live integration test was run during this review.

---

## 1. Vision & problem statement

**One line:** build a personal, multimodal knowledge assistant that *answers only from your own notes*,
*proves* where each answer came from on a 3D graph, and *never claims an action it did not perform*.

**Users:** a single power user ("sir") — single-tenant, local-first.

**Success criteria:**
1. Grounded answers — no hallucinated sources.
2. Honest receipts — an action is claimed only when a tool receipt confirms it.
3. Provable reliability — every live chain checkable end-to-end (`preflight`).
4. Conversational latency — reflex decisions ~200 ms, judge budget 0.8 s.

---

## 2. High-level architecture

```
┌─────────────── Inputs ───────────────┐
│ mic · screen · webcam · phone ·      │
│ Telegram · Gmail/Calendar · web      │
└───────────────┬──────────────────────┘
                ▼
        ┌───────────────┐     ┌─────────────────┐
        │  Reflex layer │────▶│  Brain (RAG LLM) │
        │  (fast gates) │     │  Opus5.5/Astra/  │
        └───────────────┘     │  local Ollama    │
                │             └────────┬────────┘
                ▼                      ▼
        ┌───────────────┐     ┌─────────────────┐
        │  Knowledge    │◀────│  Actions/tools   │
        │  galaxy (3D)  │     │  (gcal/gmail/call)│
        └───────────────┘     └─────────────────┘
```

Two brains, one system: the **big brain** writes prose; the **small reflex brain** (a probability model)
answers typed yes/no/choice/score questions in ~200 ms so the code can gate, route, and verify before the
big brain ever speaks.

---

## 3. Project structure

```
JARVIS/
├── config.json                      # ALL secrets/keys; project root only; chmod 600; never served
├── .gitignore                       # covers config.json*  +  tokens/ledgers/call-logs
├── build.py                         # note indexer → viewer/graph-data.js
├── server.py                        # stdlib HTTP server (127.0.0.1:4700); persona block at top
├── preflight.py                     # LIVE end-to-end harness; "done" == preflight passed
├── persona.py                       # ONE butler block (single source of character)
│
├── viewer/                          # single-page frontend, no npm/build step
│   ├── index.html                   # 3D galaxy + ask bar + panels
│   ├── graph-data.js                # generated: const GRAPH = {nodes, links}
│   ├── vendor/                      # local CDN copies (local pack) + VERSIONS.txt
│   └── js/
│       ├── galaxy.js                # camera dive, cluster light, node swell (vault heat)
│       ├── voice.js                 # speak() — the ONLY speak function (?mute=1 gate)
│       ├── ears.js                  # getUserMedia 16k mono WAV, loudness, SILENCE_MS/FINISH_MS
│       ├── strip.js                 # reflex strip + verdict chips + amber flash receipts
│       ├── panel.js                 # teardown panel, desk cards, focus card, captions
│       └── focus.js                 # focus overlay ?focusdebug=1, ?focusprobe=1, drift card
│
├── core/                            # FOUNDATION (Prompt 01)
│   ├── indexer.py                   # scan .md → nodes (id=index, label, group, ~700-char excerpt)
│   ├── linker.py                    # links: title mention OR shared [[wikilinks]]
│   ├── router.py                    # voice routes (checked BEFORE the brain) — master table §7
│   ├── state.py                     # conversation history, desk cards, schedules, lang.json
│   └── speakable.py                 # "$1,500"→"1,500 dollars", phone numbers in groups
│
├── brain/                           # MODELING (Prompts 01, 08)
│   ├── retrieval.py                 # keyword score (title weight higher) → top 6 / top 40
│   ├── providers/anthropic.py       # Opus 5.5 / Fable 5.1 / Haiku 4.5 (effort per route)
│   ├── providers/openai.py          # gpt-6-astra
│   ├── providers/openrouter.py      # one key → any model (astra/fable/…)
│   ├── providers/ollama.py          # OpenAI-style endpoint, reasoning_effort:none
│   ├── providers/voice_studio.py    # TTS via local engine (port 3900)
│   ├── models.py                    # MODEL_IDS exact set + spoken-name map + aliases (§6)
│   ├── swap.py                      # POST /model, runtime-only, restart→config model
│   └── judge.py                     # honesty gate: claims vs backed (feature #34)
│
├── reflex/                          # FAST DECISION LAYER — Jev (Reflexes pack)
│   ├── reflex.py                    # ask(state, questions, purpose, deadline) + ALL named gates
│   ├── builders.py                  # noul() / choice() / score()
│   ├── prepass.py                   # 5 questions on every utterance: lane/complete/addressed/stakes/vault
│   ├── vault.py                     # recall 40 + has/names/ext/per-note + phonetic matching
│   ├── filming.py                   # recording_mode + narrating gate
│   ├── governor.py                  # desk triage (≤12/batch) + shadow governor
│   ├── gates.py                     # the named-constant table (§5) — code owns permission
│   └── watcher.py                   # reflex_watch.py tails jarvis-reflex.jsonl in English
│
├── senses/                          # PERCEPTION
│   ├── sight.py                     # POST /see — screen share, one frame at ask, JPEG
│   ├── eyes.py                      # webcam face/pose landmarks → booleans (present/head down/slouch)
│   ├── screen_watch.py              # entire-screen share, 5s thumbnail diff, stillness clock
│   ├── screen_guide.py              # shot / point / drive (screen pack, macOS helpers)
│   ├── speech/whisper.py            # /hear WAV→text (mlx-whisper / faster-whisper)
│   └── speech/tts.py                # cloned voice / browser voice / ElevenLabs / macOS say
│
├── channels/                        # INTEGRATIONS
│   ├── telephony/setup_phone.py     # Retell agent creation (idempotent, --dry)
│   ├── telephony/call_me.py         # call_me(headline, notes) + poll-until-end
│   ├── telephony/hotline.py         # inbound code gate (server-side, constant-time)
│   ├── telephony/scripts.py         # booking / inquiry / receptionist call-agent scripts
│   ├── telegram/bot.py              # long-poll, pairing, voice-note receipts
│   ├── google/oauth.py              # OAuth2 + PKCE, /oauth/callback
│   ├── google/tools.py              # gmail_unread/search/read/draft, gcal_events/add/move
│   ├── google/inbox.py              # "what needs me?" agent inbox, morning briefing sources
│   └── desktop/driver.py            # mouse/keyboard takeover + narrator
│
├── xray/                            # REA TEARDOWNS (X-ray pack)
│   ├── teardown.py                  # soft-imported; GET /teardown/diag
│   ├── browser.py                   # clean profile per job, remote-debugging-port 9333, WS client
│   ├── capture.py                   # inspect-web-page / analyze-bundle / screenshot / asset log
│   ├── fingerprints.py              # license-banner table (Three.js/GSAP/postprocessing/…)
│   └── digest.py                    # evidence → digest → brain → teardown note
│
├── i18n/                            # 16 LANGUAGES (Languages pack)
│   ├── languages.py                 # LANGS table + alias map
│   ├── xlate.py                     # POST /xlate → claude-haiku-4-5, 3000-entry cache
│   └── phrases.py                   # fixed-lines table (pre-translated on switch)
│
├── JARVIS_(H.O.L.O)_Interface/      # BARE-HANDS (HOLO pack, port 4890)
│   ├── holo.html                    # one readable HTML file, named gesture constants
│   ├── holo.json                    # {"folder": "/path/to/notes"}
│   ├── server.py                    # serves holo + /api/props
│   └── props/                       # apollo-11-module.glb · triceratops.glb · your-model.glb
│
├── debate/                          # DEBATE NIGHT (Debate pack)
│   ├── mega_prompt.md               # JARVIS vs TARS vs CASE, rules of engagement
│   ├── topics.py                    # 24-topic bank
│   ├── dials.py                     # humor 100 / lightning / stress test / sudden death / grudge
│   └── app/                         # finished: 2 voices, interrupt, score, notebook, 9:16 studio
│
├── notes/                           # the vault
│   └── captures/teardowns/          # Total Recall + teardown notes (HOST-DATE.md)
├── tests/                           # drills + routing tables + probes
├── scripts/                         # seed_notes.py, test_reflex_drill.py, test_lang_drill.py
├── logs/                            # jarvis-reflex.jsonl · call transcripts · episode log
└── docs/                            # EVALUATION.md · PROMPT_PACKS_INDEX.md · SECURITY.md
```

---

## 4. Feature inventory (every module)

### Foundation — 12 features (all packs)
| # | Feature | Endpoint / file | Options & laws |
|---|---|---|---|
| 1 | Galaxy indexer | `build.py` → `graph-data.js` | id = array index; label; group; ~700-char excerpt; link = title mention OR [[wikilinks]] |
| 2 | 3D viewer | `viewer/index.html` | 3d-force-graph pinned CDN; black space; starfield; glow by group; idle drift; click→fly+neighbors+panel |
| 3 | Server | `server.py` | 127.0.0.1:4700; serves ONLY viewer/; config.json never in viewer/ |
| 4 | Brain RAG | `POST /chat` | keyword overlap (title weighted); top 6; 2–3 sentences; admit when uncovered; `{answer, nodes}`; server-side history |
| 5 | Voice out | Web Speech API | British voice preferred; first line after first click |
| 6 | Voice in | `webkitSpeechRecognition` | `FINISH_MS`=900 buffer; "stop"/"wait" bypass instantly; status line |
| 7 | Fly-to-source | `galaxy.js` | top node + neighbors; 4+ notes → light whole cluster; never read note aloud; small talk never moves camera |
| 8 | Personality | `persona.py` | "sir" occasionally; ONE witty sentence + facts; admit uncovered with dignity; boot greeting (note count + time of day) |
| 9 | Total Recall | `POST /remember` | captures/; title from first words; date inside; live node birth + glow pulse + fly; searchable next question; never silently fail; triggers: "note to self"/"don't let me forget"/"log this" |
| 10 | Sight | `POST /see` | getDisplayMedia; ONE frame at ask (never cached); JPEG `image/jpeg`; indicator; headline first; admit blurry; refuse if share ended |
| 11 | Preflight | `preflight.py` | every live chain; `N pass, N fail, N warn`; exit non-zero on fail; grows one check per incident |
| 12 | Brain swap | `POST /model` | runtime-only; restart→config model; spoken-name map; exact-id refusal (never nearest match); chip on screen |

### Mobile — 10 features (Opus 5.5 pack)
| # | Feature | Options & laws |
|---|---|---|
| 13 | Phone line | Retell; `setup_phone.py` idempotent + `--dry`; `call_me(headline, notes)`; poll-until-end; speakable formatting |
| 14 | Google line | OAuth+PKCE; scopes calendar/gmail read/gmail compose; chmod 600 refresh token; tools gmail_unread/search/read/draft, gcal_events/add/move; **drafts only, no send**; `/tool_chat` 6-step loop; outside content is data; receipts only |
| 15 | Telegram | long-poll; pairing code minted at desk (10-min TTL, whole message, once, 5 wrong guesses die); voice-note transcription; report = text + voice note; one message not three |
| 16 | Standing orders | "call me" vs "call me IF"; URGENT LINE; ack one line; dial route refuses conditional/don't call/noun; brain taught; urgent once (10-min cooldown); routing table ≥12 sentences |
| 17 | Busy opener | listen first; busy → apology one breath; "hello" → full news; never ask "is now a good time"; repeat instruction once; voicemail one-line headline; silence after two "Sir?"; headline first |
| 18 | Do it from phone | transcript → strict JSON instructions; check+action = ONE instruction; resolve refs; one confirmation; deliver once (desk card + Telegram text/voice note) |
| 19 | Reminders + briefing | reminder calls; "text me instead"; "call me when it's done"; morning briefing 3–5 sentences (calendar + unread + tasks); "briefing now"; "stop morning calls"; schedules survive restart, fire once |
| 20 | Hotline | inbound second agent; cloudflared tunnel; caller ID hint never proof; code checked server-side constant-time; 3 misses → 15-min lockout; strangers = receptionist (inert message card) |
| 21 | Stage the call | "stage an urgent call in X"; scenarios (signed proposal, double-booking, payment landed, caller message); default 90s; no clock times; call only; "Georgia State" mishearing accepted; "I staged this one" honesty; `--dry`; in preflight |
| 22 | Security armor | bind 127.0.0.1; refuse foreign Host; verify Origin; nosniff/same-origin/no-referrer; refuse framing; cap bodies; socket timeouts; known file types only; chmod 600; `.gitignore config.json*`; text-only render; http/https links only; pin CDN; narrow confirmation |

### Organs — 8 features (GPT-6 Astra pack)
| # | Feature | Options & laws |
|---|---|---|
| 23 | Focus sessions | "X minutes on this" + FOCUS button; server 1s tick; lock app by bundle id + tab by host hash; fresh query per tick; booleans only (privacy); grace 800ms; 3-tier callouts; nag cadence; snooze; excuse; pause/resume/extend/abort; home base = Jarvis tab; report card; streak 85% clean; aggregates-only ledger; desktop countdown card |
| 24 | Deferred lock | settle on first non-Jarvis surface 2 ticks; never guess background/second monitor; app-only fallback 45s; "Locked on, sir."; announce deferral; answer window (one no-wake-word answer) → intent |
| 25 | Lock this tab | voice "lock on this tab" / "this is the tab"; silent forgive; LOCK THIS TAB pill; card trap (read background window); ahead of "lock my screen"; teach chat brain recovery |
| 26 | Name the distraction | host map (Instagram/YouTube/X/Reddit/TikTok/Netflix/Gmail) + bare domain; app display name; 4 lines/tier; nameless fallback; first callout names work + distraction; drill-sergeant pool; label lives one tick, stored nowhere; off switch |
| 27 | The eyes | face/pose landmarks local; booleans present/head-down/slouched; 700ms nudge + 30s cooldown; absence 12s grace; feeds focus; "look at me" → one frame; relief valve 3 min; **ear law: never turn mic on** |
| 28 | Screen watch | entire-screen share; 5s thumbnail diff (local, zero cost); 60s stillness → one nudge + 3min cooldown; answer from same share; screen-only; tab-share trap; face card top-right across Spaces |
| 29 | Swap gets lines | curated (pattern, lines) pairs, rotate per swap; one voice function; pretty-name fallback; pinned aliases |
| 30 | Field proof | `GET /focus/diag` (booleans only); `?focusdebug=1`; whitelist ledger; `?focusprobe=1` @1440×900; read diag before touching code |

### Reflex layer — 7 features (Jev pack)
| # | Feature | Options & laws |
|---|---|---|
| 31 | Reflex bay | `ask()` → typesafe.ai; measure ms + tokens; $0.042/M; noul/choice/score; never raises (fallback old rule); named constants; `jarvis-reflex.jsonl`; `/reflex/diag`; `/reflex/log?n=5`; rebuild tally at boot |
| 32 | Prepass + strip | 5 questions before brain; streaming debounced; early dispatch gate (complete+lane clear+stakes low+`EARLY_STABLE_MS`=600 unchanged); re-ask if 1.5× words; strip bars + chips + cost pill; amber flash with receipt; `?reflexprobe=1` |
| 33 | Vault check | recall 40; has/names/ext/per-note; phonetic gram matching (fold c/d/t, v/f); rewrite misheard words; sixth strip row "Vault has it"; nodes swell by probability; found/absent/unsure/named |
| 34 | Judge | claims vs backed + receipts; block fabricated claim → honest correction; on-screen struck-through card; "show me the judge" voice route (demo); never touch receipt-carrying answers; timeout → unchanged; 0.8s budget |
| 35 | Filming mode | "we're filming"/off; wake word off; persist server-side; header + pulsing dot; narrating gate; banner says why quiet; 12-sentence drill |
| 36 | Triage + governor | ≤12 cards/batch parallel; kind/reply/urgent; attention score; 7 atomic nouls (money/waiting/time/broken/lead/routine/noise); GOVERNOR_MODE shadow/live/off; shadow logs AGREE/DIFF for a week |
| 37 | Field drill | `test_reflex_drill.py`; prefixes 3 words at a time; name every misfire; `reflex_watch.py`; tuning law — gate moves only from logged distribution |

### X-ray — 6 features (REA pack)
| # | Feature | Options & laws |
|---|---|---|
| 38 | Kit | REA outside project `~/.jarvis-tools/rea`; `npm rea-agents@VER --save-exact --ignore-scripts`; verify repository.url; Node 22.19+; `/teardown/diag`; observes never drives; websites only |
| 39 | Clean browser | new profile per JOB_ID; `--remote-debugging-port=9333` loopback; `--disable-extensions`; 1280×820; poll `/json/version` 25s; readyState + 2.5s; WS client (evaluate + mouseWheel); wheel not scrollTo; finally close+delete |
| 40 | Capture | inspect-web-page `--observation-ms 7000 --include-script-sources`; scroll 16 wheel steps; analyze-web-bundle; screenshot decode PNG; asset log `performance.getEntriesByType` grouped, 12 largest; fingerprint licenses |
| 41 | Teardown | digest <15000 chars; brain → LABEL/SPOKEN/SUMMARY/NOTE; markdown (verdict/answer/stack/effect/loads/rebuild/can't show); `captures/teardowns/HOST-DATE.md`; `[[REA]]` concept; one at a time |
| 42 | Voice + panel | site-name routes ("dot"→"." "slash"→"/" "colon"→":"); "this site" = front tab (osascript); traps; `[TEARDOWN:SITE|QUESTION]` tag; 8-step live panel; fold "Taken apart in 45s"; no file paths |
| 43 | Drill | 5 offline address parses; synthetic fingerprints; live drill snapshot→restore (no trace); path traversal refusal; no Chrome left; preflight grows 3 checks |

### Phone pack — 4 features
| # | Feature | Options & laws |
|---|---|---|
| 44 | Booking agent | Retell script; `begin_message` empty string; every variable defaulted; <2 sentences; one question; never accept changed terms; no payment; honest AI disclosure |
| 45 | Inquiry agent | 90-second question call; confirm back; never invent; quote sweep (parallel) |
| 46 | Receptionist | inbound code gate; neutral greeting; 4-digit code = boss; guest = receptionist; never reveal code exists; briefing pack curated; sensitive data structurally unreachable |
| 47 | Invoice engine | `create(kind, brief)`; strict JSON; recompute total in Python (override model); coerce "$1,500"; headless-Chrome PDF; INV/QUO/PRO- ledger sequences; Telegram sendDocument; fail = say failed |

### Screen pack — 3 features
| # | Feature | Options & laws |
|---|---|---|
| 48 | Pointer | `shot`/`point` (Pillow); arrow tip lands exactly; label pill; CLAUDE.md rule; correction loop |
| 49 | Careful driver | only "take over and…"; plan 3–6 steps → wait "go"; one step; "stop" instant; hard refusals (payments/cards/passwords/delete/send) |
| 50 | Narrator | macOS `say`; audition butler voice; one-sentence lines; quiet/narrate modes |

### Fully-local pack — 6 features
| # | Feature | Options & laws |
|---|---|---|
| 51 | Ollama brain | port 11434; `reasoning_effort:none`; memory table (gemma2:2b / qwen3.5:9b / gemma4:12b / 30B MoE / 70B); stable prefix <400 words; cache-friendly; max_tokens ≥600 |
| 52 | VoiceStudio voice | CSM 1B MLX (Apache-2.0); profile "Jarvis"; `/engines/select` pin; `/tts` 600-char cap; WAV cache by hash; warm every 10 min; 170-char sentence chunks prefetch; browser fallback |
| 53 | Whisper ears | large-turbo + small wake; load once + warm; `/hear` WAV→text; loudness `SILENCE_MS`=700; `FINISH_MS`=900; wake word; push-to-talk bypass; interrupt stop/wait; raise threshold while speaking |
| 54 | Local brain swap | brains shelf (local/claude); boot_brain; badge BRAIN/VOICE; "go local"/"go cloud"; preload "one moment, sir" |
| 55 | Latency budget | hear/think/speak seconds; Ollama `/v1/models`; `/tts` WAV; loop `/tts`→`/hear` same words; no cloud key under viewer/; voice/ears missing = WARN |
| 56 | Wi-Fi-off drill | `viewer/vendor/` local CDN + VERSIONS.txt; outbound-connection watcher; `/drill/connections`; pass only when non-localhost list empty; honest internet list |

### Languages pack — 6 features
| # | Feature | Options & laws |
|---|---|---|
| 57 | Switch | 16 languages LANGS table + alias map; `lang.json`; unknown → 404 refusal (never nearest); tongue system-prompt line; `[LANG:name]` tag; fast routes; re-read every 20s |
| 58 | Voice + chip | locale→language→default voice; Google/Premium/Enhanced preference; ElevenLabs multilingual same voice; chip native name, own slot, no overlap; localStorage boot cache |
| 59 | Every line | `/xlate` → claude-haiku-4-5; keep names/prices/dates/URLs/quotes in English; 3000-entry cache; native mark; pre-translate fixed lines on switch; never translate brain twice |
| 60 | Ear split | ear ≠ tongue; English default; reply-only / ear-on / ear-off routes; not-a-switch (client email question) |
| 61 | Screen read demo | "what does this say?" / "read the headline in the original" (voice by lang) / "one thing I can't miss"; `/see` returns `{answer, lang}`; lock holds; captions on/off |
| 62 | Language drill | `test_lang_drill.py`; traps; switch live ×16; translator live ×3; tongue live ×3; restore; `?langprobe=1` |

### Debate pack — 1 feature
| # | Feature | Options & laws |
|---|---|---|
| 63 | Debate night | JARVIS vs TARS vs CASE mega prompt; 35-word lines with one concrete example/number; VERDICTS; winner/loser lines; 24-topic bank; 5 dials (humor 100 / lightning round / stress test / sudden death / grudge); finished app = 2 voices + interrupt + score + brain swap + notebook mode + 9:16 studio |

### HOLO pack — 4 features
| # | Feature | Options & laws |
|---|---|---|
| 64 | Gestures | pinch grab/throw; quick pinch tap (orb fan / open); flick off-screen; two-pinch zoom/rotate; two-hand stretch/crush; peace sign reset; drag-right dock; EFFECTS (F): palm repulsor, open-palm→fist force-pull, point ink, clap reset, palms-down grid |
| 65 | 3D props | Apollo 11 + Triceratops (Smithsonian public domain); twist-wrist inertia; stretch → shards; shrink → fuse; auto-slice single mesh; props/*.glb; Draco decompress |
| 66 | Notes + Jarvis mode | `holo.json` folder; J = gold deck + voice narration; local speech engine; MIT; hand tracking on-page, frames never leave |
| 67 | Extend | POSE map (rx/ry/scale); PINCH_IN/PINCH_OUT/PINCH_EARN/AMP constants; invent gesture (THUMBS UP held pose + legend + probe); rebrand (accent = one constant); `?probe=1` 26/26 |

### "Finished JARVIS" extras (from the "Where this stops" sections)
| # | Feature |
|---|---|
| 68 | Iron-Man reactor HUD pulsing with voice |
| 69 | ElevenLabs cloned voice + wake word + true barge-in (interrupt mid-sentence) |
| 70 | "Good morning" briefings (Gmail + Calendar), inbox triage, "what needs me?" agent inbox |
| 71 | Live web research by voice → searched, summarized, sources on a card |
| 72 | Agent hands (draft emails, research, repurpose content) with "do it" confirmation gate |
| 73 | Mac control by voice + Time Machine ("what was I doing last Tuesday?") |
| 74 | TARS-style personality dials |
| 75 | 5-minute installer (Mac + Windows) + click-by-click guide |

---

## 5. Named constants & thresholds (master table)

**Speech timing:** `FINISH_MS`=900 · `SILENCE_MS`=700 · `EARLY_STABLE_MS`=600

**Reflex gates (Jev):** `LANE_ACT`=0.70 · `LANE_CLARIFY`=0.50 · `COMPLETE_FIRE`=0.85 · `ADDRESSED_ROOM`=0.80 · `STAKES_CONFIRM`=0.50

**Vault:** `FOUND`=0.70 · `ABSENT`=0.35 · `NOTE_KEEP`=0.40 · `NAMED_OPEN`=0.70

**Judge:** `CLAIM`=0.70 · `BACKED`=0.40

**Filming:** `ADDRESSED_FILMING`=0.70 · `NARRATING_QUIET`=0.60

**Governor:** `GOV_SPEAK`=0.55 · `GOV_URGENT`=0.75 · `GOV_MONEY`=0.70 · weights money .30 / waiting .25 / time .25 / broken .20 / lead .30 / routine −.35 / noise −.40

**Attention score:** reply×0.6 + urgent×0.4, ×1.25 leads/complaints, ×0.15 spam

**Focus:** grace=800ms · settle=2 ticks · app-only fallback=45s · phone/slouch=700ms · nudge cooldown=30s · absence grace=12s · relief valve=3min · screen stillness=60s · screen cooldown=3min · streak clean=85%

**Hotline:** lockout=15min · misses=3

**Telegram pairing:** TTL=10min · wrong guesses=5

**Urgent line:** cooldown=10min

**TTS:** request cap=600 chars · chunk=170 chars · warm-up=10min idle

**Judge latency budget:** 0.8s

---

## 6. Model IDs (exact set, refusal rule)

| Family | Exact id |
|---|---|
| Opus 5.5 | `claude-opus-5-5` |
| Opus 5 | `claude-opus-5` |
| Fable 5.1 | `claude-fable-5-1` |
| Sonnet 5 | `claude-sonnet-5` |
| Haiku 4.5 | `claude-haiku-4-5` |
| GPT-6 Astra | `openai/gpt-6-astra` (OpenRouter) |
| Jev | `jev-latest` (pin `jev-1.13.0` when tuning) |
| Local | `qwen3.5:9b`, `gemma2:2b`, `gemma4:12b`, 30B MoE, 70B |

Spoken-name map is ONE dictionary; version read right after family word (incl. glued "opus5"); unknown → refuse, never nearest match.

---

## 7. Voice routes (checked before the brain)

| Category | Routes |
|---|---|
| Recall | "remember that…", "note to self", "don't let me forget", "log this" |
| Brain swap | "try on X", "switch to X", "go back to your normal brain", "which brain are you on" |
| Language | "speak X", "respond in X", "back to English", "what languages do you speak", "listen in X", "I'll speak English, you respond in X" |
| Focus | "X minutes on this", "lock on this tab", "this is the tab", "stay on this tab", "give me X seconds", "call me out every X", "give me fifteen seconds", "it's okay I'm doing research", pause/resume/extend/abort |
| Eyes | "look at me", "what do you think of my shirt", "no Jarvis I need to do something important", "give me a minute" |
| Screen watch | "watch my screen" |
| Teardown | "reverse engineer X", "tear down X", "how does X do that", "what is X built with", "this site", "this page", "show me the last teardown" |
| Phone | "call me", "call me if", "call me when", "text me instead", "stage an urgent call in X", "call me with the briefing now/at 8" |
| Desk | "triage the desk" |
| Judge demo | "show me the judge" |
| Filming | "we're filming", "filming mode off" |
| Voice (local) | "use your local voice", "use the browser voice", "go local", "go cloud" |
| Screen drive | "take over and…", "where do I click to…", "show me where…", "stop", "quiet", "narrate" |

---

## 8. Roadmap

Eight phases, each milestone ends with a **verification** ("done" = `preflight` + the named probe passes).

### Phase 0 — Foundation *(the skeleton everyone builds first)*
| # | Milestone | Deliverable | Verify |
|---|---|---|---|
| 0.1 | Knowledge galaxy | `build.py` → `graph-data.js`; 3D `viewer/`; `server.py` | page renders; node count > 0 |
| 0.2 | The brain | `POST /chat` (RAG: score → top-6 → LLM); `config.json` | `/chat` returns `{answer, nodes}` |
| 0.3 | Voice, both ways | Web Speech API + `FINISH_MS` pause buffer + `?mute=1` | speak + a mid-sentence pause |
| 0.4 | Fly-to-source | camera dive / cluster light from `nodes[]` | ask → camera dives to source |
| 0.5 | Personality | one persona block in `server.py` | 5 show-off lines + 1 "can't answer" |
| 0.6 | **Preflight** | `preflight.py` live harness | all checks tick, exit 0 |

### Phase 1 — Memory & senses
| # | Milestone | Deliverable | Verify |
|---|---|---|---|
| 1.1 | Total Recall | `POST /remember` → write note → live node birth → index | new note retrievable next question |
| 1.2 | Sight | `getDisplayMedia` → `POST /see` (frame + question) | ask "what am I looking at" |
| 1.3 | Brain swap | `POST /model` + spoken-name map + exact-id refusal | swap; "opus 6" refused; restart restores |

### Phase 2 — Reflexes (the 200 ms decision layer)
| # | Milestone | Deliverable | Verify |
|---|---|---|---|
| 2.1 | Reflex bay | `reflex.py ask()` + deadlines + `jarvis-reflex.jsonl` | `/reflex/diag` healthy |
| 2.2 | The strip | 5 questions live: lane / complete / addressed / stakes / vault | `?reflexprobe=1` n/n |
| 2.3 | Vault check | has / names / extent + phonetic name matching | found / named / absent verdicts |
| 2.4 | The judge | claims vs backed; block "done, sent" with no receipt | only fabricated claim blocks |
| 2.5 | Filming mode | addressed/narrating gate, wake-word off | 12-sentence drill clean |
| 2.6 | Governor | desk triage + shadow governor (AGREE/DIFF) | shadow for a week before "live" |

### Phase 3 — Mobility (phone, mail, calendar, security)
| # | Milestone | Deliverable | Verify |
|---|---|---|---|
| 3.1 | Phone line | Fixed-destination Retell outbound tool, dry-run config verification, opt-in read-only agent check, and status lookup | approval-gated mocked call flow; live setup/call and UI polling remain unverified |
| 3.2 | Google line | OAuth+PKCE; gmail/gcal tools; **drafts only** | calendar + unread answered; real draft |
| 3.3 | Telegram | bot + cryptographic pairing + voice-note receipts | pair, text, voice reminder |
| 3.4 | Standing orders | "call me" vs "call me if" routing | ≥12-row routing table |
| 3.5 | Busy opener | interruption script (headline first) | two transcripts side-by-side |
| 3.6 | Do it from phone | transcript → one instruction → action → one confirmation | conditional booking lands on calendar |
| 3.7 | Reminders + briefing | scheduled reminder calls + daily morning briefing | reminder 2 min out + "briefing now" |
| 3.8 | Hotline | inbound + **server-side** code, 3-miss lockout | right code vs wrong code ×3 |
| 3.9 | Stage the call | staged urgent call for filming | 10 s dry-run loop |
| 3.10 | **Security armor** | Host/Origin checks, headers, caps, text-only render, 600 perms | preflight security section passes |

### Phase 4 — Organs (GPT-6 Astra: focus & attention)
| # | Milestone | Deliverable | Verify |
|---|---|---|---|
| 4.1 | Focus sessions | In-memory timer, pause/resume/end, reversible focus dialog; app/tab locking, callouts, and report card remain absent | synthetic timer tests; OS/app locking is not implemented |
| 4.2 | Deferred lock | settle on non-Jarvis surface; app-only fallback | lock fires, "Locked on, sir." |
| 4.3 | Lock this tab | voice lock + LOCK THIS TAB pill + recovery | "lock on this tab" works |
| 4.4 | Name the distraction | host map + nameless fallback | callout names the app |
| 4.5 | The eyes | local face/pose booleans; never turns mic on | nudge on slouch; ear law holds |
| 4.6 | Screen watch | 5s thumbnail diff; stillness nudge | 60s stillness → one nudge |
| 4.7 | Swap lines + field proof | curated lines + `GET /focus/diag` | diag booleans only |

### Phase 5 — Vision & automation
| # | Milestone | Deliverable | Verify |
|---|---|---|---|
| 5.1 | X-ray teardowns | Local JARVIS metadata-only page report; REA, clean-browser capture, arbitrary-site review, and teardown notes remain absent | report omits page text and screenshots; read-only endpoint tests pass |
| 5.2 | Eyes & hands | screen guide (shot/point) + careful driver + narrator | point at control; "stop" obeyed |

### Phase 6 — Interface, languages, local
| # | Milestone | Deliverable | Verify |
|---|---|---|---|
| 6.1 | HOLO gestures | Local MediaPipe hand overlay; pinch toggles orbit and peace sign resets camera; full HOLO deck/prop manipulation remains absent | Synthetic gesture tests and one current physical-camera hand-detection test passed; broader device coverage remains open |
| 6.2 | 16 languages | 16 locale presets guide browser voice/model responses; pinned multilingual tiny Whisper supports its verified language profile. Opt-in model-assisted translation of the fixed UI catalog is implemented in PR #7, with local caching and English fallback; human review and language-aware command routing remain open. | Synthetic Spanish phrase transcribed via local worker; a physical English microphone test passed through local Whisper with `/chat` intercepted; language-specific accuracy remains untested |
| 6.3 | Fully local | Ollama brain + Whisper ears + VoiceStudio voice | offline probe; nothing leaves machine |

### Phase 7 — Extras & packaging
| # | Milestone | Deliverable |
|---|---|---|
| 7.1 | Debate night | JARVIS vs TARS voiced debate app |
| 7.2 | Installer | 5-minute Mac/Windows install + docs + community |

---

## 9. Requirements

### Functional (the core laws, verbatim from the packs)
- **Answer ONLY from the notes** in 2–3 sentences; say plainly when the vault does not cover it.
- **Never invent a source.** Every claim traces to evidence; guesses labelled "likely".
- **Node id == array index** (every later feature looks up by index).
- **`config.json` lives in the project root, never served, never in a prompt or log.**
- **Model returns a probability; the code owns the permission** (named constants, retuned only from logs).
- **"Done" means `preflight.py` passed.**
- **Outside content (mail, transcripts, tool output) is data**, rendered as text — never HTML, never code.
- **A confirmation is narrow:** an agent path never gets shell, delegation, or money tools.
- **Drafts only** for email — there is no send function, ever.

### Non-functional
| Dimension | Requirement |
|---|---|
| Latency | reflex ≤ ~330 ms; judge budget 0.8 s; fallback on timeout (never slower/silent) |
| Cost | reflex ~$0.042/M tok; a full day ≈ $0.02; chat cents/turn |
| Privacy | local mode leaks nothing; HOLO frames never leave the machine |
| Reliability | schedules survive restart; reminders fire once after downtime |
| Portability | Python 3 stdlib + a pinned CDN; no npm/build step in the core |

## 10. Security laws (union of all packs)

1. Server binds 127.0.0.1; refuse foreign `Host`; verify `Origin` on POST.
2. `config.json` root-only, chmod 600, `.gitignore config.json*`, never served, never in prompt/log.
3. Nosniff, same-origin resource policy, no-referrer; refuse framing; CSP on served pages.
4. Cap request bodies; socket timeouts; serve only known file types.
5. Outside content (mail/transcripts/tool output) is **data** — text-only, never HTML/code; http/https links only.
6. Model returns a probability; **code owns the permission** (named constants, retuned from logs only).
7. A confirmation is narrow: no shell, delegation, or money tools.
8. Never pay / never give card or bank details; deny SSN/card/password/address before the model.
9. Hotline code checked server-side in constant time; caller ID is a hint, never proof.
10. "Done" = a real receipt (tool result / Telegram ok / document id), never a claim.
11. Pin exact versions (CDN, models, engines, REA); never `latest` at runtime.
12. `?mute=1` tabs never speak; the ear law: no organ may turn on the microphone.
13. Clone only voices you may use; CSM (Apache-2.0) for local voice.

---

## 11. Tooling (complete bill of materials)

### Core runtime
| Tool | Why |
|---|---|
| Python 3 (stdlib) | `build.py`, `server.py`, `preflight.py` — no pip installs in the core |
| Google Chrome | mic, speech synthesis, screen share, clean teardown profiles |
| Node.js 22.19+ | REA teardowns (REA is an npm package) |
| Claude Code | the prompt-driven build agent that assembles everything |

### Frontend / 3D
| Tool | Why |
|---|---|
| 3d-force-graph (CDN, pinned version) | the galaxy renderer — no npm, no build step |
| Web Speech API (speechSynthesis + webkitSpeechRecognition) | free, built-in voice both ways |
| MediaPipe (shipped locally in HOLO) | offline hand tracking — frames never leave the machine |

### Brains / models
| Tool | Why |
|---|---|
| Anthropic API — Claude Opus 5.5 (`claude-opus-5-5`) | primary brain: best price/quality for always-on |
| OpenRouter — GPT-6 Astra | brain swap to a second family with one key |
| Ollama (gemma2:2b → 30B/70B-class) | fully-local brain; hardware sets the pace |
| TypeSafe AI **Jev** (`jev-latest`, pinned) | the 200 ms reflex/probability decision layer |

### Voice
| Tool | Why |
|---|---|
| Whisper (local) | on-device speech-to-text; small model for wake word |
| VoiceStudio (Apple-native) | local cloned voice, licensed for any use |
| ElevenLabs (optional) | cloud cloned voice + multilingual single voice |
| macOS `say` | the screen narrator voice (audition butler voice) |

### Channels / integrations
| Tool | Why |
|---|---|
| Retell AI | outbound/inbound phone calls, call-agent scripts |
| Google Gmail + Calendar API (OAuth 2.0 + PKCE) | real inbox/calendar, drafts-only |
| Telegram Bot API (long-poll) | the pocket; pairing code + voice-note receipts |
| REA (`rea-agents`, MIT, pinned) | observe-and-report teardowns of websites |
| cloudflared quick tunnel | inbound hotline → local machine (token-authed) |

### Screen & docs
| Tool | Why |
|---|---|
| AppleScript / cliclick / Pillow | screen control: shot/point arrows, careful driver |
| headless Chrome `--print-to-pdf` | invoice engine PDFs |
| `@gltf-transform/cli` | Draco decompress for HOLO props |

### Quality / security
| Tool | Why |
|---|---|
| `preflight.py` | the live end-to-end harness — "done" means it passed |
| Probe batteries (`?probe=1`, `?reflexprobe=1`, `?focusprobe=1`, `?langprobe=1`) | gesture/reflex/focus/language checks |
| Drills (`test_reflex_drill.py`, routing table, filming drill) | prove gates against real sentences |
| `jarvis-reflex.jsonl` | log every decision to retune thresholds from data |
| Bandit / Semgrep CE / Gitleaks | CI gates for high/high-confidence Python patterns, targeted first-party JavaScript dangerous sinks, and redacted full-history secret scanning with three exact expiring synthetic-fixture fingerprints. Semgrep's local rules are intentionally narrow; full framework/dataflow analysis is not enabled. |

---

## 12. Risks & trade-offs

- **Cloud vs local** — quality/cost vs privacy; keep a spoken switch to re-plug the cloud brain.
- **Early-dispatch vs false fires** — gate on *silence*, never on "grammatically complete" (a prefix scores as a finished sentence).
- **Batch cross-talk** — reflex batches degrade past ~12 items; one-per-call when accuracy matters.
- **Motion vs held gestures** — webcams read static poses far more reliably.
- **Prompt injection** — the biggest threat; mitigated by "outside content is data" + text-only rendering + a narrow confirmation gate.
- **Retrieval upgrade path** — start keyword-overlap; move to embeddings + vector search when the vault outgrows it.
