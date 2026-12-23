# NEXUS Remote — using it away from home (Tailscale)

Away from your Wi-Fi (mobile data, office, travel), the phone reaches NEXUS
through **Tailscale**: a free, encrypted private network between your own
devices (WireGuard). Nothing on your PC is opened to the internet and you do
**not** touch your router.

> **Never** forward port 8765 (or any port) on your router to NEXUS. NEXUS
> refuses connections from public internet addresses anyway, and it never turns
> on Tailscale *Funnel* (Tailscale's public-sharing feature).

## 1. Install Tailscale on both devices (once)

1. **PC:** download from <https://tailscale.com/download/windows>, install, and
   sign in (Google, Microsoft, GitHub or Apple account).
2. **Phone:** install **Tailscale** from Google Play or the App Store and sign
   in with the **same account**.
3. In the Tailscale app on the phone, switch the VPN **on**. Both devices now
   appear in the device list.

Free personal plans cover this; check Tailscale's site for current limits.

## 2. Turn on private HTTPS (recommended, one click)

On the PC, open NEXUS → **Setup** drawer → **📱 NEXUS REMOTE** → *Connect a
phone* tab → **Turn on private HTTPS (Tailscale Serve)**.

This runs `tailscale serve --bg https+insecure://127.0.0.1:8765` for you and
gives your PC an address like:

```
https://your-pc.tailXXXX.ts.net
```

* It has a **real, browser-trusted certificate** — no warning on the phone,
  and the phone can **install NEXUS as an app** (Add to Home screen / Install
  app) with offline shell and notifications.
* It is reachable **only** by devices signed in to your Tailscale account.
* It works at home too, so you can use this one address everywhere.
* **First time only:** Tailscale may need you to allow HTTPS certificates for
  your tailnet. NEXUS then opens a `login.tailscale.com` link in your browser;
  approve it and press the button again. (Or, in the Tailscale admin console:
  *DNS* → enable **MagicDNS** and **HTTPS Certificates**.)

The *Private HTTPS* row on the desktop page shows the address when it's on.
Press **Turn off private HTTPS** to remove it (`tailscale serve --https=443 off`).

Prefer the command line? In a normal (not admin) terminal:

```powershell
tailscale serve --bg https+insecure://127.0.0.1:8765   # on
tailscale serve status                                  # check
tailscale serve --https=443 off                          # off
```

`https+insecure` only means Tailscale doesn't validate NEXUS's own self-signed
certificate on the hop *inside your PC*; the phone-to-PC connection is
encrypted by WireGuard and by Tailscale's trusted certificate.

## 3. Pair (or re-pair) the phone over Tailscale

Press **PAIR NEW DEVICE**. When private HTTPS is on, the QR code uses the
`.ts.net` address. Pair as in [REMOTE_SETUP_LOCAL.md](REMOTE_SETUP_LOCAL.md),
then on the phone:

* **Android (Chrome):** menu ⋮ → **Install app** (or *Add to Home screen*).
* **iPhone (Safari):** Share → **Add to Home Screen**.

A phone already paired on the LAN address must pair once more on the
`.ts.net` address: browsers keep a separate key per address.

### Without private HTTPS

You can also use the plain Tailscale address shown on the desktop page
(`https://100.x.y.z:8765`). It works the same, but shows the self-signed
certificate warning like the LAN address, and the app can't be installed.

## 4. Everyday use away from home

1. Keep the Tailscale VPN switched on on the phone (it can stay on; it only
   routes traffic for your own devices).
2. Open the NEXUS app. It connects and signs in automatically.

The PC must be **on, awake, signed in to Windows, running NEXUS, and
connected to Tailscale**. Set Tailscale to start with Windows (it does by
default), and consider Windows power settings: *Settings → System → Power →
Screen and sleep → When plugged in, put my device to sleep after → Never*.

## When the PC is off or asleep

**A PC that is shut down, asleep or hibernating cannot receive commands** —
NEXUS isn't running. The phone shows "Cannot reach NEXUS" and keeps retrying every few seconds.

**Wake-on-LAN** can switch the PC on from another device **on the same local
network**:

1. In the BIOS/UEFI enable *Wake on LAN* / *Power On by PCI-E* (name varies).
2. In Windows: Device Manager → your **wired** network adapter → *Power
   Management* → tick *Allow this device to wake the computer* and *Only allow
   a magic packet*; *Advanced* → *Wake on Magic Packet* → Enabled. Disable
   *Fast startup* (Control Panel → Power Options → Choose what the power buttons
   do) for wake from shutdown.
3. Use a Wake-on-LAN app on the phone **while on your home Wi-Fi**, with the MAC
   address shown in NEXUS (phone → Settings → Power, when Power permission is
   on).

From outside the home, a magic packet needs another always-on device at home
(router with WoL feature, a Raspberry Pi or NAS running Tailscale) to send it.
Wi-Fi-only wake is unreliable on most PCs. NEXUS itself never opens router
ports for this.

## Security notes for internet mode

* Access is limited to Tailscale addresses (100.64.0.0/10, fd7a:115c:a1e0::/48)
  and your LAN; anything else is refused before any page loads.
* Your Tailscale account is now part of your PC's security: protect it with
  two-factor authentication, and remove old devices from the Tailscale admin
  console.
* Pairing still needs your approval on the PC, and every phone still needs its
  own key, even inside your tailnet.
* For tailnets shared with other people, use Tailscale ACLs to stop them
  reaching your PC.
