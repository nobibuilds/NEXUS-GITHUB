# NEXUS Remote — phone app guide

Open the address you paired with (or the installed NEXUS app). The bottom bar
and the ☰ menu lead to ten pages. A page whose permission is switched off on
the PC says *Not allowed yet* — turn it on in the desktop NEXUS Remote page →
Permissions.

The top bar always shows the connection (green = live), the latency in
milliseconds, and how you're connected (local network or Tailscale).

## 1. Command Center

The reactor reflects NEXUS's state (online, listening, speaking, offline).
Below it: tiles for **Talk to NEXUS**, **Live desktop**, **Touchpad**, **Apps**,
**Files**, **Agents**, **System** and **Settings**; live CPU/RAM gauges; quick
**Control** and **Media** buttons (play/pause, next, volume); and **Recent**
activity.

## 2. AI conversations

* Type in *Message NEXUS…* and send. Replies stream in as they're written.
  Everything appears on the PC too, and desktop conversations appear here.
* **Hold to talk**: hold the mic button, speak, release. Choose where replies
  are spoken: **Phone voice** (on the phone), **NEXUS voice** (PC speakers) or
  **Silent** (text only).
* Let the current reply finish before pressing the microphone button again.
* **STOP** interrupts the current reply.
* The page opens with the recent conversation (from this session and NEXUS's
  saved history). **MEMORY** searches what NEXUS remembers about you.
* Research, reminders, app control and every other NEXUS tool work exactly as
  when you talk to it on the PC.

## 3. Remote desktop

Needs *Screen viewing* (and *Mouse & keyboard* to control).

* The live screen appears; a red banner on the PC says it is being viewed.
* **Pinch** to zoom, drag with two fingers to pan.
* The **👁 VIEW / ✋ CONTROL** button switches between just watching and
  controlling. In control mode: tap = left click, long-press = right click,
  double-tap = double click; the on-screen keyboard types into the PC.
* Toolbar: monitor (**Screen 1**, 2…), quality (**Low/Medium/High**), frame
  rate (4–24 fps) and ⛶ full screen. Within those limits the PC lowers
  quality and size by itself when your connection is slow.
* Latency, frame rate and data rate are shown live. Leaving the page stops
  capturing on the PC immediately.

## 4. Touchpad

Needs *Mouse & keyboard*.

* One finger: move. Tap: click. Two-finger tap: right click. Two fingers:
  scroll. Double-tap and hold, then move: drag.
* **LEFT / MIDDLE / RIGHT** buttons and a **Speed** (sensitivity) slider.
* **Keyboard**: *Type here — goes straight to the computer*; Ctrl/Alt/Shift/Win
  modifiers, Esc, Tab, arrows, ⌫, ⏎, Home, End, PGUP/PGDN, DEL, PRTSC.
* **Shortcuts**: Copy, Paste, Cut, Undo, Select all, Save, Switch app,
  Desktop, Task Mgr, Close win, New tab, Close tab, Find, Explorer, Snip, Lock.
* **Function & media keys**: F1–F12, previous/play-pause/next, volume
  down/up/mute.
* When you leave the page, lose connection, or stop touching for 20 seconds,
  every held key and button is released on the PC.

## 5. Applications

* **Running applications** and **Open windows**: switch to, minimise,
  maximise or close them.
* **Launch**: search installed apps and start one. NEXUS checks the app
  actually opened before saying so.
* **Website**: open a site in the PC's browser.
* **Programming projects**: open a project folder in VS Code (or Explorer).
* **Routines & workflows**: run your NEXUS routines.
* **Media, volume, brightness**: play/pause, next/previous, volume and
  brightness sliders (values are read back from the PC).

## 6. Files

Needs *File access* (and *File transfers & changes* for uploads and edits).

* Browse the allowed folders, search the current folder, see sizes and dates.
* Tap a file: **Open on the computer**, **Download to this phone**,
  **Rename**, **Copy to…**, **Move to…**, **Move to Recycle Bin**.
  Moves and deletes ask you to confirm.
* **Upload** sends files from the phone into the current folder (never
  overwrites; programs and scripts are refused).
* **Transfers** shows progress and lets you cancel.

## 7. AI agents

* **New task**: describe a job ("Research solid-state batteries and prepare a
  report on my desktop"), pick an agent or *Choose automatically*, and
  **START**. It runs on the PC in the background,
  even if you close the app or lose signal.
* Each task shows *Queued*, *Running*, *Completed* or *Failed / cancelled*,
  with live progress. **PAUSE / RESUME / FINISH NOW / CANCEL** control it.
* Open a task to see its **History** (step-by-step events) and **Generated
  files**, which you can download to the phone.

## 8. System monitor

Live CPU (with cores, frequency and temperature when the PC reports it), RAM,
GPU and VRAM (NVIDIA), disks, network speed, battery or *Mains power*, uptime
and **Top processes**. Values the PC can't measure are shown as unavailable —
never made up. Health **Alerts** appear when something runs hot or full.

## 9. Notifications

Everything NEXUS reported to the phone: tasks finished, reminders, errors,
health warnings, downloads, research, connection changes. **What to notify**
switches each category on or off. Tap **ALLOW** to let the phone show system
notifications (needs the installed app over private HTTPS on most phones).

## 10. Settings

* **This phone**: name, how it's connected (local network or Tailscale).
* **Voice**: where NEXUS replies are spoken (NEXUS voice, Phone voice, Silent).
* **Permissions (set on the computer)**: what this phone may do. Only the PC
  can change these.
* **Clipboard** (needs *Clipboard* permission): **SEND TO PC**, **GET FROM
  PC**, or *Auto-sync PC → phone while open*. Passwords, codes and keys are
  never synced.
* **Power**: Lock, Sign out, Sleep, Hibernate, Restart, Shut down (restart and
  shut down wait 15 seconds and can be cancelled). The disruptive ones ask for
  confirmation. Also shows the PC's network adapter address for Wake-on-LAN.
* **Sign out of this session**, or **Forget this computer** (deletes this
  phone's key; you'd need to pair again).

The emergency **DISCONNECT ALL** for every phone is on the PC (banner and
NEXUS Remote page).
