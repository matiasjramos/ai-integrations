# AI Integrations

Small, production-minded projects that connect LLMs to real business tools. Each project lives in its own folder with its own README, setup and tests.

## Projects

| Project                                         | What it does                                                                                                               | Stack                                                                        | Status                                                                            |
| ----------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------- | --------------------------------------------------------------------------------- |
| [phone-store-assistant](phone-store-assistant/) | Store chat assistant: answers from a live catalog, detects buying intent, saves the lead and notifies a seller on Telegram | Python, Gemini / Claude tool use, Google Sheets, SQLite, Telegram, Streamlit | Done ([live demo](https://ai-integrations-jrt7hkss3gvmiumjwdgcua.streamlit.app/)) |

## Principles shared by every project

- **Ports and adapters**: the LLM provider, data sources and notifiers sit behind interfaces, so each one can be swapped or faked in tests.
- **The model never gets the last word**: every tool argument is validated in code, and answers come from tool data, not model memory.
- **Graceful degradation**: when an integration fails, the app falls back or reports it clearly instead of crashing.
- **Tests without network**: unit tests use fake clients; behavior against the real model is measured with evals.
- **Free to run**: Gemini's free tier is the default provider.
- **Secrets stay out of the repo**: keys live in `.env` files and service-account JSONs, both gitignored.

## Repository layout

- `<project>/`: source, tests, README and `.env.example` for each project.
- `odd/tasks/`: feature notes (scope, task checklist, verification evidence) written while building each project.

All data in this repository is fake.
