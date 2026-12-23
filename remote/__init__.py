"""NEXUS Remote — the phone companion for the NEXUS desktop app.

A small HTTPS + WebSocket server (FastAPI/uvicorn) that runs inside the NEXUS
process on its own thread, plus a Progressive Web App in `remote/static/`.
It is OFF until the owner switches it on in the desktop NEXUS REMOTE page, and
every phone has to be paired and approved on the desktop first.

Module map:
    settings     owner's configuration (in config/api_keys.json via config_manager)
    permissions  the central permission manager (one switch per capability)
    security     pairing codes, device registry, sessions, rate limits, replay guard
    netinfo      LAN / Tailscale addresses, network allow-list, TLS certificate
    hub          per-connection bounded event queues and notifications
    bridge       the link to the NEXUS intelligence core (main.JarvisLive)
    inputctl     wireless mouse/keyboard (Windows SendInput), release-all on loss
    screen       live screen streaming (mss + JPEG, adaptive)
    apps         application / window / media / volume / brightness control
    files        sandboxed file manager and transfers
    monitor      real system telemetry (psutil, NVML, nvidia-smi)
    power        lock / sign out / sleep / hibernate / restart / shutdown, Wake-on-LAN info
    clipboard    opt-in clipboard sync with sensitive-content filter
    agents       background agents (core/tasks engine)
    server       the FastAPI application
    service      lifecycle: start/stop with NEXUS, emergency disconnect
"""
