"""remote/permissions.py — the one place that decides what a phone may do.

Every API route and WebSocket message names the capability it needs; this
manager answers from the owner's settings at the moment of the request, so
switching a capability off on the desktop takes effect on the next message —
no reconnect, no cached grant.
"""
from __future__ import annotations

from remote import settings

CAPABILITIES = tuple(settings.DEFAULT_PERMISSIONS)


class PermissionDenied(Exception):
    def __init__(self, capability: str):
        super().__init__(capability)
        self.capability = capability


class PermissionManager:
    def __init__(self, on_change=None):
        self._on_change = on_change

    def snapshot(self) -> dict:
        return dict(settings.load()["permissions"])

    def allowed(self, capability: str) -> bool:
        if capability not in CAPABILITIES:
            return False                      # unknown capability: never
        cfg = settings.load()
        return bool(cfg["enabled"] and cfg["permissions"].get(capability))

    def require(self, capability: str) -> None:
        if not self.allowed(capability):
            raise PermissionDenied(capability)

    def set(self, capability: str, value: bool) -> dict:
        if capability not in CAPABILITIES:
            raise KeyError(capability)
        snap = settings.save(permissions={capability: bool(value)})["permissions"]
        if self._on_change:
            try:
                self._on_change(capability, bool(value))
            except Exception as exc:          # never let a listener break a setting
                print(f"[Remote] permission listener failed: {exc}")
        return snap

    def set_many(self, values: dict) -> dict:
        snap = None
        for k, v in values.items():
            snap = self.set(k, v)
        return snap or self.snapshot()
