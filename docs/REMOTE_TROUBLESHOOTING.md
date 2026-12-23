# NEXUS Remote — troubleshooting

Start with the desktop page (**Setup** drawer → **📱 NEXUS REMOTE**): the
status line, the addresses and the **History** tab usually say what's wrong.
Log output goes to `logs\nexus-stdout.log` (lines starting `[Remote]`).
For full output start NEXUS with `NEXUS_DEBUG.bat`.

## The desktop page says NOT RUNNING

| Message | Fix |
|---|---|
| `port 8765 is already in use` | Another program uses the port. Change *Port* on *Folders & options* (e.g. 8766), switch remote access off and on, and pair again. |
| `missing dependency (…); run NEXUS_REPAIR.bat` | Run `NEXUS_REPAIR.bat` (reinstalls requirements). |
| Certificate error | Delete the folder `config\remote\certs` and switch remote access off and on. The fingerprint changes; phones show the certificate warning once more. |

## The phone can't open the page

1. **Same network?** Phone on the same Wi-Fi as the PC (not mobile data, not a
   guest network). Guest networks and some mesh/"AP isolation" settings stop
   devices from seeing each other.
2. **Windows network type** must be *Private* (Settings → Network & internet →
   your network). On *Public*, Windows blocks incoming connections.
3. **Firewall**: when you enabled remote access, Windows asked (UAC) to allow
   NEXUS; if you said No, switch remote access off and on to be asked again,
   or allow `python.exe`/`pythonw.exe` from `.venv-nexus\Scripts` in Windows
   Defender Firewall → *Allow an app*. Third-party antivirus firewalls need the
   same exception.
4. **Right address**: use exactly the `https://…:8765` address on the desktop
   page. `http://` won't work.
5. **VPN on the PC** (other than Tailscale) can hide the LAN; the address shown
   may be the VPN's. Disconnect it or use Tailscale.
6. Still nothing: from the PC, open `https://127.0.0.1:8765` in a browser. If
   that works, the problem is the network or firewall, not NEXUS.

## "Your connection is not private" on the phone

Expected on the LAN address the first time: NEXUS uses its own certificate.
Compare the fingerprint and continue (see [REMOTE_SETUP_LOCAL.md](REMOTE_SETUP_LOCAL.md)).
To avoid it completely, use private HTTPS through Tailscale
([REMOTE_SETUP_INTERNET.md](REMOTE_SETUP_INTERNET.md)).

The warning appears again after the PC's address changes (new router, new IP):
NEXUS makes a new certificate that includes the new address.

## Pairing problems

| Phone says | Fix |
|---|---|
| *wrong or expired code* | Codes last 5 minutes and work once. Press PAIR NEW DEVICE again. |
| *too many failed attempts — wait N s* | After 6 wrong tries the address is locked for 10 minutes. Wait, then use a fresh code. |
| *The computer denied this phone* | Someone pressed Deny on the PC. Pair again. |
| *not in a secure (HTTPS) context* | You opened `http://` or an odd address. Use the `https://` address. |
| No approval window on the PC | Check behind other windows / the taskbar. NEXUS must be running with its window (it can be minimised). |
| Pairing worked, but later it asks to pair again | The phone's browser data was cleared, the device was revoked, or you opened a *different* address (LAN vs `.ts.net` count separately). |

## Connected, but a page says "Not allowed yet"

That capability is off. On the PC: NEXUS Remote → **Permissions** → tick it.
Screen, input, files, transfers, power and clipboard start off.

## Voice

* *Microphone unavailable*: the browser needs microphone permission, and only
  allows it over HTTPS. Allow it in the browser's site settings. On iPhone,
  Safari asks each session unless set to *Allow*.
* NEXUS doesn't hear you: make sure the PC NEXUS session is running (the
  reactor on the PC is active) and not muted/in privacy mode. Phone audio goes
  into the same session as the PC mic.
* Wait for playback to finish before starting another voice request.
* No sound from the phone: set *Phone voice* (chat page or Settings → Voice),
  and check the phone isn't on silent. iPhone needs a tap on the page before it
  can play audio.

## Remote desktop

* Black or frozen image: the PC may be locked (the lock screen and UAC prompts
  are not captured or controllable on purpose), asleep, or on a protected app
  (some DRM video shows black).
* Slow or blurry: choose *Low* quality or fewer fps; over mobile data use 4–8
  fps. Latency is shown on the page.
* Clicks land in the wrong place with several monitors: pick the monitor in the
  toolbar; Windows display scaling is handled, but report the setup if it's
  off.
* Clicks don't work in one program: programs running as administrator ignore
  input from non-admin programs (Windows UIPI). That's a Windows protection;
  NEXUS doesn't bypass it.

## Touchpad / keyboard

* A key seems stuck: leave the touchpad page or press **DISCONNECT ALL** on the
  PC — every held key and button is released. They're also released after 20
  seconds without input.
* Ctrl+Alt+Del can't be sent (by design).
* Typing in some languages: text is sent as Unicode and works in normal apps;
  games and remote-desktop programs may expect key codes instead.

## Files

* A folder is missing: only folders listed on *Folders & options* are shared.
* A file is missing: hidden, system and credential files (keys, `.env`,
  password databases, NEXUS config) are deliberately not listed.
* *programs and scripts cannot be uploaded / started remotely*: by design.
* *…already exists*: uploads and copies never overwrite; rename first.
* Upload too large: raise *Largest upload* on *Folders & options*.

## Agents and notifications

* Tasks keep running when the phone disconnects; reopen the Agents page.
* No system notifications: tap ALLOW on the Notifications page. Phones show
  them reliably only for the installed app over private HTTPS (Tailscale), and
  only while the app is open or recently in the background. NEXUS does not use
  a cloud push service.

## Tailscale

| Symptom | Fix |
|---|---|
| Desktop page: *Tailscale: Not installed* | Install from tailscale.com and sign in. Restart NEXUS so it finds it. |
| *Tailscale is Stopped / NeedsLogin* | Open Tailscale on the PC and connect / sign in. |
| Private HTTPS button greyed out | Tailscale must be connected and remote access on. |
| It opens a login.tailscale.com page | One-time approval of HTTPS certificates for your tailnet. Approve, then press the button again. |
| Phone can't reach the `.ts.net` address | Tailscale VPN on the phone must be ON and signed in to the same account. Check both devices show *Connected* in the Tailscale app. |
| Works at home, not on mobile data | You're using the LAN address. Use the Tailscale or `.ts.net` address. |

## Power

* Sleep does nothing / hibernates instead: Windows decides based on power
  settings; if hibernation is enabled, the sleep API may hibernate.
* Restart/shutdown started by mistake: **Cancel restart/shutdown** on the phone
  within 15 seconds, or run `shutdown /a` on the PC.
* The phone can't wake the PC: see Wake-on-LAN in
  [REMOTE_SETUP_INTERNET.md](REMOTE_SETUP_INTERNET.md). A PC that is off cannot
  receive commands.

## Starting over

1. NEXUS Remote → untick *Enable remote access*.
2. Close NEXUS. Delete `config\remote\` (removes all paired devices, history
   and the certificate; your other NEXUS settings and memory are untouched).
3. Start NEXUS, enable remote access, pair again.
