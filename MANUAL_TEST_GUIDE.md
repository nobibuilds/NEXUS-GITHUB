# Windows regression guide

## Voice turns

1. Run python -m unittest tools.test_voice_turns tools.test_voice_playback tools.test_conversation tools.test_voicelock in the project environment.
2. Start NEXUS and wait for LISTENING. Make two short requests in succession, waiting for the indicator between them.
3. Check that speech during playback never starts a command. Press Esc during a long answer and confirm the next reply plays once.
4. Mute the microphone and check that the wake word cannot open it. Restore the previous setting.
5. Check push-to-talk, default device recovery and the listening indicator after an unavailable provider.
6. Start a background mission. Confirm progress keeps changing during voice turns and that Stop speaking leaves the mission running.


## F. Launchers

21. **First launch.** In a fresh extracted folder, double-click `NEXUS_RUN.bat`. Expected: Python is found, `.venv-nexus` is created, the dependencies install, the NEXUS window opens and the black window closes.
22. **Second launch.** Close NEXUS and double-click it again. Expected: NEXUS opens within a few seconds, with no pip output.
23. **Duplicate.** While NEXUS is open, double-click `NEXUS_RUN.bat`. Expected: an "already running" popup, and no second window.
24. **Spaces in the path.** Run steps 21 and 22 from a folder whose name contains spaces, such as `D:\NEXUS project`.
25. **Diagnostics.** Check launcher tests and device enumeration with NEXUS_REPAIR.bat and NEXUS_DEBUG.bat.
26. **Settings kept.** After the update, your provider and voice settings and your memory are still there.

## G. NEXUS Voice Lock (needs you and, for some steps, a second person)

Open **Setup → 🛡 VOICE LOCK**. Watch the *Live match score* and *Diagnostics* while you test.

1. **First start**: the guide offers enrollment. Enroll (12 sentences). Each recording shows ✓ or the reason it was refused. The finish page shows thresholds and "Recognised as you" when you test.
2. **Restart NEXUS**: the page says ACTIVE with your profile date, without asking you to enroll again.
3. **You activate NEXUS**: say "Hey Nexus, what time is it?" It answers, with about a 1.2–1.5 s pause before it starts listening to you.
4. **Someone else says "Hey Nexus"** (wake word on): it stays asleep, and the log says the voice is not yours.
5. **Someone else says "Open Notepad"**: nothing opens and NEXUS does not answer.
6. During a reply, neither the owner nor anyone else can issue spoken commands.
8. **You both talk at the same time**: usually ignored. Note what happens.
9. **TV/YouTube with speech, at normal volume**: NEXUS ignores it. With the TV still on, speak normally: NEXUS should still accept you.
10. **Laptop speakers, no headphones**: NEXUS never interrupts itself.
11. **Play a phone recording of yourself** at the PC: note whether it is accepted (BALANCED/STRICT often accept this; MAXIMUM usually rejects). Replay a command NEXUS just accepted: it is rejected.
12. **English, Urdu, mixed**: speak 3 commands in each. Note any rejections.
13. **Another microphone** (headset or webcam): choose it on the page and test. If you are rejected, use *Improve profile* with that microphone.
14. **NEXUS Remote voice**: on your phone, your voice works. Another person speaking into your phone gets "voice was not recognised".
15. **Model unavailable**: close NEXUS, rename `models\voicelock\wespeaker_en_voxceleb_resnet34_LM.onnx`, and disconnect from the internet. Start NEXUS: voice commands are disabled (page shows ✗) and typed commands work. Rename the file back.
16. **Weakening**: switch Owner-Only Mode off. Windows Hello or the PIN is required, and *Cancel* leaves it on.
17. **Measure your own accuracy**: `tools\voicelock_eval.py` (see docs/VOICE_LOCK.md) with your recordings and a family member's.

## H. Screen reading and Urdu replies (2026-12-16)

1. **Error on screen.** Run a Python script with an error in a terminal, click on NEXUS and ask "what's this error?". The log shows `Reading '<terminal title>'`, and the answer quotes the error exactly without searching the web first.
2. **Page summary.** Open a long article in the browser and say "is page ka khulasa batao". You get an Urdu summary of that page.
3. **Urdu (Gemini Live).** Say "aaj ka mausam kaisa hai?". The answer is spoken in Urdu. Then ask in English: the answer is in English.
4. **Urdu (local pipeline).** Switch to the local pipeline and ask the same. The log/timing names `edge/ur-PK-AsadNeural` (or `elevenlabs/eleven_v3`), and you hear Urdu.
