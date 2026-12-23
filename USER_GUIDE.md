# NEXUS 2.0 user guide

## Start

Use NEXUS_RUN.bat at the project root. The launcher prepares the Python environment on first use. Keep the existing workspace to retain your settings and profiles. A clean archive intentionally contains no credentials, voice profiles or task history.

## Give an objective

Type in the desktop composer, use the Operator page or speak through Owner Voice Lock. Desktop text can run supported local commands while the conversational provider is offline.

| Example | Expected behavior |
| --- | --- |
| What is 83 times 42? | Calculate locally without a search |
| Use Calculator to multiply 83 by 42 | Read the expression and result in Windows Calculator |
| Highlight the number 7 button without clicking it | Show a temporary outline on Calculator |
| Calculator kholo | Open or focus Calculator |
| Minimize it | Use the most recent verified application step |
| اسے restore کرو | Restore that application |
| Open Notepad, type "Field notes" and save it as Notes.txt on my desktop | Verify the saved text and editor |
| Extract this table to Readings.xlsx | Reconstruct an aligned grid and verify the saved cells |
| Research solar energy and create a presentation | Run a background research task with a required PowerPoint export |

## Manage missions

Use Operator to see the current objective, verified steps, remaining plan and any recovery attempts. **Prioritize** raises queue priority without interrupting a running task. **Pause**, **Resume**, **Redirect**, **Replan** and **Cancel** act on the selected mission. Emergency stop invalidates desktop automation until re-enabled.

Ask “How much is left?”, “Pause that task”, “Continue the previous task” or “Cancel the research but continue the other task”. A single task must be identifiable. Progress is based on completed steps. A research round budget does not predict time remaining.

After restarting, “Continue” can recover remaining metrics or window-list probes. NEXUS preserves other interrupted checkpoints and does not silently replay input or writes.

## Reuse a workflow

Select a completed local mission and choose **Use verified steps**. Review the steps, enter a name and choose **Save**. Say or type “Run routine health” for a routine named health. **Load** lets you edit the steps. **Forget** removes the named routine. The recorder stores only supported verified window actions and metrics. It does not record keystrokes.

## Screen and phone

Open Omnivision for a one-shot view. Live capture and suggestions are optional. Set application exclusions and quiet hours before enabling a session. Only use image analysis when you intend to share the reviewed preview with the configured vision service. Pause to stop live capture.

NEXUS Remote keeps its existing pairing and permission settings. The phone's AI Agents page shows allowed missions and report downloads. Desktop-only Operator details stay private. Tailscale and Wi-Fi settings are unchanged.

## Verification and recovery

A queued mission is still in progress. Check the final status and evidence before relying on the result. A persistent dialog, changed target, unavailable provider or unreadable surface can stop an operation. NEXUS avoids replaying uncertain input. See KNOWN_LIMITATIONS.md and TEST_REPORT.md for tested boundaries.
