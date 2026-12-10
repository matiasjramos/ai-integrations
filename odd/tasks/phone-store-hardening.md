# Feature: phone-store-hardening

## Objective

Finish the phone-store assistant so it behaves reliably both locally and on Streamlit Community Cloud. No reply should hang forever, a new browser tab should not pay for a model we already know is down, and the UI should not show misleading state.

## Problem / why

- On Cloud, one "hola" hung for more than 2 minutes and left no log line.
  - google-genai sends requests with no timeout. In `_api_client.py`, `HttpOptions.timeout` unset maps to `timeout=None`.
  - httpx only logs a request after its response arrives, so a stuck call is invisible.
- A timeout from the SDK raises `httpx.TimeoutException`. That is not an `OSError`, so `GeminiChatSession.send()` would let it escape as an unhandled crash.
- In every recorded Cloud turn, the primary model returned 503 after 3-4s. The cooldown lives per browser session, so each new tab pays that failed call again.
- The sidebar shows `Catalog source: json` before the first catalog read, even when Sheets is configured.

## Scope

- In:
  - a request timeout;
  - a timeout handled as a transient error;
  - a log line when each request starts;
  - a model cooldown shared across sessions;
  - a correct sidebar source label;
  - closing the deploy doc;
  - local and Cloud verification.
- Out:
  - async calls and streaming replies;
  - a global rate limit;
  - changing the default models.

## Constraints

- Every test runs without network access.
- No secrets in logs.
- `ChatError` messages stay user-safe.
- With unchanged env vars, local behavior stays the same apart from the timeout.
- Artifacts are in English.

## Tasks

- [x] H1 (bc125e2) Gemini request timeout, with the timeout treated as transient (fallback, then a busy/unreachable `ChatError`), and an INFO log when each request starts. Files: `chat.py`, `gemini_session.py`, tests. Route: delegated writer (2+ non-trivial files).
- [x] H2 (b2b7804) Model cooldown shared across browser sessions, injected from the cached resources in `app.py`. Route: same writer.
- [x] H3 (337bc69) Sidebar catalog source: show the configured source (`sheets` or `json`) before the first read, and the source actually used (`sheets`/`fallback json`) afterwards. Route: same writer.
- [x] H4 Local verification: full `pytest`, plus a local `streamlit run` smoke test with one real message. Route: inline.
- [x] H5 Cloud verification after merge: one message from a fresh tab, logs pasted by the user. Then close D3 in `streamlit-cloud-deploy.md` and add the demo link to the README. Route: inline.

## Acceptance criteria

- A stalled request ends within about 30s.
  - The fallback model is tried next.
  - If every model times out, the user sees a safe error message and the page does not crash.
- The log shows a line when each request starts and when it finishes or fails.
- After one session records a 503, a second session skips that model for the rest of the cooldown.
- Before any message, the sidebar shows `sheets` when Sheets is configured.

## Checks

- TDD: off (project default, not configured). Runner: `.venv/Scripts/python -m pytest -q` from `phone-store-assistant/`.

## Delivery

- Branch `fix/gemini-timeout` from main 4c22aed.
- Forecast is about 200 authored lines, under budget. Strategy: ask-on-risk.
- Last reviewed boundary: 4c22aed.

## Progress

- Created 2026-12-07 from the Cloud latency investigation (PR #3 timing logs).
- H1-H3 done in commits bc125e2, b2b7804, 337bc69. Full suite: 168 passed (baseline 151). Timeout is a setting (`GEMINI_TIMEOUT_SECONDS`, default 30), caught as httpx and httpx2 `TimeoutException`.

- H4 verified 2026-12-08 (parent):
  - `pytest`: 168 passed.
  - Real session smoke with the local `.env`:
    - The sidebar label reads `sheets` before the first read.
    - The A55 answer comes from the Sheet ($599.999, stock 5).
    - Turns took between 1.0s and 6.8s.
  - `streamlit run` reports healthy.
  - AppTest with one real message: no errors, and the sidebar shows `sheets`.
  - The primary model returned a real 429, the fallback answered in 1.3s, and the sidebar switched to the lite model.
  - RDD is off (global), so no review ran. Assess: medium, under budget.

- H5 verified 2026-12-10, after PR #4 merged and the app was rebooted.
  - One message from a fresh tab:
    - 3 Gemini calls (1.7s, 1.7s, 1.2s) and 2 Sheets reads (1.1s, 0.5s);
    - about 6.6s end to end, against about 1 minute (and a hang of more than 2 minutes) before;
    - the sidebar showed `sheets`;
    - the A55 answer came from the Sheet ($599.999, 5 units).
  - The primary model returned no 503 in this run, so the fallback was not exercised on Cloud. It was exercised locally in H4.
  - The demo link was added to both READMEs, along with failure-mode rows for busy models and timeouts.

## Next step

Done. Possible follow-ups:

- harder eval cases;
- screenshots or a GIF in the README.
