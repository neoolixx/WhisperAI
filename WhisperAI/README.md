# WhisperAI

A Python background assistant for Windows 11. Select text and press a shortcut to stream an answer into a small notification on your active display. The floating input and settings appear only when requested or during first setup.

## Install and run

Use 64-bit Python 3.12 or newer on Windows 11. The tested interpreter is Python 3.14 x64. Start with a regular, non-administrator PowerShell terminal in VS Code. From the folder containing this README, run

```powershell
.\setup.bat
```

Setup creates `.venv`, installs the pinned dependencies, and opens first-time configuration using `pythonw.exe`. Internet access is required for the initial package download. Quit any existing instance from the tray before rerunning setup.

1. Choose **Ollama**, **OpenAI** or **Gemini**.
2. For Ollama, start the local server and choose an installed chat model. For a cloud provider, enter your API key or supply it through the environment, then click **Load models**. You can also type an exact model ID. Choose a model that supports text generation and streaming.
3. Check **Shortcuts** for conflicts. Enter combinations as text, such as `Ctrl+Alt+Enter`.
4. Click **Test and start**. A short test prompt goes to the chosen provider. A successful response saves your preferences and leaves WhisperAI in the system tray. Cancel exits first-time setup.
5. Highlight a question in an editor and press your selection shortcut. Find the teal sparkle under the taskbar's hidden icons if needed. Double-click the tray icon for settings or right-click for the menu.

### Start again

For development, run either command from the project directory.

```powershell
.\start.bat
# Or run the source directly
.\.venv\Scripts\python.exe .\main.py
```

In VS Code, choose `.venv\Scripts\python.exe` with **Python: Select Interpreter**, open `main.py`, and run the Python file.

For silent use, double-click `start_silent.vbs` or run one of these commands.

```powershell
wscript.exe .\start_silent.vbs
# Direct alternative when VBScript is disabled
Start-Process -WindowStyle Hidden -FilePath .\.venv\Scripts\pythonw.exe -ArgumentList 'main.py'
```

To open configuration on startup, quit the existing instance and run `.\start.bat --setup`. A second launch exits while WhisperAI is already running.

## Shortcuts

| Default | Action |
| --- | --- |
| Ctrl+Enter | Answer the selection in the foreground application |
| Ctrl+Shift+Enter | Answer the current clipboard text explicitly |
| Ctrl+Shift+Space | Open the question box. Enter sends, Shift+Enter inserts a new line |
| Esc | Dismiss the visible notification and cancel an active request |
| Ctrl+Shift+C | Copy the visible answer, including text outside the preview |

**On the tested PC**, Windows reported Ctrl+Enter in use and accepted Ctrl+Shift+Enter without delivering it during testing. The verified alternatives were **Ctrl+Alt+Enter** for selection and **Ctrl+Alt+V** for clipboard. Setup offers an available selection shortcut if the default is occupied. The clipboard alternative can be entered under **Shortcuts**. To restore defaults, release any conflicting bindings in other apps, then use **Restore defaults** and **Save**.

Windows handles the shortcuts with [RegisterHotKey](https://learn.microsoft.com/windows/win32/api/winuser/nf-winuser-registerhotkey). Key repetition is suppressed. Dismiss and Copy are registered only while the notification is visible. Global shortcuts pause during settings and question entry. A registered combination takes precedence over app-specific commands such as sending a message. Disable WhisperAI in the tray to release its shortcuts.

## Answers and preferences

- **Full Answer** is the default. Right-click the tray icon to switch to Quick Answer, Explain, Translate or Grammar. Set the translation language in **Settings → Preferences**.
- The notification follows the foreground display and system color scheme. It uses Windows acrylic where supported and respects the system animation preference.
- A short answer stays for 10 seconds by default. Change this to 3–120 seconds in Preferences. Long answers stay for at least three times the short duration. Hover to pause or pin to keep an answer visible until dismissal or replacement.
- **Expand** appears when needed. Scroll for the complete answer. Copy includes all text received so far, even when collapsed. Only one request runs at a time. Press Esc to cancel before asking another question.
- **AI provider** changes provider. For an unconfigured provider, choose a model and save settings first. Each provider remembers its model. Test the connection again after changing models or keys.
- **Start silently when I sign in** uses the current user's Windows Run key. Disable it before moving or deleting this folder. **Restart** relaunches with Python without a console. **Quit** releases shortcuts and stops the app.

## Smarter answers and web research

Choose **Web search** from the tray menu or **Settings → Preferences**. You can change it immediately.

| Setting | Behavior |
| --- | --- |
| Off | No search requests. This is the default for new profiles. |
| Auto | Research short factual questions and time-sensitive topics. Use the local calculator for standalone arithmetic. |
| Always | Look up short search phrases as well as questions, subject to the same exclusions. |

Online modes send search terms to DuckDuckGo and Bing. Time-sensitive searches also check Google News. They may fetch public HTTPS pages from up to four result hosts. The reader uses no browser cookies, account or JavaScript. Searches can expose parts of your question and your IP address. **Choose Off before using sensitive text.** Automatic filters skip common secret patterns, many personal questions, long selections, editing tasks and math problems, but cannot recognize every private detail. Web search is independent of the AI provider. Even Ollama can make external search requests through WhisperAI when online modes are enabled.

The popup displays numbered references and a source count. Select a reference to open it in your browser or the count to inspect the list. **Copy** includes the source URLs with a completed web answer. Optional saved history also includes these URLs. A source list shows materials provided to the model, which may include snippets or dated news headlines. It does not guarantee agreement or accuracy. If the search fails, time-sensitive questions show an error and other answers are marked **No web results**. Pages behind logins, blocked results and unsupported formats may be unavailable.

Models that advertise thinking support through Ollama use additional reasoning for difficult prompts in Full Answer and Explain modes. Quick Answer favors speed. The assistant can select a multiple-choice option and explain its choice. Pure arithmetic uses exact fractions without executing text as code. The first request after Ollama unloads the model may take longer.

Quick Answer preloads the selected local model in the background. Ollama can retain it for 20 minutes after use to avoid repeat startup delays. Quick web answers compare up to three ranked search snippets without waiting for additional page loads. Choose Full Answer for more context and deeper page reading.

## Providers

**Ollama** uses the [official Python client](https://github.com/ollama/ollama-python) and `http://127.0.0.1:11434`. The server and model run separately from WhisperAI. No paid API key is required. This upgrade was tested with [Qwen 3.5 4B](https://ollama.com/library/qwen3.5:4b) and [Ollama thinking mode](https://docs.ollama.com/capabilities/thinking). Install [Ollama for Windows](https://ollama.com/download/windows) if needed. Check available downloads in the [model library](https://ollama.com/library), choose a local text model that fits your computer, and run

```powershell
ollama list
# To add a model, enter a model ID from the library
$model = Read-Host 'Local Ollama model ID'
ollama pull $model
```

Start the Ollama app or run `ollama serve` if the server is stopped. Click **Load models** again. Installed models are sorted by size. WhisperAI checks metadata and rejects recognized [cloud models](https://docs.ollama.com/cloud). Use a trusted local Ollama installation. Windows clipboard history and other clipboard managers can retain copies independently.

**OpenAI** uses the [OpenAI Python SDK](https://github.com/openai/openai-python) and [Responses API](https://developers.openai.com/api/docs/quickstart) with streaming and `store=False`. The model list can include models for other tasks. Select a Responses-compatible text model.

**Gemini** uses the [Google Gen AI Python SDK](https://github.com/googleapis/python-genai) with asynchronous streaming. The model picker lists models supporting generateContent.

Cloud providers receive the requested text and mode instructions. Their own billing and data handling policies apply. Testing a connection sends a short test prompt and can incur charges. AI responses can contain errors.

## Privacy and storage

- Keys entered in settings are stored in Windows Credential Manager under `WhisperAI/OpenAI` and `WhisperAI/Gemini`. **Forget**, then **Save**, removes the saved key. Saved keys take priority over environment variables.
- Optional variables are `OPENAI_API_KEY`, `GEMINI_API_KEY` or `GOOGLE_API_KEY`. For local development, copy `.env.example` to `.env` and edit it. This optional file is plain text and ignored by Git. Prefer Credential Manager. System environment variables take precedence over the file. Restart after changing them.
- Settings live in `%LOCALAPPDATA%\WhisperAI\settings.json`. The application has no telemetry, screen capture, general keystroke recording or content logs. It retrieves text on the requested action.
- History starts off. If enabled, the last 20 completed answers are encrypted with Windows DPAPI for the current account in `answers.bin`. Questions are not stored separately. The Recent answers menu shows previews. **Clear history** or turning history off and saving deletes the file.
- Selection uses Windows UI Automation and refuses fields marked as passwords. Applications must expose accurate accessibility information. Selection capture never substitutes a stale clipboard value. In supported native edit controls a targeted copy is possible after checking the selection. The VS Code fallback verifies the editor and [selection metadata](https://github.com/microsoft/vscode/blob/main/src/vs/editor/browser/controller/editContext/clipboardUtils.ts) and rejects automatic whole-line copies. Both fallbacks preserve supported clipboard formats and decline unsupported ones. Avoid changing focus or copying other text during capture.
- If an app does not expose its selection, manually copy the intended text, check it, and use the clipboard shortcut. That shortcut explicitly submits the current clipboard text. Avoid sending secrets. Elevated apps and protected fields may be inaccessible.

## Troubleshooting and testing

If no answer arrives, check the tray's enabled state, any key conflicts, the active provider, and **Test connection**. For local errors check `ollama list`. For cloud errors check the model, credentials, network and quota. A failed or interrupted request can be retried. There is no automatic provider failover.

Run offline core tests with

```powershell
.\.venv\Scripts\python.exe -m unittest tests.test_core tests.test_research -v
```

The optional tests below open real windows, use synthetic shortcuts in test documents, temporarily replace and restore supported clipboard data, and create a disposable Credential Manager entry. The desktop suite uses isolated Qt text storage if the clipboard cannot be safely restored. Quit WhisperAI first. Use an idle Windows desktop with an ordinary text clipboard, and avoid typing or copying during the tests. The desktop suite needs an installed local chat model that can answer simple arithmetic. The app probes expect standard installation paths for Chrome, Edge and VS Code, plus Windows Notepad.

```powershell
$env:WHISPER_DESKTOP_TEST = '1'
$env:WHISPER_APP_TEST = '1'
$env:WHISPER_TEST_MODEL = Read-Host 'Installed Ollama model from ollama list'
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

See [DEVELOPMENT_STATUS.md](DEVELOPMENT_STATUS.md) for observed results and remaining test limits.
