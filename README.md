# JARVIS

JARVIS is a local-first Python application with a Markdown knowledge vault, a browser-based 3D viewer, and optional cloud/local language-model backends. The selected deployment is single-user and loopback-only: the logged-in OS account is the trust boundary, and the server binds to `127.0.0.1` without application login. Do not expose it to a LAN or the internet; remote or multi-user use requires a separate authentication and deployment design.

## Contents

- [Requirements](#requirements)
- [Quick start](#quick-start)
- [Configure model agents](#configure-one-or-more-model-agents)
- [Tools and integrations](#tools-and-integrations)
  - [Gmail drafts](#gmail-drafts-optional-draft-only)
  - [Workflow planning](#workflow-planning)
  - [Read-only Gmail and Calendar](#read-only-gmail-and-calendar-optional)
  - [Telegram](#telegram-sending-optional-outbound-only)
  - [Retell](#retell-outbound-calls-optional)
- [Local features](#local-features)
  - [Focus sessions](#local-focus-sessions)
  - [HOLO hand tracking](#local-holo-hand-tracking-optional)
  - [Page inspection](#read-only-jarvis-page-inspection)
- [Development, validation, and release](#development-validation-and-release)
- [Answer feedback and evaluation](#answer-feedback-and-offline-evaluation)
- [Voice](#voice)
  - [Interface translation](#interface-translation)
- [Memory](#memory)
- [Operational limits](#operational-limits)

## Requirements

- Python 3.10 or newer; core server and provider adapters use only the Python standard library.
- Optional persistent encrypted memory requires the hash-locked packages in `requirements.txt` plus a supported OS credential store (Secret Service on Linux, Keychain on macOS, or Credential Manager on Windows). Direct dependency ranges are maintained in `requirements.in`; `requirements.txt` locks transitive dependencies and hashes for supported platforms. `requirements-security.in` and `requirements-security.txt` pin and hash-lock the CI-only vulnerability audit and license inventory tools. The status endpoint detects a supported backend; the OS store may still require unlocking when memory is enabled. Without a working secure store, memory stays unavailable and Jarvis refuses plaintext fallback.
- Optional local Whisper uses the separate hash-locked `requirements-voice.txt` in a Python 3.12 worker; model weights are not bundled. Browser TTS prefers installed browser voices. If none are available, checking **Use local device speech only** enables an optional same-host Speech Dispatcher fallback through the loopback server; `spd-say` and its `espeak-ng` output module must be installed by the OS package manager and are not bundled.
- Node.js 18 or newer to run the repository's browser behavior tests and safe preflight JavaScript checks.
- A modern browser. The 3D graph loads `3d-force-graph@1.73.3` from a pinned CDN URL with SHA-384 Subresource Integrity; the viewer still needs internet access for that asset.
- At least one model endpoint if chat responses are required. Jarvis can also run its UI and note graph without a configured model.

## Quick start

From the project directory, build the graph and start the local server:

```bash
python3 build.py
python3 server.py
```

Open <http://127.0.0.1:4700/>. This core-only setup uses Python's standard library. For encrypted persistent memory, use the optional virtual-environment setup in [Development, validation, and release](#development-validation-and-release). Configure a model agent below to enable chat responses; the viewer and note graph can run without one.

## Configure one or more model agents

The `agents` configuration supports:

- `openai_compatible`: any service implementing the OpenAI Chat Completions API, including compatible hosted gateways and local servers such as Ollama, vLLM, or LM Studio.
- `anthropic`: the native Anthropic Messages API.

This is protocol interoperability, not support for every model-specific API. A model must be served through one of these supported protocols; other APIs need a provider adapter. The direct OpenAI endpoint uses `max_completion_tokens`; other OpenAI-compatible endpoints retain `max_tokens`. Vault retrieval uses a local BM25-style lexical ranker with title weighting and caches parsed notes until file metadata changes; it does not yet use embeddings or semantic search. When a non-small-talk question has no matching notes, chat abstains deterministically without calling a model.

Copy the structure from [`config.example.json`](./config.example.json) into the existing project-root `config.json` without overwriting any existing settings or credentials. Replace the example model identifiers with IDs accepted by the selected endpoint. Set cloud credentials in the environment instead of putting them in agent entries:

```bash
export OPENAI_API_KEY="your-provider-key"
export ANTHROPIC_API_KEY="your-anthropic-key"
```

Each agent requires a unique `id`, a `provider`, and a `model`. OpenAI-compatible agents also require `base_url`, the API root (for example, `https://host.example/v1`). Configure API keys using `api_key_env`; local endpoints can omit it. HTTPS is required for non-loopback endpoints; plain HTTP is accepted only for loopback hosts. Inline credentials in agent entries are rejected.

All configured agents receive the same current question and retrieved note context and run concurrently. The response includes each agent's result. Set `synthesis_agent` to one configured agent ID to enable the optional synthesis checkbox in the viewer. Synthesis is an additional model request and may incur additional latency and provider cost. Agents have no tools or action permissions.

The older single-model fields (`model`, `api_key`, `openrouter_api_key`, and `backend`) remain supported when `agents` is absent; its model identifiers are restricted to those in [`brain/models.py`](./brain/models.py). Use the `agents` array for custom model IDs and endpoints.

## Tools and integrations

### Gmail drafts (optional, draft-only)

The draft connector requests only `https://www.googleapis.com/auth/gmail.compose`. It creates a plain-text draft after an explicit preview and confirmation; it never reads, sends, or deletes mail. Read-only access is a separate optional connection below, with a separate token file and separate scopes.

1. In Google Cloud Console, enable Gmail API, configure the OAuth consent screen and test user, and create an OAuth client that accepts loopback redirects.
2. Set `JARVIS_GOOGLE_CLIENT_ID` in the environment before starting Jarvis. `JARVIS_GOOGLE_CLIENT_SECRET` is optional for installed-app clients and must also be supplied via the environment if your chosen client type requires it.
3. Register `http://127.0.0.1:4700/google/oauth/callback` as the redirect URI if the OAuth client type requires an exact URI. If using a different `JARVIS_PORT`, configure that port's matching callback URI.
4. Add `"enabled_tools": ["google.gmail.create_draft"]` to the project-root `config.json` (preserving its existing keys), restart Jarvis, open the Gmail draft controls, connect the account, review the preview, then explicitly choose **Confirm create draft**. The result is saved in Gmail Drafts; it is not sent. For workflows, enable `jarvis.vault.search` and `google.gmail.create_draft_from_plan` as well.

Tools are disabled unless their IDs are explicitly listed in `enabled_tools`. `GET /tools` exposes only registered metadata and enabled/disabled state. New connectors must be registered in trusted project code; there is no dynamic plugin import, arbitrary shell tool, or MCP server execution in this phase. Sensitive tool requests create short-lived, single-use approvals and write argument-free lifecycle metadata to `logs/tool-audit.jsonl`.

The registry requires each connector to declare a namespaced ID, JSON object schema, capabilities, risk class, trusted handler, and (for sensitive tools) a trusted approval-summary builder. Proposals are validated against the registered schema; caller-supplied summaries are ignored. Approval tickets expire after 10 minutes, are single-use, and must be confirmed through the same-origin API. This is a defense against model-triggered actions, not authentication against other local processes; keep the service bound to loopback.

### Workflow planning

The workflow planner is user-started and accepts strict JSON plans with at most six sequential steps. It can use only registry tools that are both registered for workflow use and explicitly enabled in `enabled_tools`. Add `jarvis.vault.search` and `google.gmail.create_draft_from_plan` to enable the initial local-search → draft workflow. Model output is parsed and checked against each tool's input/output schemas; result references must point to declared fields from earlier steps. No generated code, shell commands, dynamic imports, or MCP calls are executed.

Click **Plan workflow** to send the task plus enabled tool metadata to the selected planner model; no note or memory contents are included at planning time. Review the plan, then click **Start read-only steps**. Read-only vault search runs only after that click. When a write is next, Jarvis pauses and displays the fully resolved arguments; **Approve this write step** is required before the connector runs. Note excerpts used in a draft are visible in that approval view. Plans and intermediate results are in memory for at most 15 minutes and are lost on server restart. A failed or expired workflow must be replanned rather than retried automatically.

Task text is sent to the configured planner provider when the user requests a plan. If that is a cloud provider, only enable this feature for tasks appropriate to share with it. The workflow planner itself does not receive retrieved notes or saved memories.

The workflow APIs are `POST /workflows/plan`, `/workflows/start`, `/workflows/approve`, `/workflows/status`, and `/workflows/cancel`. Plans are held in process memory for up to 15 minutes and disappear on restart. The planner uses `planner_agent` from the agents configuration when set, otherwise the first configured agent; legacy mode uses the active legacy provider. `claude_cli` workflow planning and UI translation remain disabled because JARVIS does not enforce backend-specific output budgets for those operations. Direct chat calls run with Claude Code tools, MCP servers, user/project customizations, slash commands, and session persistence disabled.

To add a connector, implement its bounded provider/client separately, register a `ToolDefinition` in trusted server startup code, define the smallest practical capability and input/output schemas, require approval for writes, add mocked tests for success/failure and replay, and document credentials using environment variables. Mark it workflow-eligible only if its result schema and side effects are safe for sequential planning. Do not dynamically import untrusted plugins or expose raw subprocess execution. MCP server integration is not implemented.

Refresh tokens are stored in `tokens/google-oauth.json` with mode 0600, and `tokens/` is gitignored. OAuth uses state validation and PKCE. Preview confirmations expire after 10 minutes and are single-use. The owner authorized a live test and the Gmail compose tool is enabled in the local ignored config, but the OAuth connection remains disconnected; no Google request was made. Configure and connect the test account locally before relying on live behavior.

### Read-only Gmail and Calendar (optional)

This is a separate OAuth connection from draft creation. Enable both Gmail API and Google Calendar API in the Google project. It requests `https://www.googleapis.com/auth/gmail.readonly` and `https://www.googleapis.com/auth/calendar.readonly`, uses PKCE and the callback `http://127.0.0.1:4700/google/readonly/oauth/callback`, and stores its refresh token in `tokens/google-readonly-oauth.json` with mode 0600. Configure the same loopback callback in the OAuth client and set the client ID/optional secret as described above. The Gmail scope itself permits broad message reading at Google; Jarvis's connector deliberately uses Gmail's metadata format and returns only sender, subject, date, and a snippet capped at 500 characters. Calendar reads only the primary calendar, returns event summary/time/location, limits results to five, and rejects ranges longer than 31 days. Neither tool can change account data.

To enable the connection, preserve other `enabled_tools` entries and add both `google.gmail.search` and `google.calendar.list_events` to the project-root `config.json`, then restart Jarvis. Open **Plan workflow** and choose **Connect read-only Google**. The button is unavailable until both tools are enabled; OAuth starts only after the click. Review the generated plan, then explicitly select **Start read-only steps** before any account data is fetched. The plan task/search terms go to the configured planner when planning; fetched Gmail/Calendar results stay in the local workflow response and are not sent to a model by the executor. Use a local planner if task text must not leave the machine. Revoke access in the Google account and remove `tokens/google-readonly-oauth.json` (with Jarvis stopped) to disconnect. The owner authorized read-only tests and the tools are enabled locally, but OAuth remains disconnected; no Google API call was made.

### Telegram sending (optional, outbound only)

Set `JARVIS_TELEGRAM_BOT_TOKEN` and `JARVIS_TELEGRAM_CHAT_ID` in the server process environment. The bot token is never accepted in `config.json` or a workflow, and the target chat is fixed by the environment rather than model-selected. `/telegram/status` exposes only whether configuration is valid and a masked destination hint. Add `telegram.send_message` to `enabled_tools` to expose the capability.

Telegram sending is a write: a workflow plan does not send anything, and **Approve this write step** is required after reviewing the destination and full message text. The connector sends plain text only, caps messages at 4096 characters, returns only a message ID receipt, and has no polling, inbox reading, media, or delete operation. Sends are not retried automatically; check the target chat before manually retrying an uncertain send. On 2026-11-29, one user-approved test message was sent through JARVIS's server-side approval flow and returned a successful receipt. Local configuration status alone does not validate the provider token.

### Retell outbound calls (optional)

The `phone.call_me` tool can initiate a Retell phone call to one fixed, locally configured number. Set `RETELL_API_KEY`, `JARVIS_RETELL_FROM_NUMBER`, `JARVIS_RETELL_TO_NUMBER`, and `JARVIS_RETELL_AGENT_ID` in the server process environment, then add `phone.call_me` to `enabled_tools`. `/phone/status` reports configuration state and a masked destination only. The provider call is billable and sends the approved headline and notes to Retell; it is disabled unless allowlisted and every workflow call requires explicit approval. Neither the target number nor the Retell agent ID is model-selectable.

The existing Retell Response Engine agent must be configured to use the `headline` and `notes` dynamic variables and to identify itself as an AI. Run `.venv/bin/python scripts/setup_retell.py` for an offline dry-run of local configuration; it does not contact Retell or create resources. Add `--verify-agent` only when you want a read-only Retell API check of the configured agent's existence, publish state, voice, and response engine. Jarvis does not create or modify Retell agents, make inbound calls, or expose a public webhook/tunnel.

A successful call request returns only an `initiated` receipt; it does not claim the call connected or finished. The Retell call-status panel checks a specific call only after you enter its ID and click **Check status** (or use `GET /phone/calls/{call_id}`). The route is available only when `phone.call_me` is explicitly enabled. It returns bounded status metadata and duration only; phone numbers, transcript, recordings, and provider details are omitted. Retell statuses include `registered`, `not_connected`, `ongoing`, `ended`, and `error`. If call creation times out, check call history before retrying; Jarvis does not automatically retry. On 2026-11-29, one approved test-call attempt returned HTTP 502 without a call receipt; the owner later confirmed a call record exists in Retell history. The call status was not checked because Jarvis received no call ID; do not retry, and use the call-status panel if you want to verify it. See the [Retell create-phone-call API](https://docs.retellai.com/api-references/create-phone-call), [get-agent API](https://docs.retellai.com/api-references/get-agent), and [get-call API](https://docs.retellai.com/api-references/get-call).

## Local features

### Local focus sessions

The focus timer runs locally for 1–180 minutes and supports pause, resume, and end. **Focus view** opens a reversible, keyboard-dismissible dialog with the timer and controls; it does not lock the OS, block sites, monitor tab changes, capture the screen, or turn on the camera or microphone. The session is held in server memory and resets if Jarvis restarts; no focus history or attention telemetry is stored.

### Local HOLO hand tracking (optional)

Provision the pinned local assets once with `.venv/bin/python scripts/setup_holo_assets.py --install`. The setup script verifies the MediaPipe Tasks Vision 1.2.3 npm archive SHA-512, the model SHA-256, and the upstream Apache license file before placing assets under ignored `viewer/vendor/mediapipe/`.

Click the hand button, then **Start local tracking**. Only then does the browser request video permission; the request explicitly excludes audio. MediaPipe runs locally, shows a hand-landmark preview, and the client never uploads camera frames. Pinch toggles the galaxy's decorative orbit; a peace sign resets the galaxy camera. Both actions are local, edge-triggered, and debounced; gestures cannot open notes or trigger external tools. Tracking stops when **Stop tracking** is clicked, the dialog closes, the tab is hidden, or the page unloads. An authorized browser-device check produced a live video stream and one detected hand, then stopped the track; the browser did not establish whether the source was a physical or virtual camera.

The MediaPipe Tasks Vision runtime and hand-landmarker model are Apache-2.0 per the [upstream package metadata](https://registry.npmjs.org/@mediapipe/tasks-vision/1.2.3) and [official model card](https://storage.googleapis.com/mediapipe-assets/Model%20Card%20Hand%20Tracking%20(Lite_Full)%20with%20Fairness%20Oct%202021.pdf). The model card describes the model as experimental and warns that results can vary with low-end cameras, low light, and motion blur.

### Read-only JARVIS page inspection

The magnifier button opens a local teardown summary for the current JARVIS page. It reports DOM element counts, viewport size, resource counts/hostnames, runtime error counts, and boolean server readiness checks. It never reads page text, form values, transcripts, or screenshots; it makes only a same-origin `GET /teardown/diag`, saves no report, and performs no clicks or typing. It does not inspect arbitrary websites or control the Linux desktop.

## Development, validation, and release

### Install and run

From the project directory (core-only use):

```bash
python3 build.py
python3 server.py
```

For encrypted memory support, install the optional dependencies from the hash-locked file in an isolated virtual environment and use that Python to run Jarvis:

```bash
python3 -m venv .venv
.venv/bin/python -m pip install --require-hashes -r requirements.txt
.venv/bin/python server.py
```

Open <http://127.0.0.1:4700/>. Set `JARVIS_PORT` to use another loopback port.

### Dependency maintenance

After reviewing dependency updates, regenerate the application and CI security-tool locks with:

```bash
uv pip compile --python-version 3.10 --universal --generate-hashes -o requirements.txt requirements.in
uv pip compile --python-version 3.12 --universal --generate-hashes -o requirements-security.txt requirements-security.in
```

### Tests and continuous integration

To run the offline tests (the full suite includes optional-memory tests and therefore uses the venv dependencies):

```bash
.venv/bin/python -m unittest discover -s tests -v
node --test tests/test_*.js
```

The GitHub Actions workflow in `.github/workflows/ci.yml` runs hash-locked application tests and safe offline checks on Python 3.10, 3.12, and 3.14 with Node.js 22. Python 3.12 and 3.14 jobs run the high-severity/high-confidence Bandit Python SAST gate, dependency audits, runtime license gate, and CI security-tool license inventory. A separate JavaScript SAST job uses the Semgrep CE 1.187.0 image pinned by digest and an in-repository rule set for dynamic code execution and HTML insertion sinks; scans run offline after image pull, with a read-only source mount, and upload no source. Positive/negative fixtures test the rules. This is a targeted pattern gate, not full framework/dataflow SAST. A separate Gitleaks v8.30.1 job verifies the official binary checksum and scans full Git history with fully redacted output. `.gitleaksignore` suppresses only three exact fingerprints for the owner-confirmed synthetic Retell test fixture, with documented owner, reason, and an enforced expiry of 2027-05-28; the current fixture now uses the low-entropy placeholder `test-key`, and history is not rewritten. The Python 3.12 job inventories the optional Whisper stack and generates its CycloneDX SBOM without fetching model weights. That stack includes MPL-2.0 `tqdm`; voice distribution remains on hold pending licensing review.

### Licensing, dependency audits, and releases

JARVIS source is licensed under MIT in [`LICENSE`](./LICENSE), copyright Legion. The direct graph/HOLO assets and CI actions are inventoried in [THIRD_PARTY_NOTICES.md](./THIRD_PARTY_NOTICES.md). PR #6 contains a verified 33-package integrity/license inventory for the graph bundle; it remains open and its changes are not yet on `main`. The optional PyAV wheel's bundled FFmpeg notices remain unresolved, and voice-enabled distribution stays blocked. The local Speech Dispatcher fallback is an optional host dependency, not bundled or redistributed by JARVIS; its OS package and output-module terms remain the responsibility of the host installation. `pip-licenses` reads installed metadata, not source license texts or bundled native libraries. `pip-audit` sends package names/versions to PyPI's advisory API; neither tool sends source code, secrets, prompts, or user data. Dependabot proposes weekly updates and does not auto-merge them.

The manual `.github/workflows/release-candidate.yml` workflow builds a source-only archive from a clean Git checkout. It refuses tracked private configuration, notes, logs, generated graph data, databases, PDFs, and ignored model assets. This path policy is not itself a secret scanner; CI separately scans full Git history with Gitleaks, honoring only the three exact reviewed synthetic-fixture fingerprints in `.gitleaksignore`. The suppressions fail CI after their documented expiry unless explicitly reviewed and renewed. It does not scan ignored local files or secrets outside Git history. On 2026-11-28, an authorized run built and uploaded a private candidate from `main` commit `1ce0d15`; tests, SBOM, and the runtime license gate passed. The private artifact expires 2026-12-12. GitHub provenance attestation then failed with “Feature not available for user-owned private repositories,” even though the account has Enterprise Cloud. This was an interim candidate and does not include open PRs #6 or #7. The workflow does not create a GitHub Release or publish package assets. Repository visibility was not changed; no public release or successful attestation exists.

#### Run dependency audits

Generate the local dependency audit and runtime SBOM with:

```bash
.venv/bin/python -m pip install --require-hashes -r requirements-security.txt
.venv/bin/python -m pip_audit --requirement requirements.txt --strict --require-hashes --format cyclonedx-json --output sbom.cdx.json
.venv/bin/python -m pip_audit --requirement requirements-security.txt --strict --require-hashes
.venv/bin/python -m scripts.check_dependency_licenses --scope runtime
.voice-venv/bin/python -m scripts.check_dependency_licenses --scope voice
```

### Health and API checks

`GET /healthz` is a local liveness/readiness check for the viewer directory, notes directory, and generated graph asset. It deliberately does not probe models, Google, or Telegram; an `ok` response is not proof that external providers are reachable.

Try these note-grounded questions: “What are our retainer pricing tiers?”, “What is our current cash balance and runway?”, and “What is the onboarding checklist?”

The provider configuration can be checked at `GET /agents`; it returns agent identifiers and model metadata, never credentials. This is a configuration check, not a live model-availability probe. Chat uses `POST /chat` and accepts an optional boolean `synthesize` field. When synthesis is enabled, the response includes `agent_responses` and a `synthesis` result.

Run `.venv/bin/python preflight.py` for safe offline checks when using the memory-enabled environment (or `python3 preflight.py` for core-only checks). If write tools are enabled in local `config.json`, the preflight deliberately skips Gmail-draft preview and workflow-planner probes to avoid audit writes or model calls; these appear as warnings, not failures. The separate `--live` mode retains legacy end-to-end probes and can contact configured providers and temporarily write a capture note/regenerate graph data; inspect those effects and use it only when intended.

## Answer feedback and offline evaluation

### Feedback

After a completed answer, choose **Yes** or **No** to submit an optional rating. Jarvis stores only the rating, timestamp, model label, response mode, source count, and a one-use feedback ID in `logs/feedback.jsonl` (file mode 0600). The question, answer, note excerpts, and agent outputs are not included. No feedback is stored until you explicitly choose a rating. The local log is ignored by Git; stop Jarvis and remove that file to clear the collected ratings.

Summarize ratings by model and response mode without contacting any model:

```bash
.venv/bin/python -m core.evaluation
```

Use `--input PATH` to evaluate another JSONL log. The helpful rate is a descriptive user-satisfaction signal, not a factuality or groundedness score; use a separately curated benchmark to assess answer correctness.

### Retrieval benchmark

Run the bundled synthetic retrieval benchmark independently:

```bash
.venv/bin/python -m core.retrieval_evaluation
```

It reports source recall@k, mean reciprocal rank, and abstention accuracy for a bounded JSON dataset. Pass `--dataset PATH` and `--top-k N` to evaluate another set. The sample data is synthetic and does not inspect the private notes vault or call any model. This benchmark measures retrieval behavior only, not whether generated answers are factually correct.

## Voice

### Interface translation

Open **Interface language**, choose one of the 16 supported locale presets and a configured model, accept the disclosure, then select **Translate interface**. Translation is opt-in and applies to the fixed, catalogued JARVIS interface strings; model-generated translations may be inaccurate and should be reviewed. The browser caches completed translations locally by language, model, and catalog version. English remains the fallback until the selected catalog is complete.

Translation requests contain only allowlisted keys and fixed English interface text. They do not include chat questions, answers, notes, memories, or speech transcripts. The speech-language selector is separate: it controls speech recognition/synthesis and response-language hints, not interface translation.

### Browser voice test plan

Use Chrome or Edge at `http://127.0.0.1:4700/` and allow microphone access when prompted:

1. Click once anywhere to unlock browser audio, then type a question that matches an existing note (for example, “What are our retainer pricing tiers?”). Confirm the answer appears and is spoken aloud.
2. Click the microphone button and say the same question. Confirm the listening indicator appears, then the thinking indicator, and the resulting answer is spoken.
3. Say a short phrase, pause briefly, then continue the question before the 900 ms silence window expires. Confirm the combined transcript follows the same chat path.
4. Deny microphone permission and click the microphone button. Confirm JARVIS reports the recognition problem and does not submit a partial transcript.
5. Open `http://127.0.0.1:4700/?mute=1`, ask a question after the first click, and confirm speech remains muted.

The **Use local device speech only** option restricts text-to-speech to browser voices marked as local; if none are available, JARVIS does not fall back to a remote voice. The existing browser speech-recognition API may use a remote service unless the local Whisper option is ready and selected.

Use the **Speech language** selector to choose one of 16 locale presets or a locale reported by an installed browser voice. The selected BCP-47 locale controls browser speech recognition/synthesis and adds a response-language instruction to every configured model agent and synthesis call; this adds no translation request and does not translate source notes. Speech language is separate from the opt-in interface translation described above. Model language quality varies. Browser speech recognition may transmit microphone audio to the browser's recognition provider; selecting a locale does not make that service local. Local Whisper can use the English-only `tiny.en` model or the separately provisioned multilingual `tiny` model, if the selected language is in that model's verified language profile.

### Optional local Whisper worker

JARVIS can run a separate Python 3.12 worker for local Whisper transcription while the main server stays on its existing Python runtime. Install the locked worker dependencies and start it from the project directory:

```bash
uv python install 3.12
uv venv --python 3.12 .voice-venv
uv pip install --python .voice-venv/bin/python --require-hashes -r requirements-voice.txt
```

For the provisioned tiny English model, set its local directory and pinned digest in the worker environment before starting it:

```bash
export JARVIS_WHISPER_MODEL_DIR="$PWD/.voice-models/systran-faster-whisper-tiny.en-0d3d19a32d3338f10357c0889762bd8d64bbdeba"
export JARVIS_WHISPER_MODEL_SHA256="1a5afae06a4db91c975c9a9d78be5cc110ee4ea022ad57d55492e4550e936b2a"
.voice-venv/bin/python voice_worker.py
```

For the approved multilingual tiny model instead, stop the running worker and start it with this model path and pinned digest:

```bash
export JARVIS_WHISPER_MODEL_DIR="$PWD/.voice-models/systran-faster-whisper-tiny-multilingual-d90ca5fe260221311c53c58e660288d3deb8d356"
export JARVIS_WHISPER_MODEL_SHA256="dcb76c6586fc06cbdac6dd21f14cfd129cc4cdd9dce19bf4ffa62e59cbe6e6d1"
.voice-venv/bin/python voice_worker.py
```

The worker advertises a language profile only when the configured model digest matches a known, verified checkpoint. The pinned multilingual tiny checkpoint profile supports the language codes in its model card, though accuracy varies by language and the card describes the original model's measured results primarily on English datasets. A custom model defaults to English unless `JARVIS_WHISPER_SUPPORTED_LANGUAGES` is explicitly set in the worker environment after verifying that model's card and capabilities. The browser refuses local recording when the selected locale is not in the worker's profile, before requesting microphone access.

For another model, set `JARVIS_WHISPER_MODEL_DIR` to an existing CTranslate2 model directory containing `config.json`, `model.bin`, and `tokenizer.json`, and set `JARVIS_WHISPER_MODEL_SHA256` to the independently verified SHA-256 of `model.bin`. The worker verifies the digest before loading. Run it in a separate terminal alongside the main server. If using a non-default `JARVIS_PORT`, set the same value for both processes. The worker binds only to `127.0.0.1:4711` and writes a random per-instance secret to `tokens/voice-worker.json` with mode 0600. The main app verifies the worker instance over the same loopback connection before sending the secret or audio; status responses expose neither. Normal worker shutdown deletes the state file; if it crashes, the main app will not send anything to a process that fails the instance check. `tokens/` is gitignored.

No speech model weights are part of the application source. Two optional Systran checkpoints were separately provisioned at immutable revisions: `faster-whisper-tiny.en` (`0d3d19a32d3338f10357c0889762bd8d64bbdeba`, `model.bin` SHA-256 `1a5afae06a4db91c975c9a9d78be5cc110ee4ea022ad57d55492e4550e936b2a`) and multilingual `faster-whisper-tiny` (`d90ca5fe260221311c53c58e660288d3deb8d356`, `model.bin` SHA-256 `dcb76c6586fc06cbdac6dd21f14cfd129cc4cdd9dce19bf4ffa62e59cbe6e6d1`). For both, the config, tokenizer, and vocabulary Git blob IDs were verified. Model assets are ignored under `.voice-models/`; the multilingual model is not copied into the app source. Systran's converted model card declares MIT; OpenAI's original Whisper model card declares Apache-2.0. Keep both provenance records with any later distribution and review the exact model terms. A model ID is not accepted in place of a local path and digest. The worker uses CPU INT8 inference, one concurrent transcription, a 15-second audio cap, and a 768 MiB `model.bin` cap. Browser microphone audio is sent only to the loopback worker and temporary audio is deleted after transcription. The recognized text then follows the normal chat path; a configured cloud chat model may receive it. Use a local chat agent for end-to-end offline operation.

The local Whisper dependencies are optional and hash-locked separately from the main app (`faster-whisper` 1.2.1, CTranslate2 4.9.1, PyAV 17.1.0). The code projects are MIT-licensed; PyAV is BSD-licensed. The two selected converted model cards declare MIT; the original OpenAI Whisper tiny card declares Apache-2.0. Python 3.12 is used for the worker because the active CPython 3.14 Linux environment lacks a standard PyAV wheel; the worker avoids system-wide dependency changes. Synthetic English and Spanish-text audio were transcribed through the local worker/proxy. An earlier 3.5-second browser microphone capture (about 53 KB WebM) reached the loopback worker but returned “No speech was recognized” and could not establish whether the source was physical or virtual. A later user-confirmed physical-device test is recorded below. Full offline chat remains untested.

Speech recognition availability and voice choices depend on browser/OS support. An authorized test on the current physical devices confirmed camera hand detection and a non-empty English transcript from the local Whisper path; `/chat` was intercepted, so no provider received the test phrase. The integrated browser reports no installed Web Speech voices. The opt-in browser fallback now sends bounded text over same-origin loopback to `spd-say`, explicitly pinned to the local `espeak-ng` output module; a short phrase was played through the intended speakers and the user confirmed hearing it. Speech remains on the host and is not sent to a provider by this fallback. This verifies the fallback on this machine, not browser-native voices or other devices. Automated tests cover routing, buffering, voice preference, fallback selection, and error handling but cannot certify device audio generally.

## Memory

### Total Recall note-capture test

Type or say `remember that prompt packs make excellent free gifts`. Confirm JARVIS reports the capture, a new node appears immediately in the galaxy, the graph focuses that node, and the note is searchable on the next question. Captured notes are written under `notes/captures/`.

### Persistent memory (opt-in)

Persistent memory is separate from the notes vault and is disabled by default. Open **Memory**, explicitly enable it, and accept the consent checkbox. Use **Save this memory** for explicit preferences, facts, project context, lessons, or episodes; Jarvis does not automatically retain raw conversations or retrain model weights. Suspected sensitive content requires an additional consent checkbox. Memory text is encrypted with AES-GCM; its random encryption key is held in the OS keyring, while SQLite stores only ciphertext plus limited metadata. Cloud models receive retrieved memories only after the separate cloud-context consent is enabled. Local-only model setups can retrieve memory without that cloud consent.

The user can inspect, correct, and delete individual entries, change retention from 1–3650 days, disable retrieval, or clear all memory and remove its encryption key. Disabling memory keeps encrypted entries available for later management but stops retrieval; **Delete all memories** removes the DB and key. Database metadata (memory category/timestamps and a keyed project tag) is not encrypted. File permissions are 0700 for the data directory and 0600 for the database. These controls do not protect against a compromised logged-in OS account, filesystem snapshots, or malware with the user's privileges.

## Operational limits

- At most eight agents can be configured. Multi-agent chat runs are bounded; no more than four multi-agent runs are admitted concurrently.
- The HTTP server accepts at most 32 active requests and applies a 15-second client socket timeout. Excess connections receive HTTP 503 and can retry.
- Focus sessions are local in-memory timers (1–180 minutes); they support start, pause, resume, and end, but do not lock applications, monitor screens, or survive a server restart.
- Provider calls send the user question and relevant vault excerpts to the configured endpoints. Do not configure cloud agents for notes that must remain local; use local-only agents for those requests.
- New reflex logs store utterance length rather than text, and the reflex-log API withholds legacy utterance fields. Existing local JSONL files may still contain earlier raw utterances; they are not rewritten or deleted. If a Jev API key is configured, the reflex prepass also sends the utterance to that external service.
- Multi-agent responders currently receive the current turn and retrieved notes, not prior conversation history. The legacy single-model path retains its existing bounded conversation history.
- Multi-agent mode currently covers text chat only. Screen analysis (`/see`) remains on its existing Anthropic path and does not use the configured agent list.
- The optional legacy `backend: "claude_cli"` runs only when configured and is invoked in restricted mode with built-in tools, MCP, user/project customizations, slash commands, and session persistence disabled. It requires Claude Code v2.1.248 or newer; machine-managed hooks may still apply. Workflow planning and UI translation through this backend remain disabled because their outputs lack backend-specific resource budgets. Prefer the supported Anthropic API or OpenAI-compatible agent adapters.
- The server has no authentication and must not be exposed beyond loopback. The roadmap also tracks privacy, configuration-validation, test-isolation, and production-hardening work that remains before a production deployment.
- Gmail draft creation sends the recipient, subject, and message body to Google only after the explicit confirmation action. Do not use cloud integrations for information that must remain local.
