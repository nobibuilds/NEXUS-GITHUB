# NEXUS Remote — first connection on your home Wi-Fi

Time needed: about 3 minutes. You need the PC running NEXUS and a phone on the
**same Wi-Fi network** (Android with Chrome or Edge, or iPhone with Safari).

## 1. Switch remote access on (PC)

1. Start NEXUS with `NEXUS_RUN.bat` as usual. No extra command is needed.
2. Open the **Setup** drawer (the side drawer for things you set once) and
   press **📱 NEXUS REMOTE** at the top.
3. Tick **Enable remote access**. The status turns to **● ONLINE**.
4. The first time, Windows may ask (UAC) to allow NEXUS through the firewall.
   Answer **Yes**: it adds inbound rules for NEXUS's Python and port 8765.
   NEXUS only does this after you switch remote access on.
5. Make sure your Wi-Fi is set to **Private** in Windows
   (Settings → Network & internet → Wi-Fi → your network → *Private network*).
   On a *Public* network Windows blocks phones, and NEXUS won't change that for
   you because on café Wi-Fi it would expose your PC.

## 2. Pair your phone

1. On the PC, press **PAIR NEW DEVICE**. A QR code and a code like
   `CDAC-HN2F` appear. They work once and expire in 5 minutes.
2. Scan the QR code with the phone's camera and open the link.
3. **Certificate warning (expected, first time only).** On the local network
   NEXUS uses its own certificate, so the browser says the connection is not
   private.
   * Compare the fingerprint the phone shows (tap the warning's details /
     certificate) with **Certificate SHA-256** on the PC page. If they match,
     continue: Chrome → *Advanced* → *Proceed*; Safari → *Show Details* →
     *visit this website*.
   * If they don't match, stop: something else is answering on your network.
4. Pairing starts by itself from the QR link (or tap **PAIR WITH NEXUS** after
   typing the code; you can change the phone's name first). The phone shows
   *Waiting for approval* and a key fingerprint.
5. On the PC, a window asks **approve new device?** — check that the name and
   fingerprint match the phone and press **Approve**.
6. The phone opens the Command Center. Done. From now on just open the same
   address (bookmark it); the phone signs in by itself.

Typing instead of scanning: open `https://<PC address>:8765` (shown on the PC
page as *Same Wi-Fi*) and enter the code.

## 3. Turn on what you want to use (PC)

On the **Permissions** tab, switch on the capabilities you need. Screen,
mouse & keyboard, files, transfers, power and clipboard start **off**.

On **Folders & options** choose which folders the phone may browse (default:
Desktop, Documents, Downloads, Pictures, Music, Videos), the port, idle timeout,
upload limit and extra project folders.

## Installing it as an app

On the LAN the self-signed certificate stops browsers from installing the app
or keeping it offline. It still works fully in the browser tab — add a
bookmark or a home-screen shortcut. For a real installable app with a trusted
certificate, set up Tailscale ([REMOTE_SETUP_INTERNET.md](REMOTE_SETUP_INTERNET.md));
it also works at home.

## Everyday use

* NEXUS starts the remote service itself whenever remote access is enabled.
* The phone reconnects automatically after Wi-Fi drops, sleep, or a PC restart
  (it signs in again with its key; no re-pairing).
* While a phone is connected, a banner on the PC says so. It turns red when
  your screen is being viewed.

## Removing a phone

Desktop page → **Devices & sessions** → select the phone → **Revoke**. It is
disconnected at once and must be paired again to come back.
