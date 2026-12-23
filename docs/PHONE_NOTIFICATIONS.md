# Screen reading and Urdu replies

WhatsApp and SMS support was removed on 23 December 2026.

## A. "What's this error?" / "Summarize this page"

Say it while the window is on screen, in English, Urdu or Roman Urdu:

- "What's this error?", "How do I fix this error?", "Explain this code"
- "Summarize this page", "Translate this paragraph", "What does this message mean?"
- "Yeh error kya hai?", "Is page ka khulasa batao", "Screen pe kya likha hai?"

What happens:

1. `screen_process` takes a picture of **the window you are working in**, not the whole desk. If NEXUS itself is in front, it uses the window behind NEXUS. The picture is sharper than before: up to 1920×1200 instead of 1280×720.
2. It also reads that window's **exact text** from Windows (the accessibility tree that screen readers use). If the window exposes no text, it uses OCR when an OCR engine is installed. The model therefore quotes the real error message instead of guessing at blurry pixels.
3. NEXUS answers from the screen first. It searches the web only afterwards, for example to look up a fix for the exact error text.

Screen sharing must be switched on in the dashboard, as before. Say "look at my whole screen" to get the full monitor (`focus='full'`).

## B. Urdu voice replies

- **Gemini Live (the default):** Gemini's native-audio voice speaks Urdu. NEXUS now tells it that you speak Urdu and Roman Urdu. Urdu speech that the transcriber writes as Hindi is answered in Urdu, using Pakistani Urdu words. Speak English again and it switches back.
- **Typed or phone messages in Roman Urdu** ("kya haal hai") get a note telling the model to reply in Urdu.
- **Local pipeline (Whisper + local LLM + Piper/system voice):** Urdu replies are written in Urdu script. NEXUS sends them to an Urdu-capable voice, because Piper has no Urdu voice and the usual Windows voices cannot read Urdu:
  1. ElevenLabs `eleven_v3`, if ElevenLabs is your pipeline voice (it uses the same key and voice).
  2. Otherwise Microsoft's neural Urdu voice `ur-PK-AsadNeural` (male) through `edge-tts`. It is free and needs no key, **but it is online**: the reply text goes to Microsoft's speech service. This is the same service as Edge's Read Aloud, and it is not an official API.
  3. If neither works, NEXUS says it has no Urdu voice and the text stays on screen.

Settings are in `plugin_config.urdu_voice` in `config/api_keys.json`. Change them through NEXUS, never by editing the file by hand:
`enabled`, `treat_hindi_as_urdu`, `edge_voice` (`ur-PK-AsadNeural` or `ur-PK-UzmaNeural`), `edge_rate` (for example `"-10%"`) and `engines`.
