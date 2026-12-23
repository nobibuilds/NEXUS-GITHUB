# NEXUS 1.0.2 · classroom demonstration

Allow 6–8 minutes plus setup. Launch the 1.0.2 build. The **Demo** button in the title bar or **Ctrl+Shift+D** opens a menu of live controls. Widen the window if the button is hidden. Escape closes the menu. Each choice navigates to a native view or toggles the floating assistant. No command, permission, sample answer or completion record is generated.

## Before presenting

Use a demonstration account and a non-sensitive desktop. Close personal tabs and notifications. Bring a permitted photo of an upright person. Finish first-run setup off the projector. Configure a working voice provider and its audio devices, check independent Gemini access for visual analysis and agent calls, and test quota. Check Windows speech recognition and microphone permissions. Enable wake mode only when ready. Avoid showing keys. Allow motion in Settings for the startup demonstration.

The release check used Windows speech synthesis for the wake phrase and launched Character Map through the tool directly. The live conversation, human microphone and model-directed desktop sequence still need a rehearsal with your provider.

If offline, use steps 1, 6 (local image), 7, 9, 10 and 11. The activity log can show real errors. Skip anything that lacks its prerequisites. Never present a test fixture or a previous result as a live AI response.

| Step | Presenter action | Evidence to show |
|---|---|---|
| 1 · Startup | Launch NEXUS from a stopped state. | Splash, reactor entrance, then actual connection state. Offline is a valid state. |
| 2 · Voice | In Settings check the provider and wake mode. Unmute with F4 if muted. Say “Hey Nexus” once. | Listening state and activity event. If wake fails, identify that failure before switching to typed input. |
| 3 · Dialogue | Choose Talk or request a desktop action. Ask “Explain overfitting in one sentence.” Then ask “Give an example from screening email.” | Inspect relevance and continuity. Try Escape during a long answer. |
| 4 · Desktop | With Character Map closed, request “Open charmap.exe.” Then request “Minimize Character Map.” Approve only the intended target. | Observe both Windows transitions and expand tool details. If Windows refuses focus, show the failure and stop that step. |
| 5 · Screen | Return to Command Center, enable Share screen, choose **Share a screen or camera frame**, click **Capture in 3s** and switch to a harmless document with a unique heading. Review the capture before Analyze with Gemini. | Compare the returned heading with the document. Revoke sharing. Skip cloud analysis without permission. |
| 6 · Computer vision | Choose **Open an image · detect people**, click **Open image**, select the prepared photo, select Detect people locally. Optionally enable camera access in settings, preview and then stop. | Show actual candidate count and coordinates. Explain any missed detections. Camera access alone does not grant sharing. |
| 7 · Memory | Choose Save and recall a note. New → record name “Course demo” → enter a short fact → Save. Search for it. Exit normally, relaunch and search again. | Show the saved text surviving restart. Remove the demonstration note afterwards. |
| 8 · Agent | Choose Run an agent task. Select General assistant, enter “Draft three review questions about decision trees” and Queue task. | Inspect task events, terminal status and actual output. Review correctness. A queued task is not a completed answer. |
| 9 · Scheduling | Choose Schedule a reminder → New item. Set a reminder two minutes ahead with the displayed local date and time, then Save item. Hide to tray during the wait. | Observe the notification and inspect the task after restoring. Windows may silence banners. NEXUS must remain running. |
| 10 · Monitoring | Choose Inspect system readings. Allow several refreshes and compare CPU and memory with Task Manager. | Values change across intervals. Unavailable sensors stay labeled. Different sampling intervals can give different percentages. |
| 11 · Floating mode | Choose Toggle floating assistant. Move the compact window. Use its overlay control to restore. | Demonstrate always-on-top behavior and restored workspace. |

End with the microphone muted, camera stopped, sharing off and demonstration reminders removed. Use **Stop actions** or Ctrl+Alt+Pause where registered to stop desktop automation. Escape interrupts speech. These controls have different scopes.
