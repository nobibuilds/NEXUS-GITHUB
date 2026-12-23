"""remote/netinfo.py — addresses, the network allow-list and the TLS certificate.

NETWORK ALLOW-LIST
    The server only answers clients on networks the owner controls: loopback,
    private LAN ranges (RFC 1918 / IPv6 ULA) and Tailscale (100.64.0.0/10,
    fd7a:115c:a1e0::/48). A request from any other address — which could only
    arrive if somebody port-forwarded the router — is refused with 403 before
    it reaches authentication. NEXUS Remote never asks for port forwarding.

CERTIFICATE
    Each install generates its own self-signed certificate (never shipped),
    covering every address the phone may use: LAN IP, Tailscale IP, the
    machine name and its MagicDNS name. It is regenerated when that set of
    names changes. For a browser-trusted certificate use Tailscale Serve
    (docs/REMOTE_SETUP_INTERNET.md).
"""
from __future__ import annotations

import datetime
import hashlib
import ipaddress
import json
import shutil
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

_ALLOWED_NETS = [ipaddress.ip_network(n) for n in (
    "127.0.0.0/8", "::1/128",
    "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16",
    "fc00::/7", "fe80::/10",
    "100.64.0.0/10", "fd7a:115c:a1e0::/48",
)]
_TAILSCALE_NETS = [ipaddress.ip_network("100.64.0.0/10"), ipaddress.ip_network("fd7a:115c:a1e0::/48")]
_NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0


def client_allowed(host: str) -> bool:
    try:
        ip = ipaddress.ip_address((host or "").split("%")[0])
    except ValueError:
        return False
    if getattr(ip, "ipv4_mapped", None):
        ip = ip.ipv4_mapped
    return any(ip in n for n in _ALLOWED_NETS)


def is_tailscale(host: str) -> bool:
    try:
        ip = ipaddress.ip_address((host or "").split("%")[0])
    except ValueError:
        return False
    return any(ip in n for n in _TAILSCALE_NETS)


def lan_ip() -> str:
    """Best LAN-facing IPv4 (no packets are sent)."""
    for probe in ("192.168.1.1", "10.255.255.255", "8.8.8.8"):
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s.settimeout(0.3)
            s.connect((probe, 80))
            ip = s.getsockname()[0]
            s.close()
            if not ip.startswith("127.") and not is_tailscale(ip):
                return ip
        except OSError:
            pass
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ip = info[4][0]
            if not ip.startswith(("127.", "169.254.")) and not is_tailscale(ip):
                return ip
    except OSError:
        pass
    return "127.0.0.1"


def _tailscale_exe() -> str | None:
    exe = shutil.which("tailscale")
    if exe:
        return exe
    if sys.platform == "win32":
        for p in (r"C:\Program Files\Tailscale\tailscale.exe",
                  r"C:\Program Files (x86)\Tailscale\tailscale.exe"):
            if Path(p).exists():
                return p
    return None


_TS_CACHE: tuple[float, dict] = (0.0, {})


def tailscale_status(max_age: float = 30.0) -> dict:
    """{"installed", "running", "ip", "dns_name", "serve_url", "error"} — read-only."""
    global _TS_CACHE
    if time.monotonic() - _TS_CACHE[0] < max_age and _TS_CACHE[1]:
        return dict(_TS_CACHE[1])
    out = {"installed": False, "running": False, "ip": "", "dns_name": "", "error": ""}
    exe = _tailscale_exe()
    if exe:
        out["installed"] = True
        try:
            r = subprocess.run([exe, "status", "--json"], capture_output=True, text=True,
                               encoding="utf-8", errors="replace", timeout=4,
                               creationflags=_NO_WINDOW)
            data = json.loads(r.stdout or "{}")
            me = data.get("Self") or {}
            out["running"] = data.get("BackendState") == "Running"
            ips = [i for i in (me.get("TailscaleIPs") or []) if ":" not in i]
            out["ip"] = ips[0] if ips else ""
            out["dns_name"] = (me.get("DNSName") or "").rstrip(".")
            if not out["running"]:
                out["error"] = f"Tailscale is {data.get('BackendState') or 'not running'}"
        except (OSError, ValueError, subprocess.SubprocessError) as exc:
            out["error"] = f"could not read Tailscale status ({type(exc).__name__})"
    else:
        # Not installed (or not on PATH) — still notice an interface in its range.
        try:
            for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
                if is_tailscale(info[4][0]):
                    out.update(running=True, ip=info[4][0])
                    break
        except OSError:
            pass
    _TS_CACHE = (time.monotonic(), out)
    return dict(out)


def _ts_run(args: list[str], timeout: float = 8.0) -> subprocess.CompletedProcess | None:
    exe = _tailscale_exe()
    if not exe:
        return None
    return subprocess.run([exe, *args], capture_output=True, text=True, encoding="utf-8",
                          errors="replace", timeout=timeout, creationflags=_NO_WINDOW)


def serve_target(port: int) -> str:
    return f"https+insecure://127.0.0.1:{int(port)}"


def tailscale_serve_status(port: int) -> dict:
    """Whether Tailscale Serve already proxies https://<this-pc>.ts.net/ to NEXUS.

    Read-only. Serve is reachable only from devices signed in to the owner's
    own tailnet (unlike Funnel, which NEXUS never uses)."""
    out = {"active": False, "url": "", "error": ""}
    try:
        r = _ts_run(["serve", "status", "--json"])
    except (OSError, subprocess.SubprocessError) as exc:
        return {**out, "error": type(exc).__name__}
    if r is None:
        return {**out, "error": "Tailscale is not installed"}
    try:
        data = json.loads(r.stdout or "{}")
    except ValueError:
        return {**out, "error": (r.stderr or r.stdout or "").strip()[:200]}
    if data.get("AllowFunnel"):
        out["funnel"] = True       # reported so the owner can turn it off
    wants = (f"127.0.0.1:{int(port)}", f"localhost:{int(port)}")
    for hostport, web in (data.get("Web") or {}).items():
        for path, h in ((web or {}).get("Handlers") or {}).items():
            proxy = str((h or {}).get("Proxy") or "")
            if path == "/" and any(proxy.endswith(w) or proxy.endswith(w + "/") for w in wants):
                host, _, p = hostport.rpartition(":")
                out.update(active=True, url=f"https://{host}" + ("" if p == "443" else f":{p}"))
                return out
    return out


def _run_serve(args: list[str], timeout: float = 25.0) -> dict:
    """Run a `tailscale serve` command without ever hanging.

    When HTTPS certificates are not yet enabled for the tailnet, the CLI prints
    a consent link and waits for it. We return that link for the owner to open
    instead of blocking, and stop the CLI."""
    import re
    exe = _tailscale_exe()
    if not exe:
        return {"ok": False, "error": "Tailscale is not installed on this PC"}
    try:
        proc = subprocess.Popen([exe, *args], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                text=True, encoding="utf-8", errors="replace",
                                creationflags=_NO_WINDOW)
    except OSError as exc:
        return {"ok": False, "error": f"could not run tailscale ({type(exc).__name__})"}
    lines: list[str] = []
    reader = threading.Thread(target=lambda: lines.extend(iter(proc.stdout.readline, "")), daemon=True)
    reader.start()
    deadline = time.monotonic() + timeout
    link_seen = 0.0
    while proc.poll() is None and time.monotonic() < deadline:
        text = "".join(lines)
        if not link_seen and re.search(r"https://login\.tailscale\.com/\S+", text):
            link_seen = time.monotonic()
        if link_seen and time.monotonic() - link_seen > 1.5:
            break                                   # waiting for consent: don't block NEXUS
        time.sleep(0.1)
    if proc.poll() is None:
        proc.kill()
    reader.join(timeout=2)
    out = "".join(lines).strip()
    m = re.search(r"https://login\.tailscale\.com/\S+", out)
    if m:
        return {"ok": False, "consent_url": m.group(0),
                "error": "Tailscale needs you to allow HTTPS certificates for your tailnet first. "
                         "Open the link, approve, then press the button again."}
    if proc.returncode not in (0, None):
        return {"ok": False, "error": out[:800] or f"tailscale exited with {proc.returncode}"}
    if proc.returncode is None:
        return {"ok": False, "error": "tailscale did not answer in time"}
    return {"ok": True, "output": out[:800]}


def tailscale_serve(port: int, enable: bool, runner=None) -> dict:
    """Turn Tailscale Serve for NEXUS Remote on or off (owner action from the desktop).

    On:  tailscale serve --bg https+insecure://127.0.0.1:<port>
         gives https://<pc>.<tailnet>.ts.net/ with a real certificate, reachable
         only from devices signed in to the owner's own tailnet.
    Off: tailscale serve --https=443 off
    Never enables Funnel (public internet)."""
    global _TS_CACHE
    args = ["serve", "--bg", serve_target(port)] if enable else ["serve", "--https=443", "off"]
    r = (runner or _run_serve)(args)
    _TS_CACHE = (0.0, {})
    if not r.get("ok"):
        return r
    st = tailscale_serve_status(port)
    return {"ok": True, "url": st.get("url", ""), "output": r.get("output", "")}


def mac_addresses() -> list[dict]:
    """Physical adapters' MAC addresses, for Wake-on-LAN setup."""
    try:
        import psutil
    except ImportError:
        return []
    rows = []
    stats = psutil.net_if_stats()
    for name, addrs in psutil.net_if_addrs().items():
        mac = next((a.address for a in addrs if getattr(a, "family", None) == getattr(psutil, "AF_LINK", -1)), "")
        ipv4 = next((a.address for a in addrs if a.family == socket.AF_INET), "")
        if mac and mac not in ("00:00:00:00:00:00", "00-00-00-00-00-00") and not is_tailscale(ipv4):
            up = bool(stats.get(name) and stats[name].isup)
            rows.append({"adapter": name, "mac": mac.replace("-", ":").upper(), "ipv4": ipv4, "up": up})
    return rows


# ── certificate ──────────────────────────────────────────────────────────────

def cert_paths(base: Path) -> tuple[Path, Path, Path]:
    d = base / "certs"
    return d / "remote.key", d / "remote.crt", d / "names.json"


def ensure_certificate(base: Path, names: list[str]) -> tuple[Path, Path]:
    """Generate (or regenerate when the address set changed) a self-signed pair."""
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import NameOID

    key_p, crt_p, names_p = cert_paths(base)
    wanted = sorted({n for n in names if n})
    try:
        have = json.loads(names_p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        have = None
    if key_p.exists() and crt_p.exists() and have == wanted:
        try:
            cert = x509.load_pem_x509_certificate(crt_p.read_bytes())
            if cert.not_valid_after_utc > datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(days=30):
                return key_p, crt_p
        except ValueError:
            pass

    key_p.parent.mkdir(parents=True, exist_ok=True)
    if key_p.exists():
        key = serialization.load_pem_private_key(key_p.read_bytes(), password=None)
    else:
        key = ec.generate_private_key(ec.SECP256R1())
    alt = []
    for n in wanted:
        try:
            alt.append(x509.IPAddress(ipaddress.ip_address(n)))
        except ValueError:
            alt.append(x509.DNSName(n))
    who = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "NEXUS Remote"),
                     x509.NameAttribute(NameOID.ORGANIZATION_NAME, "NEXUS (self-signed, this PC)")])
    now = datetime.datetime.now(datetime.timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(who).issuer_name(who)
            .public_key(key.public_key()).serial_number(x509.random_serial_number())
            .not_valid_before(now - datetime.timedelta(days=1))
            .not_valid_after(now + datetime.timedelta(days=825))
            .add_extension(x509.SubjectAlternativeName(alt), critical=False)
            .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
            .add_extension(x509.ExtendedKeyUsage([x509.oid.ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
            .sign(key, hashes.SHA256()))
    key_p.write_bytes(key.private_bytes(serialization.Encoding.PEM,
                                        serialization.PrivateFormat.PKCS8,
                                        serialization.NoEncryption()))
    crt_p.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    names_p.write_text(json.dumps(wanted), encoding="utf-8")
    try:
        key_p.chmod(0o600)
    except OSError:
        pass
    return key_p, crt_p


def cert_fingerprint(crt_p: Path) -> str:
    try:
        from cryptography import x509
        from cryptography.hazmat.primitives import serialization
        cert = x509.load_pem_x509_certificate(crt_p.read_bytes())
        der = cert.public_bytes(serialization.Encoding.DER)
        h = hashlib.sha256(der).hexdigest().upper()
        return ":".join(h[i:i + 2] for i in range(0, len(h), 2))
    except Exception:
        return ""
