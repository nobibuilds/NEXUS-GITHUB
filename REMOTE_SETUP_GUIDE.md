# NEXUS Remote setup guide

NEXUS Remote lets your phone talk to NEXUS and control your own Windows PC, at home or away. NEXUS stays a native Windows app, and the phone app is a companion PWA served by NEXUS itself. Both use the same AI session, memory, permissions and task engine.

The detailed guides are linked below. This page is the short path.

## Requirements

| What | Needed for |
|---|---|
| Windows 10 or 11 PC running NEXUS (not asleep, not shut down) | Everything. NEXUS cannot act while the PC is off |
| Android (Chrome) or iPhone (Safari) | The companion app. Install it to the home screen as a PWA |
| Same Wi-Fi | Local use |
| Tailscale on both PC and phone, same account | Use away from home. No router port forwarding, ever |
| BIOS/UEFI and network-adapter Wake-on-LAN support, plus another device at home to send the packet | Waking a sleeping PC (optional) |

## First connection (same Wi-Fi), about 2 minutes

1. In NEXUS, open **Setup** drawer → **📱 NEXUS REMOTE** → **Enable remote access**. Remote access is off until you do this.
2. Open the **Connect a phone** tab. A QR code with a single-use pairing code appears. The code expires after 5 minutes.
3. Scan the code with the phone's camera and open the link. The phone creates its own key, and you **approve the phone on the PC**.
4. On the phone, choose **Add to Home Screen**.

A paired phone signs in with its key. Actions run at once, including power and deleting files. Revoke a phone at any time in **NEXUS REMOTE → Devices**.

Details: `docs/REMOTE_SETUP_LOCAL.md`.

## Away from home (Tailscale)

1. Install Tailscale on the PC and the phone and sign in to the same account.
2. In **NEXUS REMOTE**, click **Turn on private HTTPS (Tailscale Serve)**. Your phone then uses the private `https://<pc>.<tailnet>.ts.net` address. NEXUS never turns on Tailscale Funnel.

Details: `docs/REMOTE_SETUP_INTERNET.md`.

## Remote mission control: research from university

On the phone, open **Agents** and choose **New task**. Type, for example: *"Research renewable energy in Pakistan for 10 minutes and make a report."* Then:

1. NEXUS starts a background research task on the PC.
2. Progress appears on the phone and on the PC. The task keeps running if the phone disconnects, as long as NEXUS is running.
3. When it finishes, the report is saved and read back as Markdown, **DOCX and PDF**, and the phone gets a notification.
4. Tap the task to download any of the three files. Downloads use a short-lived ticket and only reach that task's own files.

You can also say or type *"give me an update on the research"* or *"stop and summarise what you found"*.

## Security in one paragraph

Remote access is off by default and accepts only LAN or Tailscale addresses. It uses TLS even on Wi-Fi. Pairing needs a short-lived single-use code plus approval on the PC. Each phone has its own key, and sessions are signed challenges that expire. Devices can be revoked, and screen, input, files, power and clipboard are separate permissions. There is no shell. Phone voice must pass Voice Lock. While a phone is connected, a banner shows on the PC, and it turns red while the screen is viewed. The banner has **STOP SCREEN VIEW** and **DISCONNECT ALL** buttons. Held keys are released when a connection drops.

Full details: `docs/REMOTE_SECURITY.md`. Troubleshooting: `docs/REMOTE_TROUBLESHOOTING.md`. What was tested: `docs/REMOTE_TEST_REPORT.md`.
