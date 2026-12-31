# Guts Assistant

Guts is a Windows desktop assistant with a local Flask and Socket.IO interface. You can type commands or use voice input. Try "calculate 12 times 8" before enabling desktop actions.

## Setup

Use a Windows Python environment that supports the packages in requirements.txt. From the project root, run these PowerShell commands.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

For model-backed requests, set GEMINI_API_KEY, GROQ_API_KEY or OPENAI_API_KEY in a private .env file in the project root. Check config.py for model overrides and optional news and weather keys. The local command router can handle supported commands without an LLM key.

Run `python scripts/get_wake_model.py` with the virtual environment active if you want the offline Vosk wake model. Start the web app with `.\.venv\Scripts\python.exe app.py` and open http://127.0.0.1:5000 using the default settings.

## How commands work

- modules/intent_router.py handles common commands, pending confirmations and follow-up requests. More complex requests can use the bounded tool-calling loop in core/llm.py.
- core/tools.py defines tool arguments and confirmation rules. Desktop workflows can affect active windows, type text and interact with other applications. Check the destination and requested action before approving.
- modules/journal.py stores conversation data locally in SQLite. modules/memory.py ranks relevant earlier turns and saved facts with BM25 and keeps work checkpoints. Retrieved text can be included in model prompts.

Keep the server on loopback. Voice, model, search and content services may receive audio, prompts or other context. Keep local profiles, settings, generated documents and conversation data private.

## Tests

Install requirements-dev.txt in the virtual environment and run `python -m pytest` for Python tests. The suite covers routing, tool approvals, conversation continuity, speech handling and desktop workflows. Run `node --test tests/test_ui.js` for the simulated browser tests.
