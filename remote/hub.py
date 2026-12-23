"""remote/hub.py — fan-out of events to connected phones.

Every connected WebSocket gets its own BOUNDED queue. A phone on a slow mobile
link can never make the desktop wait or grow memory: when its queue is full,
droppable messages (screen frames, telemetry, audio) are discarded oldest
first, and the important ones (chat, notifications, task changes) are kept.

Thread-safety: publish() may be called from any thread (Qt, voice loop, task
workers). It hands the message to the server loop with call_soon_threadsafe.
"""
from __future__ import annotations

import asyncio
import itertools
import threading
import time
from collections import deque

DROPPABLE = {"screen", "telemetry", "audio", "stream", "pong", "levels"}
NOTIFY_CATEGORIES = ("task_done", "reminders", "app_errors", "health", "downloads",
                     "research", "connection", "failures")
_ids = itertools.count(1)


class Client:
    def __init__(self, session: dict, ws, topics: set[str] | None = None, maxsize: int = 64):
        self.session = session
        self.ws = ws
        self.topics = set(topics or ())       # optional streams: screen, audio, telemetry
        self.queue: asyncio.Queue = asyncio.Queue(maxsize=maxsize)
        self.connected = time.time()
        self.seq_in = 0
        self.sent = 0
        self.dropped = 0

    def offer(self, msg) -> None:
        kind = msg.get("type") if isinstance(msg, dict) else msg[0]
        if self.queue.full():
            # Make room by dropping the oldest droppable item, if any.
            items = []
            dropped = False
            while not self.queue.empty():
                it = self.queue.get_nowait()
                k = it.get("type") if isinstance(it, dict) else it[0]
                if not dropped and k in DROPPABLE:
                    dropped = True
                    self.dropped += 1
                    continue
                items.append(it)
            for it in items:
                self.queue.put_nowait(it)
            if self.queue.full():
                if kind in DROPPABLE:
                    self.dropped += 1
                    return
                self.queue.get_nowait()       # last resort: lose the oldest
                self.dropped += 1
        self.queue.put_nowait(msg)


class Hub:
    def __init__(self, notify_prefs=None, history: int = 200):
        self.loop: asyncio.AbstractEventLoop | None = None
        self._clients: set[Client] = set()
        self._lock = threading.Lock()
        self.notifications: deque = deque(maxlen=history)
        self.chat: deque = deque(maxlen=history)
        self._notify_prefs = notify_prefs or (lambda: {})
        self.listeners: list = []             # desktop-side observers (GUI)

    # ── clients ──────────────────────────────────────────────────────────────
    def add(self, client: Client) -> None:
        with self._lock:
            self._clients.add(client)

    def remove(self, client: Client) -> None:
        with self._lock:
            self._clients.discard(client)

    def clients(self) -> list[Client]:
        with self._lock:
            return list(self._clients)

    def wants(self, topic: str) -> bool:
        return any(topic in c.topics for c in self.clients())

    # ── publishing ───────────────────────────────────────────────────────────
    def publish(self, msg, topic: str | None = None, device_id: str | None = None) -> None:
        """Thread-safe. `msg` is a JSON dict, or a (kind, bytes) tuple for binary
        frames. `topic` limits delivery to clients subscribed to it."""
        loop = self.loop
        if loop is None or loop.is_closed():
            return

        def deliver():
            for c in self.clients():
                if topic and topic not in c.topics:
                    continue
                if device_id and c.session.get("device_id") != device_id:
                    continue
                c.offer(msg)
        try:
            running = asyncio.get_running_loop()
        except RuntimeError:
            running = None
        try:
            if running is loop:
                deliver()
            else:
                loop.call_soon_threadsafe(deliver)
        except RuntimeError:
            pass

    def chat_event(self, msg: dict) -> None:
        msg = {"type": "chat", "ts": time.time(), **msg}
        if msg.get("final", True):
            self.chat.append(msg)
        self.publish(msg)

    def notify(self, category: str, title: str, body: str = "", level: str = "info", data=None) -> dict | None:
        if category not in NOTIFY_CATEGORIES:
            category = "failures" if level == "error" else "app_errors"
        note = {"type": "notification", "id": next(_ids), "ts": time.time(),
                "category": category, "title": str(title)[:120], "body": str(body)[:600],
                "level": level, "data": data or {}}
        self.notifications.append(note)
        prefs = self._notify_prefs() or {}
        note = dict(note, push=bool(prefs.get(category, True)))
        self.publish(note)
        for fn in list(self.listeners):
            try:
                fn(note)
            except Exception:
                pass
        return note

    def stats(self) -> dict:
        cs = self.clients()
        return {"connections": len(cs), "dropped": sum(c.dropped for c in cs),
                "sent": sum(c.sent for c in cs)}
