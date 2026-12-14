# WhisperAI development status

Tested on Windows 11 x64 with Python 3.14 and a local Ollama server. WhisperAI was relaunched from source with Qwen 3.5 4B, Auto search and the existing shortcuts. The tray, single-instance lock and registration of Ctrl+Alt+Enter were verified. No sign-in setting changed.

## Implementation

- `main.py` connects request handling, cancellation, preferences and the tray.
- `src/core` contains Windows hotkeys, selection, clipboard checks, configuration, credentials, DPAPI history and startup management.
- `src/ai` contains the provider interface, modes, model discovery and official streaming SDK clients.
- `src/ai/answer.py` routes questions to bounded arithmetic, model reasoning or research. `research.py` filters queries, and `web.py` ranks results and reads public text.
- `src/ui` contains the notification, settings, input, theme and tray. The icon is in `src/assets`.
- `tests` contains offline unit tests and opt-in Windows integration tests. See the README for commands.

## Verification

Speed update: Quick Answer enabled with Auto search. The same warm Webb query improved from 2.25 s to 0.78 s for first output and from 2.57 s to 1.06 s total in a single comparison. Actual latency varies. All 27 core and research tests passed after the change, including slow search cancellation and exact arithmetic with word operators.

32 core, research and desktop tests passed for this update. The source controls also passed at 150% Qt scaling. The system clipboard contained an unsupported format, so desktop copy assertions used isolated Qt text storage. Earlier Windows tests verified selection in Chrome, Edge, Notepad and VS Code and restoration of a supported text clipboard.

Live tests used Qwen 3.5 4B with public questions in English and Spanish, a multiple-choice problem, a reasoning puzzle and current events. The complete controller produced a [notification with sources](notification.png). Desktop checks covered setup, streaming, selection, typed questions, protected fields, unavailable-model recovery, both themes, encrypted history, credentials and tray controls. A post-request test process used about 134 MiB and recorded no measurable CPU time over three idle seconds. This short observation excludes Ollama and model memory.

## Remaining checks

- Windows reported Ctrl+Enter occupied. Ctrl+Shift+Enter registered but produced no event in synthetic input tests. Use Ctrl+Alt+Enter and Ctrl+Alt+V on this machine, or free and retest the defaults.
- OpenAI and Gemini clients were constructed and closed offline. Live authenticated requests, actual provider rate limits and invalid-key responses require appropriate cloud accounts. Test each connection in Settings.
- Only one physical display was available. Multiple display positions were simulated. Verify mixed-DPI transitions on two monitors. Both themes were rendered without changing the system theme.
- Sign-in launch was not enabled or tested across a Windows login. Test it by enabling the preference and signing in again.
