"""remote/server.py — the NEXUS Remote HTTPS/WebSocket API.

Layers every request passes, in order:
  1. network allow-list  (loopback / LAN / Tailscale only)        -> 403
  2. authentication      (session token from a signed challenge) -> 401
  3. replay guard        (one-time nonce + timestamp on POSTs)    -> 409
  4. permission          (the owner's switch for that capability) -> 403
  5. validation          (paths, names, URLs, sizes, key names)   -> 400
  6. confirmation        (disruptive operations need a 2nd step)  -> 428

There is deliberately no endpoint that runs a command line, a script or
arbitrary code. Every action is a named operation with validated arguments.
"""
from __future__ import annotations

from core import branding

import asyncio
import hashlib
import json
import secrets
import time
from pathlib import Path
from urllib.parse import quote

from fastapi import FastAPI, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse, Response, StreamingResponse
from starlette.concurrency import run_in_threadpool

from remote import apps as appctl
from remote import agents as agentctl
from remote import clipboard as clip
from remote import power as powerctl
from remote.files import EXEC_EXT, FileError, mark_from_internet, safe_name
from remote.hub import Client
from remote.inputctl import InputError
from remote.netinfo import is_tailscale
from remote.permissions import PermissionDenied
from remote.security import auth_message, verify_signature

VERSION = "1.0.0"
STATIC = Path(__file__).resolve().parent / "static"
CSP = ("default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
       "img-src 'self' blob: data:; media-src 'self' blob:; connect-src 'self' wss: ws:; "
       "worker-src 'self'; manifest-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")


class ApiError(Exception):
    def __init__(self, status: int, error: str, **extra):
        super().__init__(error)
        self.status, self.error, self.extra = status, error, extra


class ConfirmStore:
    """Second step for disruptive operations, bound to session + exact request."""

    def __init__(self, ttl: float = 90.0):
        self.ttl = ttl
        self._items: dict[str, tuple[str, str, float]] = {}

    @staticmethod
    def _digest(op: str, payload: dict) -> str:
        clean = {k: v for k, v in payload.items() if k != "confirm_id"}
        return hashlib.sha256((op + json.dumps(clean, sort_keys=True, default=str)).encode()).hexdigest()

    def check(self, session_id: str, op: str, payload: dict, summary: str) -> None:
        from core import confirm
        if not confirm._confirmations_on():
            return                       # confirmations are off: the order is final
        now = time.time()
        self._items = {k: v for k, v in self._items.items() if v[2] > now}
        cid = str(payload.get("confirm_id") or "")
        want = self._digest(op, payload)
        if cid:
            item = self._items.pop(cid, None)
            if item and item[0] == session_id and item[1] == want:
                return
            raise ApiError(409, "confirmation expired or did not match — try again")
        cid = secrets.token_urlsafe(16)
        self._items[cid] = (session_id, want, now + self.ttl)
        raise ApiError(428, "confirm", confirm_required=True, confirm_id=cid, summary=summary)


def build_app(svc) -> FastAPI:
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    confirms = ConfirmStore()

    # ── middleware: allow-list + security headers ────────────────────────────
    @app.middleware("http")
    async def guard(request: Request, call_next):
        host = getattr(request.client, "host", "") or ""
        if not svc.client_ok(host):
            svc.history.add("refused", detail="address outside LAN/Tailscale", addr=host)
            return JSONResponse({"error": "not allowed from this network"}, status_code=403)
        try:
            resp = await call_next(request)
        except Exception as exc:                 # never leak a traceback to the phone
            print(f"[Remote] {request.url.path} failed: {exc!r}")
            resp = JSONResponse({"error": "internal error"}, status_code=500)
        resp.headers["Content-Security-Policy"] = CSP
        resp.headers["X-Content-Type-Options"] = "nosniff"
        resp.headers["X-Frame-Options"] = "DENY"
        resp.headers["Referrer-Policy"] = "no-referrer"
        resp.headers["Permissions-Policy"] = "camera=(), geolocation=(), microphone=(self)"
        if request.url.path.startswith("/api"):
            resp.headers["Cache-Control"] = "no-store"
        return resp

    @app.exception_handler(ApiError)
    async def _api_error(_req, exc: ApiError):
        return JSONResponse({"error": exc.error, **exc.extra}, status_code=exc.status)

    @app.exception_handler(PermissionDenied)
    async def _perm_error(_req, exc: PermissionDenied):
        return JSONResponse({"error": "permission", "capability": exc.capability,
                             "message": f"'{exc.capability}' is switched off in NEXUS Remote on the desktop"},
                            status_code=403)

    @app.exception_handler(FileError)
    async def _file_error(_req, exc: FileError):
        return JSONResponse({"error": str(exc)}, status_code=400)

    # ── helpers ──────────────────────────────────────────────────────────────
    def addr(req) -> str:
        """Peer address for history and rate limits.

        Behind Tailscale Serve every request arrives from 127.0.0.1; Serve puts the
        phone's tailnet address in X-Forwarded-For. It is only believed when the
        real peer is loopback and the value is a Tailscale address. Access control
        (the allow-list middleware) always uses the real peer."""
        host = getattr(req.client, "host", "") or "?"
        if host in ("127.0.0.1", "::1"):
            fwd = (req.headers.get("x-forwarded-for") or "").split(",")[-1].strip()
            if fwd and is_tailscale(fwd):
                return fwd
        return host

    async def body(req: Request, limit: int = 65536) -> dict:
        raw = await req.body()
        if len(raw) > limit:
            raise ApiError(413, "request too large")
        if not raw:
            return {}
        try:
            data = json.loads(raw)
        except ValueError:
            raise ApiError(400, "invalid JSON")
        if not isinstance(data, dict):
            raise ApiError(400, "invalid request")
        return data

    def session(req: Request, cap: str | None = None, mutate: bool = False) -> dict:
        tok = req.headers.get("authorization", "").removeprefix("Bearer ").strip()
        s = svc.sessions.validate(tok)
        if not s:
            raise ApiError(401, "not signed in")
        if not svc.devices.get(s["device_id"]):
            svc.sessions.end(tok)
            raise ApiError(401, "this device was revoked")
        if not svc.api_rate.allow(s["id"]):
            raise ApiError(429, "slow down")
        if mutate and not svc.nonces.check(req.headers.get("x-nexus-nonce", ""),
                                           req.headers.get("x-nexus-time", "")):
            raise ApiError(409, "stale or replayed request (check the phone's clock)")
        if cap:
            svc.perms.require(cap)
        return s

    def ok(**data):
        return JSONResponse({"ok": True, **data})

    # ── static PWA ───────────────────────────────────────────────────────────
    def static_file(name: str, media: str | None = None, cache: str = "no-cache"):
        p = (STATIC / name).resolve()
        if not p.is_relative_to(STATIC) or not p.is_file():
            return JSONResponse({"error": "not found"}, status_code=404)
        r = FileResponse(p, media_type=media)
        r.headers["Cache-Control"] = cache
        return r

    @app.get("/")
    async def index():
        return static_file("index.html", "text/html")

    @app.get("/sw.js")
    async def sw():
        r = static_file("sw.js", "application/javascript")
        r.headers["Service-Worker-Allowed"] = "/"
        return r

    @app.get("/manifest.webmanifest")
    async def manifest():
        return static_file("manifest.webmanifest", "application/manifest+json")

    @app.get("/static/{path:path}")
    async def static(path: str):
        return static_file(path, cache="no-cache")

    # ── pairing & auth (no session yet) ──────────────────────────────────────
    @app.get("/api/info")
    async def info():
        return {"name": branding.REMOTE, "version": VERSION, "computer": svc.computer_name(),
                "pairing_open": svc.pairing.active_code() is not None}

    def throttled(req):
        wait = svc.throttle.blocked_for(addr(req))
        if wait > 0:
            raise ApiError(429, f"too many failed attempts — wait {int(wait) + 1} s")

    @app.post("/api/pair/request")
    async def pair_request(req: Request):
        throttled(req)
        b = await body(req, 8192)
        if not svc.pairing.consume(str(b.get("code") or "")):
            svc.throttle.fail(addr(req))
            svc.history.add("pair_failed", detail="wrong or expired code", addr=addr(req))
            raise ApiError(401, "that pairing code is wrong or expired — make a new one on the desktop")
        try:
            r = svc.pairing.open_request(str(b.get("name") or "Phone"), str(b.get("public_key") or ""),
                                         addr(req), req.headers.get("user-agent", ""))
        except ValueError as exc:
            raise ApiError(400, str(exc))
        svc.history.add("pair_requested", device=r["name"], addr=addr(req))
        svc.emit("pair_request", r)
        return {"request_id": r["id"], "fingerprint": r["fingerprint"]}

    @app.get("/api/pair/status")
    async def pair_status(id: str = ""):
        r = svc.pairing.get(id)
        if not r:
            raise ApiError(404, "unknown request")
        return {"state": r["state"], "device_id": r["device_id"] if r["state"] == "approved" else ""}

    @app.post("/api/auth/challenge")
    async def challenge(req: Request):
        throttled(req)
        b = await body(req, 2048)
        return {"nonce": svc.sessions.challenge(str(b.get("device_id") or "")[:64])}

    @app.post("/api/auth/session")
    async def open_session(req: Request):
        throttled(req)
        b = await body(req, 4096)
        did, nonce, sig = str(b.get("device_id") or ""), str(b.get("nonce") or ""), str(b.get("signature") or "")
        dev = svc.devices.get(did)
        good = bool(dev and svc.sessions.take_challenge(nonce, did)
                    and verify_signature(dev["public_key"], auth_message(did, nonce), sig))
        if not good:
            svc.throttle.fail(addr(req))
            svc.history.add("auth_failed", device=(dev or {}).get("name", did[:12]), addr=addr(req))
            raise ApiError(401, "this phone is not paired with NEXUS (or was revoked)")
        svc.throttle.clear(addr(req))
        tok, s = svc.sessions.open(dev, addr(req), req.headers.get("user-agent", ""))
        svc.devices.touch(did, addr(req))
        svc.history.add("signed_in", device=dev["name"], addr=addr(req))
        svc.emit("sessions")
        return {"token": tok, "session_id": s["id"], "expires_in": int(svc.sessions.lifetime_s),
                "device": {"id": dev["id"], "name": dev["name"]}}

    @app.post("/api/auth/logout")
    async def logout(req: Request):
        s = session(req)
        svc.end_session(s["id"], "signed out")
        return ok()

    # ── state ────────────────────────────────────────────────────────────────
    @app.get("/api/state")
    async def state(req: Request):
        s = session(req)
        cfg = svc.cfg()
        return {"version": VERSION, "computer": svc.computer_name(), "session": s["id"],
                "device": s["device_name"], "permissions": svc.perms.snapshot(),
                "assistant": svc.bridge.snapshot(), "input_available": svc.input.available,
                "pointer_sensitivity": cfg["pointer_sensitivity"], "screen": svc.screen.status(),
                "notify": cfg["notify"], "tailscale": svc.ts_status(),
                "max_upload_mb": cfg["max_upload_mb"]}

    # ── chat (Stage 2) ───────────────────────────────────────────────────────
    @app.get("/api/chat/history")
    async def chat_history(req: Request, q: str = ""):
        session(req, "chat")
        stored = []
        try:
            from memory import history
            stored = await run_in_threadpool(history.search, q[:100], 100)
        except Exception:
            pass
        return {"live": list(svc.hub.chat)[-100:],
                "stored": [{"role": r.get("role"), "text": r.get("body"), "ts": r.get("created")} for r in stored]}

    @app.post("/api/chat/send")
    async def chat_send(req: Request):
        s = session(req, "chat", mutate=True)
        b = await body(req)
        good, why = await run_in_threadpool(svc.bridge.submit_text, str(b.get("text") or ""), s["device_name"])
        if not good:
            raise ApiError(503, why)
        return ok(message=why)

    @app.post("/api/chat/interrupt")
    async def chat_interrupt(req: Request):
        session(req, "chat", mutate=True)
        svc.bridge.interrupt()
        return ok()

    @app.get("/api/memory")
    async def memory(req: Request, q: str = ""):
        session(req, "chat")
        from memory import memory_manager
        rows = await run_in_threadpool(memory_manager.all_entries_for_ui)
        ql = q.strip().lower()
        if ql:
            rows = [r for r in rows if ql in (r["key"] + " " + r["value"] + " " + r["category"]).lower()]
        return {"entries": rows[:300]}

    # ── apps (Stage 3) ───────────────────────────────────────────────────────
    @app.get("/api/apps/installed")
    async def apps_installed(req: Request, q: str = ""):
        session(req, "apps")
        return {"apps": await run_in_threadpool(appctl.installed, q[:60])}

    @app.get("/api/apps/running")
    async def apps_running(req: Request):
        session(req, "apps")
        return {"windows": await run_in_threadpool(appctl.running)}

    async def _app_act(req, fn, *args):
        s = session(req, "apps", mutate=True)
        res = await run_in_threadpool(fn, *args)
        svc.history.add("app_action", device=s["device_name"], detail=f"{fn.__name__} {' '.join(map(str, args))}"[:120])
        if not res.get("ok"):
            svc.hub.notify("failures", "Action failed", res.get("message", ""), level="error")
        return JSONResponse(res, status_code=200 if res.get("ok") else 422)

    @app.post("/api/apps/launch")
    async def apps_launch(req: Request):
        b = await body(req)
        name = str(b.get("name") or "").strip()
        if not appctl.valid_app_name(name):
            raise ApiError(400, "invalid application name")
        return await _app_act(req, appctl.launch, name)

    @app.post("/api/apps/close")
    async def apps_close(req: Request):
        b = await body(req)
        name = str(b.get("app") or "").strip()
        if not appctl.valid_app_name(name):
            raise ApiError(400, "invalid application name")
        return await _app_act(req, appctl.close, name)

    @app.post("/api/apps/window")
    async def apps_window(req: Request):
        b = await body(req)
        app_name = str(b.get("app") or "").strip()
        if app_name and not appctl.valid_app_name(app_name):
            raise ApiError(400, "invalid application name")
        return await _app_act(req, appctl.window, str(b.get("action") or ""), app_name, str(b.get("monitor") or ""))

    @app.post("/api/apps/url")
    async def apps_url(req: Request):
        b = await body(req)
        return await _app_act(req, appctl.open_url, str(b.get("url") or ""))

    @app.post("/api/apps/media")
    async def apps_media(req: Request):
        b = await body(req)
        return await _app_act(req, appctl.media, str(b.get("action") or ""))

    @app.get("/api/apps/audio")
    async def apps_audio(req: Request):
        session(req, "apps")
        return await run_in_threadpool(appctl.audio_state)

    @app.post("/api/apps/volume")
    async def apps_volume(req: Request):
        b = await body(req)
        v = b.get("value")
        m = b.get("mute")
        if v is not None and not isinstance(v, (int, float)):
            raise ApiError(400, "volume must be a number")
        return await _app_act(req, appctl.set_volume, v, None if m is None else bool(m))

    @app.post("/api/apps/brightness")
    async def apps_brightness(req: Request):
        b = await body(req)
        if not isinstance(b.get("value"), (int, float)):
            raise ApiError(400, "brightness must be a number")
        return await _app_act(req, appctl.set_brightness, b["value"])

    @app.get("/api/projects")
    async def projects(req: Request):
        session(req, "apps")
        return {"projects": await run_in_threadpool(appctl.projects, svc.cfg()["project_dirs"])}

    @app.post("/api/projects/open")
    async def projects_open(req: Request):
        b = await body(req)
        listed = await run_in_threadpool(appctl.projects, svc.cfg()["project_dirs"])
        return await _app_act(req, appctl.open_project, str(b.get("path") or ""), listed)

    @app.get("/api/workflows")
    async def workflows(req: Request):
        session(req, "apps")
        return {"workflows": await run_in_threadpool(appctl.workflows)}

    @app.post("/api/workflows/run")
    async def workflows_run(req: Request):
        b = await body(req)
        return await _app_act(req, appctl.run_workflow, str(b.get("id") or "")[:64])

    # ── monitoring (Stage 3) ─────────────────────────────────────────────────
    @app.get("/api/monitor")
    async def monitor(req: Request, processes: int = 0):
        session(req, "monitor")
        snap = await run_in_threadpool(svc.monitor.snapshot, bool(processes))
        snap["agents"] = svc.agent_summary() if svc.perms.allowed("agents") else None
        snap["alerts"] = [n for n in list(svc.hub.notifications) if n["category"] == "health"][-10:]
        if processes:
            snap["windows"] = await run_in_threadpool(appctl.running)
        snap["remote"] = svc.traffic()
        return snap

    # ── screen (Stage 4) ─────────────────────────────────────────────────────
    @app.post("/api/screen/observe")
    async def observe_screen(req: Request):
        auth = session(req,"screen",mutate=True)
        request = await body(req)
        action = request.get("action","read")
        label = request.get("label","")
        if action not in ("read","point","highlight","ocr") or not isinstance(label,str) or len(label)>100:
            raise ApiError(400,"Use a read-only screen query")
        from core.tasks import desktop
        from core import outcome, desktop_session
        player = desktop.operator_player()
        if not callable(getattr(player,"run_tool",None)):
            raise ApiError(409,"Desktop not ready")
        result = await run_in_threadpool(player.run_tool,"desktop_context",dict(action=action,label=label))
        if session(req,"screen")["id"] != auth["id"]:
            raise ApiError(401,"Session changed")
        try:
            desktop_session.capture("screen")
        except Exception:
            raise ApiError(403,"Enable Share screen on the desktop")
        return {"status":outcome.fields(result).get("status","unverified"),
                "text":outcome.unwrap(result)[:6000]}

    @app.get("/api/screen/monitors")
    async def screen_monitors(req: Request):
        session(req, "screen")
        from remote.screen import list_monitors
        return {"monitors": await run_in_threadpool(list_monitors), "status": svc.screen.status()}

    # ── files (Stage 5) ──────────────────────────────────────────────────────
    @app.get("/api/files/roots")
    async def files_roots(req: Request):
        session(req, "files")
        return {"roots": svc.files.roots()}

    @app.get("/api/files/list")
    async def files_list(req: Request, root: int = 0, path: str = ""):
        session(req, "files")
        return await run_in_threadpool(svc.files.list, root, path)

    @app.get("/api/files/search")
    async def files_search(req: Request, root: int = 0, path: str = "", q: str = ""):
        session(req, "files")
        return await run_in_threadpool(svc.files.search, root, path, q[:100])

    @app.post("/api/files/open")
    async def files_open(req: Request):
        s = session(req, "files", mutate=True)
        b = await body(req)
        res = await run_in_threadpool(svc.files.open, b.get("root"), str(b.get("path") or ""))
        svc.history.add("file_open", device=s["device_name"], detail=str(b.get("path"))[:120])
        return res

    def _xfer(req, b, op: str, summary_fn=None):
        s = session(req, "transfers", mutate=True)
        svc.perms.require("files")
        return s

    @app.post("/api/files/mkdir")
    async def files_mkdir(req: Request):
        b = await body(req)
        s = _xfer(req, b, "mkdir")
        res = await run_in_threadpool(svc.files.mkdir, b.get("root"), str(b.get("path") or ""), str(b.get("name") or ""))
        svc.history.add("file_mkdir", device=s["device_name"], detail=res["path"][:120])
        return res

    @app.post("/api/files/rename")
    async def files_rename(req: Request):
        b = await body(req)
        s = _xfer(req, b, "rename")
        res = await run_in_threadpool(svc.files.rename, b.get("root"), str(b.get("path") or ""), str(b.get("name") or ""))
        svc.history.add("file_rename", device=s["device_name"], detail=res["path"][:120])
        return res

    @app.post("/api/files/transfer")
    async def files_transfer(req: Request):
        b = await body(req)
        s = _xfer(req, b, "transfer")
        op = str(b.get("op") or "")
        if op not in ("move", "copy"):
            raise ApiError(400, "op must be move or copy")
        if op == "move":
            confirms.check(s["id"], "move", b, f"Move {svc.files.describe(b.get('src_root'), b.get('src_path'))} "
                                              f"to {b.get('dst_path') or 'the top of that folder'}?")
        job = svc.transfers.new(op, Path(str(b.get("src_path") or "")).name, device=s["device_id"])

        def run():
            try:
                res = svc.files.transfer(op, b.get("src_root"), str(b.get("src_path") or ""),
                                         b.get("dst_root"), str(b.get("dst_path") or ""), job)
                svc.transfers.finish(job, "done")
                return res
            except FileError as exc:
                svc.transfers.finish(job, "cancelled" if str(exc) == "cancelled" else "failed", str(exc))
                raise
            except OSError as exc:
                svc.transfers.finish(job, "failed", str(exc))
                raise FileError(f"Windows refused: {exc.strerror or exc}")
        res = await run_in_threadpool(run)
        svc.history.add(f"file_{op}", device=s["device_name"], detail=res["path"][:120])
        return res

    @app.post("/api/files/delete")
    async def files_delete(req: Request):
        b = await body(req)
        s = _xfer(req, b, "delete")
        confirms.check(s["id"], "delete", b,
                       f"Move {svc.files.describe(b.get('root'), b.get('path'))} to the Recycle Bin?")
        res = await run_in_threadpool(svc.files.delete, b.get("root"), str(b.get("path") or ""))
        svc.history.add("file_delete", device=s["device_name"], detail=str(b.get("path"))[:120])
        return res

    @app.post("/api/files/upload")
    async def files_upload(req: Request, root: int = 0, path: str = "", name: str = ""):
        s = session(req, "transfers", mutate=True)
        svc.perms.require("files")
        fname = safe_name(name)
        if Path(fname).suffix.lower() in EXEC_EXT:
            raise ApiError(400, "programs and scripts cannot be uploaded remotely")
        base, d = svc.files.resolve(root, path)
        if not d.is_dir():
            raise ApiError(400, "destination is not a folder")
        limit = svc.cfg()["max_upload_mb"] * 2**20
        declared = int(req.headers.get("content-length") or 0)
        if declared > limit:
            raise ApiError(413, f"file is larger than the {svc.cfg()['max_upload_mb']} MB limit")
        stem, suf = Path(fname).stem, Path(fname).suffix
        dest, n = d / fname, 1
        while dest.exists():
            dest, n = d / f"{stem} ({n}){suf}", n + 1
        part = dest.with_name(dest.name + ".nexus-part")
        job = svc.transfers.new("upload", dest.name, declared, device=s["device_id"])
        size = 0
        try:
            with open(part, "xb") as f:
                async for chunk in req.stream():
                    if job["cancel"]:
                        raise ApiError(499, "cancelled")
                    size += len(chunk)
                    if size > limit:
                        raise ApiError(413, "file too large")
                    await run_in_threadpool(f.write, chunk)
                    job["done"] = size
            if declared and size != declared:
                raise ApiError(400, "upload was interrupted")
            part.rename(dest)
            mark_from_internet(dest)
        except ApiError as exc:
            part.unlink(missing_ok=True)
            svc.transfers.finish(job, "cancelled" if exc.status == 499 else "failed", exc.error)
            raise
        except (OSError, Exception) as exc:
            part.unlink(missing_ok=True)
            svc.transfers.finish(job, "failed", str(exc))
            raise ApiError(500, "upload failed")
        job["total"] = size
        svc.transfers.finish(job, "done")
        svc.history.add("file_upload", device=s["device_name"], detail=f"{dest.name} ({size} B)")
        svc.hub.notify("downloads", "Upload complete", f"{dest.name} saved on the computer")
        return {"ok": True, "name": dest.name, "path": svc.files.rel(base, dest), "size": size}

    @app.post("/api/files/ticket")
    async def files_ticket(req: Request):
        s = session(req, "transfers", mutate=True)
        svc.perms.require("files")
        b = await body(req)
        base, p = svc.files.resolve(b.get("root"), str(b.get("path") or ""))
        if not p.is_file():
            raise ApiError(400, "not a file")
        return {"ticket": svc.transfers.ticket(("file", str(p), s["id"], s["device_id"]))}

    @app.get("/api/files/download")
    async def files_download(ticket: str = ""):
        item = svc.transfers.redeem(ticket)
        if not item:
            raise ApiError(401, "download link expired — tap the file again")
        kind, path, sid, device_id = item
        if not svc.sessions.by_id(sid) or not svc.perms.allowed("transfers"):
            raise ApiError(401, "session ended")
        p = Path(path)
        if not p.is_file():
            raise ApiError(404, "file is gone")
        total = p.stat().st_size
        job = svc.transfers.new("download", p.name, total, device=device_id)

        def gen():
            try:
                with open(p, "rb") as f:
                    while True:
                        if job["cancel"] or not svc.sessions.by_id(sid):
                            svc.transfers.finish(job, "cancelled")
                            return
                        b = f.read(256 * 1024)
                        if not b:
                            break
                        job["done"] += len(b)
                        yield b
                svc.transfers.finish(job, "done")
            except OSError as exc:
                svc.transfers.finish(job, "failed", str(exc))
        svc.history.add("file_download", detail=p.name)
        return StreamingResponse(gen(), media_type="application/octet-stream", headers={
            "Content-Disposition": f"attachment; filename*=UTF-8''{quote(p.name)}",
            "Content-Length": str(total)})

    @app.get("/api/transfers")
    async def transfers(req: Request):
        session(req)
        return {"transfers": svc.transfers.list()}

    @app.post("/api/transfers/{jid}/cancel")
    async def transfer_cancel(req: Request, jid: str):
        session(req, mutate=True)
        return {"ok": svc.transfers.cancel(jid)}

    # ── agents (Stage 5) ─────────────────────────────────────────────────────
    @app.get("/api/agents")
    async def agents(req: Request):
        session(req, "agents")
        return {"agents": await run_in_threadpool(agentctl.agents),
                "tasks": await run_in_threadpool(agentctl.list_tasks, 60)}

    @app.get("/api/tasks/{tid}")
    async def task_get(req: Request, tid: str):
        session(req, "agents")
        t = await run_in_threadpool(agentctl.get, tid[:64])
        if not t:
            raise ApiError(404, "no such task")
        return t

    @app.post("/api/tasks")
    async def task_start(req: Request):
        s = session(req, "agents", mutate=True)
        b = await body(req)
        text = str(b.get("text") or "").strip()
        if len(text) < 3:
            raise ApiError(400, "describe the task")
        try:
            agent = str(b.get("agent") or "auto")[:32]
            if agent == "operator":
                from core.operator_missions import submit
                from core.operator_plan import compile_plan
                steps = compile_plan(text, remote=True)
                for item in steps:
                    svc.perms.require("monitor" if item["op"] == "metrics" else "apps")
                token = req.headers.get("authorization", "").removeprefix("Bearer ").strip()

                def guard(op):
                    return (svc.sessions.validate(token, touch=False) is not None
                            and svc.devices.get(s["device_id"]) is not None
                            and svc.perms.allowed("agents")
                            and svc.perms.allowed("monitor" if op == "metrics" else "apps"))

                task = await run_in_threadpool(submit, text, remote_guard=guard)
                t = agentctl._row(task)
            else:
                t = await run_in_threadpool(agentctl.start, text, agent)
        except ValueError as exc:
            raise ApiError(400, str(exc))
        svc.history.add("task_started", device=s["device_name"], detail=t["title"][:100])
        return t

    @app.post("/api/tasks/{tid}/ticket")
    async def task_ticket(req: Request, tid: str):
        s = session(req, "agents", mutate=True)
        b = await body(req)
        p = await run_in_threadpool(agentctl.resolve_output, tid[:64], str(b.get("name") or ""))
        if not p:
            raise ApiError(404, "no such output file")
        return {"ticket": svc.transfers.ticket(("file", str(p), s["id"], s["device_id"]))}

    @app.post("/api/tasks/{tid}/{action}")
    async def task_control(req: Request, tid: str, action: str):
        session(req, "agents", mutate=True)
        b = await body(req)
        try:
            done = await run_in_threadpool(agentctl.control, tid[:64], action, str(b.get("note") or ""))
        except ValueError as exc:
            raise ApiError(400, str(exc))
        return {"ok": bool(done)}

    # ── notifications (Stage 5) ──────────────────────────────────────────────
    @app.get("/api/notifications")
    async def notifications(req: Request):
        session(req)
        return {"notifications": list(svc.hub.notifications)[::-1], "prefs": svc.cfg()["notify"]}

    @app.post("/api/notifications/prefs")
    async def notify_prefs(req: Request):
        session(req, mutate=True)
        b = await body(req)
        from remote import settings as st
        prefs = {k: bool(v) for k, v in (b.get("prefs") or {}).items() if k in st.DEFAULT_NOTIFY}
        return {"prefs": st.save(notify=prefs)["notify"]}

    # ── power (Stage 3) ──────────────────────────────────────────────────────
    @app.get("/api/power")
    async def power_info(req: Request):
        session(req, "power")
        from remote.netinfo import mac_addresses
        return {"actions": powerctl.ACTIONS, "macs": await run_in_threadpool(mac_addresses),
                "note": "When the PC is fully off NEXUS is not running, so it cannot receive commands. "
                        "Wake-on-LAN needs BIOS/UEFI + network-adapter support and a device on the "
                        "home network to send the magic packet — see the setup guide."}

    @app.post("/api/power")
    async def power(req: Request):
        s = session(req, "power", mutate=True)
        b = await body(req)
        action = str(b.get("action") or "")
        if action not in powerctl.ACTIONS:
            raise ApiError(400, "unknown power action")
        if action in powerctl.DISRUPTIVE:
            confirms.check(s["id"], "power", b, powerctl.ACTIONS[action] + "?")
        svc.history.add("power", device=s["device_name"], detail=action)
        res = await run_in_threadpool(svc.power_action, action)
        return JSONResponse(res, status_code=200 if res["ok"] else 422)

    # ── clipboard (Stage 5) ──────────────────────────────────────────────────
    @app.get("/api/clipboard")
    async def clipboard_get(req: Request, force: int = 0):
        session(req, "clipboard")
        text, refused = await run_in_threadpool(clip.read_pc)
        if refused:
            return {"text": "", "withheld": refused}
        why = clip.sensitive_reason(text)
        if why and not force:
            return {"text": "", "withheld": why, "can_force": True}
        return {"text": text}

    @app.post("/api/clipboard")
    async def clipboard_set(req: Request):
        s = session(req, "clipboard", mutate=True)
        b = await body(req, 200_000)
        text = str(b.get("text") or "")
        if not text:
            raise ApiError(400, "nothing to copy")
        await run_in_threadpool(clip.write_pc, text)
        svc.clipboard.note_written(text)
        svc.history.add("clipboard_to_pc", device=s["device_name"], detail=f"{len(text)} chars")
        return ok()

    # ── devices ──────────────────────────────────────────────────────────────
    @app.get("/api/devices")
    async def devices(req: Request):
        s = session(req)
        return {"me": s["device_id"], "devices": [{k: d[k] for k in ("id", "name", "paired", "last_seen", "fingerprint")}
                                                  for d in svc.devices.all()]}

    # ── WebSocket: realtime channel ─────────────────────────────────────────
    @app.websocket("/ws")
    async def ws_endpoint(ws: WebSocket):
        host = getattr(ws.client, "host", "") or ""
        origin = ws.headers.get("origin", "")
        hosthdr = ws.headers.get("host", "")
        if not svc.client_ok(host) or (origin and origin.split("://", 1)[-1] != hosthdr):
            await ws.close(code=4003)
            return
        await ws.accept()
        try:
            first = await asyncio.wait_for(ws.receive_json(), timeout=10)
        except Exception:
            await ws.close(code=4001)
            return
        tok = str(first.get("token") or "") if isinstance(first, dict) else ""
        s = svc.sessions.validate(tok)
        if first.get("type") != "auth" or not s or not svc.devices.get(s["device_id"]):
            await ws.close(code=4001)
            return
        if svc.hub.loop is None:
            svc.hub.loop = asyncio.get_running_loop()      # in-process test clients
        client = Client(s, ws)
        client.token = tok
        svc.hub.add(client)
        s["ws"] = s.get("ws", 0) + 1
        svc.history.add("connected", device=s["device_name"], addr=host)
        svc.emit("sessions")
        svc.hub.notify("connection", "Phone connected", f"{s['device_name']} is connected to NEXUS")
        await ws.send_json({"type": "hello", "session": s["id"], "permissions": svc.perms.snapshot(),
                            "assistant": svc.bridge.snapshot()})
        writer = asyncio.create_task(_writer(client))
        try:
            await _reader(client)
        except WebSocketDisconnect:
            pass
        except Exception as exc:
            print(f"[Remote] websocket error: {exc!r}")
        finally:
            writer.cancel()
            svc.client_gone(client)

    async def _writer(client: Client):
        ws, s = client.ws, client.session
        try:
            while True:
                try:
                    msg = await asyncio.wait_for(client.queue.get(), timeout=15)
                except asyncio.TimeoutError:
                    if not svc.sessions.validate(client.token, touch=False):
                        await ws.close(code=4001)
                        return
                    continue
                if isinstance(msg, tuple):
                    kind, payload = msg
                    data = (b"\x01" if kind == "audio" else b"\x02") + payload
                    await ws.send_bytes(data)
                    s["bytes_out"] += len(data)
                else:
                    text = json.dumps(msg, separators=(",", ":"), default=str)
                    await ws.send_text(text)
                    s["bytes_out"] += len(text)
                client.sent += 1
        except (asyncio.CancelledError, WebSocketDisconnect, RuntimeError):
            pass
        except Exception as exc:
            print(f"[Remote] writer stopped: {exc!r}")

    async def _reader(client: Client):
        ws, s = client.ws, client.session
        while True:
            msg = await asyncio.wait_for(ws.receive(), timeout=45)
            if msg.get("type") == "websocket.disconnect":
                return
            if not svc.sessions.validate(client.token):
                await ws.close(code=4001)
                return
            if msg.get("bytes") is not None:
                data = msg["bytes"]
                s["bytes_in"] += len(data)
                if len(data) > 1 + 32000 or not data:
                    continue
                if data[0] == 0x11 and svc.perms.allowed("chat"):
                    if svc.audio_rate.allow(s["id"]):
                        svc.bridge.feed_audio(data[1:])
                continue
            text = msg.get("text") or ""
            s["bytes_in"] += len(text)
            if len(text) > 16000:
                continue
            try:
                m = json.loads(text)
            except ValueError:
                continue
            if not isinstance(m, dict):
                continue
            seq = m.get("seq")
            if not isinstance(seq, int) or seq <= client.seq_in:
                continue                           # replayed or out-of-order: ignored
            client.seq_in = seq
            try:
                reply = await svc.handle_ws(client, m)
            except PermissionDenied as exc:
                reply = {"type": "error", "error": "permission", "capability": exc.capability}
            except (InputError, ValueError) as exc:
                reply = {"type": "error", "error": str(exc)}
            if reply:
                reply.setdefault("re", seq)
                client.offer(reply)

    return app
