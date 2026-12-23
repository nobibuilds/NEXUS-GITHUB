# NEXUS | Programming for AI demo

**Start with Calculator and Notepad.** These examples show how NEXUS finds a control, performs an action and checks the result. Use the research presentation as the finale if the network is stable.

## Before presenting

- Start `NEXUS_RUN.bat` once. Allow a minute. On this configured laptop the launcher finished in **14.6 s** and the Windows command center responded. A second launch found the same instance. First-time setup can take longer.
- Wait for the chat input to become available. Keep Voice Lock on. Use typed commands if the room is noisy. Keep notifications and private windows off the projector.
- Keep Calculator in Standard mode. Let each step finish before switching windows. The timings below cover command dispatch through verification. They exclude speech recognition and narration.

## Live sequence

Type each line separately, in order. Both Windows runs passed all nine commands without a confirmation request. Timings are the range of the two runs, rounded to seconds.

| Command | What to point out | Time |
|---|---|---:|
| `Highlight Calculator's number 7 button without clicking it.` | The overlay matches 7 and the display stays unchanged. | 0.73–1.85 s |
| `Use Calculator to multiply 847 by 329 and verify the displayed result is 278663.` | Windows accessibility reads the answer back as **278663**. | 0.33–1.86 s |
| `Navigate to about:blank` | Chrome opens a blank page and NEXUS checks the URL and page structure. | 2.62–2.80 s |
| `Open Chrome Settings` | Chrome shows its settings page. No settings change. | 0.63–0.64 s |
| `Focus Calculator then list windows then check cpu` | Calculator comes forward, then the window list and CPU reading appear in the results. | 0.30–0.32 s |
| `Calculator kholo` | The existing Calculator comes to the foreground. | 0.03–0.04 s |
| `minimize it` | Calculator minimizes. | 0.35–0.42 s |
| `اسے restore کرو` | The same window returns. | 0.35–0.38 s |
| `Open Notepad, type "NEXUS Operator is working" and save it as a new disposable text file.` | Show the saved note. NEXUS checks both the window and file text. | 0.25–0.36 s |

The test harness used the typed command handler, real Windows applications, an isolated Chrome profile and temporary output folders. A separate test opened Character Map from scratch. The Calculator command above measured reuse. If projecting, skip the window list when other window titles are private.

## Optional online finale

With Hyperdrive enabled, working internet, configured providers and desktop PowerPoint, submit this as a single command.

> Research the latest developments in artificial intelligence, create a professional seven-slide PowerPoint presentation with verified sources, generate a Word document containing detailed presentation notes, organize both files in a new folder on my desktop and open the completed presentation. Continue working in the background while remaining available for conversation.

**Measured runs took 25.0 s and 12.5 s.** Both opened seven slides in PowerPoint. The test reopened both files, checked that five slide notes and source links matched Word, and verified the PowerPoint window. It redirected the Desktop to a test folder. The second run recorded zero AI calls. Allow extra time for a fresh topic. Link and text checks cannot establish the accuracy of every claim.

If the network fails, show the **previously generated** [slides](Demo%20fallback/AI%20research.pptx) and [notes](Demo%20fallback/Speaker%20notes.docx) from this laptop. These examples stay outside the source ZIP. If chat is offline, use the saved files. Never present an unfinished job as complete.

## What testing established

- **Omnivision** read a disposable Windows form in 1.16 s on the successful run. The overlay matched its 140 × 38 pixel target exactly. Moving the window invalidated the target. Excel read-back confirmed both table rows. An earlier run stopped on lost focus. Keep the target visible and retry once after restoring focus.
- **Voice** now takes turns. Wait for LISTENING between questions. Press Esc to stop speaking. The live service answered two synthetic spoken arithmetic questions correctly. Typed commands remain the fallback in a noisy room.
- **Owner Voice Lock** accepted all 12 retained enrollment samples and rejected a synthetic voice. A live owner trial remains unverified.
- **Recovery** was exercised with simulated recognition failures, output failures and delayed research. Public search required one retry after a DNS failure.
- [Current test results and limitations](TEST_REPORT.md)
