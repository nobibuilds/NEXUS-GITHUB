# NEXUS Remote — security model

NEXUS Remote can see your screen and type on your PC, so it is built to be
safe by default and visible at all times. This page explains every layer.

## Off by default

`plugin_config.nexus_remote.enabled` is `false` on a fresh install. No port is
opened until you tick **Enable remote access** on the desktop page. Unticking
it, or closing NEXUS, stops the server and ends every session.

## Who can reach the server at all

1. **Network allow-list** (checked on every request and WebSocket before any
   route runs): loopback, private LAN ranges (10/8, 172.16/12, 192.168/16,
   IPv6 ULA and link-local) and Tailscale (100.64.0.0/10, fd7a:115c:a1e0::/48).
   Anything else gets HTTP 403 and is written to the history.
2. **No port forwarding.** Away from home, NEXUS Remote is reached through
   Tailscale, an encrypted private network between your own devices. NEXUS
   never enables Tailscale Funnel (public exposure).
3. **TLS everywhere.** On the LAN the server uses its own certificate
   (P-256, generated per PC, stored in `config/remote/`). The desktop page shows
   its SHA-256 fingerprint so you can compare it with what the phone shows the
   first time. Through Tailscale Serve the phone gets a real, browser-trusted
   certificate for `https://<pc>.<tailnet>.ts.net`.

## Pairing a phone

1. On the PC you press **PAIR NEW DEVICE**. NEXUS shows a QR code and an
   8-character code (no look-alike characters). It is **single-use** and
   expires in **5 minutes**; creating a new one retires the old one.
2. The phone opens the link. The code travels in the URL *fragment*
   (`#pair=…`), which browsers never send to servers or put in logs.
3. The phone creates a **P-256 signing key with WebCrypto**, marked
   non-extractable, kept in the browser's IndexedDB. Only the **public** key is
   sent to the PC.
4. **You approve or deny the phone on the PC.** Nothing is trusted until you
   press Approve. At most 4 requests can be pending.
5. The PC stores the device name and public key in
   `config/remote/devices.json` (max 16 devices). No password or secret is
   stored on the PC.

There is **no password**, hardcoded or otherwise, and no endpoint that does
anything useful without a session, except `/api/info` (name and version),
pairing and the sign-in challenge.

## Signing in (sessions)

* The phone asks for a one-time challenge (valid 60 s) and signs
  `NEXUS-REMOTE-AUTH|v1|<device id>|<nonce>` with its private key. The PC checks
  the signature against the stored public key.
* The PC returns a random session token. It exists **only in memory**, is
  stored as a SHA-256 hash, expires after **12 hours** absolute and **45
  minutes** idle (both adjustable), and dies when NEXUS closes.
* A stolen token alone cannot be replayed: every state-changing request must
  carry a unique `X-Nexus-Nonce` and an `X-Nexus-Time` within ±2 minutes, and
  every WebSocket message has a strictly increasing sequence number.

## Brute force and flooding

* Wrong pairing codes and failed signatures are counted per address: after 6
  failures the address is locked out for 10 minutes.
* Token-bucket rate limits per session for API calls, audio and input.
* Request bodies are size-limited; uploads have a configurable limit (2 GB by
  default) and are streamed to disk, never held in memory.

## Permissions

A central permission manager decides every action. You switch capabilities
on the desktop page (Permissions tab); a change applies immediately, and
switching off screen, input or clipboard stops them at once.

| Capability | Default |
|---|---|
| AI conversations, system monitoring, apps, agents, notifications | on |
| Screen viewing, mouse & keyboard, file access, file transfers, power, clipboard | **off** |

## Confirmations

Disruptive operations need a second step: the server answers HTTP 428 with a
confirmation id bound to *this* session and *this exact* request; the phone
shows what will happen and must send it back within 90 seconds. This covers
sleep, hibernate, sign out, restart, shut down, delete and move. Routine actions
(open an app, play/pause, volume) run straight away.

## Files

* Only the folders you list (default: Desktop, Documents, Downloads, Pictures,
  Music, Videos). Paths are resolved and must stay inside a root; `..`, drive
  letters, alternate data streams, reserved characters and symlinks that lead
  outside are refused.
* Hidden: credential folders and files (`.ssh`, `.aws`, `.gnupg`, keys,
  `.env`, AppData (browser profiles live there), password databases…) and NEXUS's own config,
  memory, logs and remote folders.
* Executables and scripts can't be opened, uploaded or created by renaming.
  Uploads never overwrite, are written to a temporary `.nexus-part` file first,
  and are marked as downloaded from the internet (Mark of the Web) so Windows
  treats them with care.
* Delete moves to the Recycle Bin. Downloads use single-use tickets that expire
  after 60 seconds.

## Input and screen

* Held keys and mouse buttons are tracked. They are all released when the
  phone disconnects, leaves the touchpad, goes quiet for 20 seconds, or input
  permission is switched off — no stuck Ctrl or mouse button.
* Ctrl+Alt+Del can't be sent; the secure desktop, the lock screen and UAC
  prompts are out of reach by design (Windows does not let normal programs
  type into them).
* NEXUS's own input lock is respected.

## Clipboard

Opt-in. Text that looks like a password, one-time code, private key, API key,
token or card number is never sent, and anything copied from a password
manager that marks its clipboard data as excluded is skipped.

## Visibility and the emergency stop

* While any phone is connected, an always-on-top banner shows it on the PC.
  While your screen is viewed it turns **red** and says so.
* **STOP SCREEN VIEW** ends viewing for every phone. **DISCONNECT ALL**
  (on the banner and the desktop page) ends every session at once.
* Devices can be revoked one by one; their sessions end immediately and their
  key stops working.
* The History tab keeps the last 500 events: pairing, approvals, sign-ins,
  failures, refused addresses, screen viewing, power actions, revocations.

## Web app hardening

Strict Content-Security-Policy (no inline scripts, no third-party content),
`X-Frame-Options: DENY`, `nosniff`, no-referrer, the WebSocket checks the
`Origin` header, and the phone app only ever inserts text with `textContent`
(no HTML injection). The service worker never caches API responses.

## What is stored where

| Where | What | Secret? |
|---|---|---|
| `config/api_keys.json` → `plugin_config.nexus_remote` | Your choices (enabled, port, permissions, folders, notification types) | no |
| `config/remote/devices.json` | Device names, public keys, last seen | no (public keys) |
| `config/remote/history.json` | Audit history | personal |
| `config/remote/certs/remote.crt`, `remote.key` | This PC's TLS certificate and private key | **yes** — never share |
| Phone browser (IndexedDB) | The phone's private key (non-extractable) | yes |
| Memory only | Session tokens, pairing codes, challenges | yes |

`config/remote/` is in `.gitignore` and is never included in NEXUS_FINAL.zip.

## Reporting a problem

If you think something is exposed that shouldn't be, press **DISCONNECT ALL**,
switch remote access off, and check the History tab.
