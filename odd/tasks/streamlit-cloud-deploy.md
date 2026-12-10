# Feature: streamlit-cloud-deploy

## Objective

Publish the phone-store assistant on Streamlit Community Cloud so a recruiter can try it from a link, without exposing credentials, the free-tier quota or visitor data.

## Problem / why

- The Sheets adapter needs a service-account JSON **file**. Community Cloud only takes secrets as TOML text, with no file upload.
- A public link lets anyone spend the Gemini free-tier quota.
- The "Recent leads" panel would show every visitor's name and contact to everyone else.

## Scope

- In:
  - Service-account credentials from an env var holding the JSON content (the file path still works).
  - A per-session cap on user messages.
  - A public-demo flag that hides the seller view.
  - A secrets template and a README deploy section.
  - The user's own deploy.
- Out:
  - Authentication for the seller view.
  - A persistent leads DB on Cloud (SQLite there is ephemeral, which is fine for fake demo data).
  - A global rate limit across sessions.

## Constraints

- Community Cloud exposes root-level secrets as environment variables (verified in the Streamlit docs, secrets-management), so `config.py` keeps reading `os.getenv`.
- No secrets in the repo or in logs. A malformed JSON in the env var must give a safe error that does not echo its content.
- Telegram stays opt-in: unset secrets means log-only notifications. The public deploy will not set them.
- The defaults keep the current local behavior unchanged.
- Artifacts are in English.

## Design

- `GOOGLE_SERVICE_ACCOUNT_JSON`: the JSON content of the key. `build_catalog` uses Sheets when (file or JSON) and sheet id are set; the JSON wins if both are set. `SheetsCatalog` takes `credentials_info: dict | None` and calls `gspread.service_account_from_dict`. Invalid JSON raises `ValueError("GOOGLE_SERVICE_ACCOUNT_JSON is not valid JSON")` at settings load.
- `MAX_USER_MESSAGES` (default `0`, meaning unlimited): when the session reaches it, the chat input is replaced by an info message. "New conversation" does not reset the counter.
- `PUBLIC_DEMO` (default false): hides the "Recent leads" expander and shows a caption that leads go to a private seller channel.

## Tasks

- [x] D1 Service account from env JSON (config, catalog, tests). Route: delegated writer (2+ non-trivial files). Commit fce1b8e; parent follow-up c5c7124 keeps the parsed key out of `repr(Settings)`.
- [x] D2 Message cap + public demo flag (config, app, tests). Route: same delegated writer. Commit 6bfcd77.
- [x] D3 README deploy section + `.streamlit/secrets.toml.example`; user deploys and confirms that the app answers from the sheet.

## Acceptance criteria

- `pytest` passes with no network; new tests cover:
  - JSON credentials, invalid JSON, JSON preferred over the file;
  - the cap blocking the input;
  - the leads panel being hidden in public demo.
- The local app behaves as before when the new vars are unset.
- The deployed app answers from the sheet and shows no leads panel.

## Checks

- TDD: off (project default, not configured). Runner: `.venv/Scripts/python -m pytest -q` from `phone-store-assistant/`.

## Delivery

- Branch `feat/streamlit-cloud-deploy` from main 831f0df.
- Forecast is about 200 authored lines, under budget. Strategy: ask-on-risk.
- Last reviewed boundary for this branch: 831f0df.

## Progress

- Created 2026-12-02.
- D1 + D2 done: 150 passed (parent re-ran `.venv/Scripts/python -m pytest -q`). The user must add `GOOGLE_SERVICE_ACCOUNT_JSON`, `MAX_USER_MESSAGES` and `PUBLIC_DEMO` to `.env.example` (the hook blocks agent access).
- Review assess 831f0df..c5c7124: high risk, review due.

- The first assess ran with the feature doc untracked, so it failed closed as high risk. After committing the doc it reads medium, under budget (293 lines); after D3 it is 330 lines, still under budget. No review was due.
- D3 docs done in 5b59235:
  - README deploy section plus the three new config rows;
  - `.streamlit/secrets.toml.example`;
  - `**/.streamlit/secrets.toml` added to `.gitignore`.
- Verified with tomllib: a key JSON inside a TOML literal string (`'''`) parses, but a basic string (`"""`) breaks the JSON.
- Pending: the user deploys and confirms.

## Next step

Done. PR #2 merged, and the app is deployed at https://ai-integrations-jrt7hkss3gvmiumjwdgcua.streamlit.app/.

- It answers from the sheet, and the leads panel is hidden.
- The slow and hanging replies seen on Cloud were investigated and fixed separately (PRs #3 and #4). See `odd/tasks/phone-store-hardening.md`.
