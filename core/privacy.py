"""Credential transformation and best-effort redaction at diagnostic boundaries."""
import re
import sys
from collections import deque

from core import secretstore

_NAMES = re.compile(r"(?:^|_)(?:api_?key|key|token|password|passwd|secret|access_token|refresh_token|authorization|private_key)$", re.I)
_PREFIX = re.compile(r"(?i)(?:AIza|AQ\.|sk-(?:proj-)?|dpapi1:|aead1:)[a-z0-9_+/=.-]{14,}")
_FIELD = re.compile(r"""(?i)((?:\b[a-z0-9_-]{0,64}(?:api[_-]?key|token|password|secret)|\bkey|authorization)["']?\s*[:=]\s*["']?(?:bearer\s+)?|bearer\s+)[^"'\s,&;}\]]+""")
_known = deque(maxlen=64)


def redact(text):
    value = str(text)
    for secret in tuple(_known):
        value = value.replace(secret, "[redacted]")
    return _FIELD.sub(r"\1[redacted]", _PREFIX.sub("[redacted]", value))


class DiagnosticStream:
    def __init__(self, stream):
        self.stream = stream

    def write(self, text):
        self.stream.write(redact(text))
        return len(text)

    def __getattr__(self, key):
        return getattr(self.stream, key)


def install():
    for name in ("stdout", "stderr"):
        stream = getattr(sys, name)
        if stream and not isinstance(stream, DiagnosticStream):
            setattr(sys, name, DiagnosticStream(stream))


def credentials(data, *, writing=False, path=()):
    """Transform a copy. Never let an unreadable credential become an empty write."""
    if isinstance(data, dict):
        return {k: credentials(v, writing=writing, path=path + (k,)) for k, v in data.items()}
    if isinstance(data, list):
        return [credentials(v, writing=writing, path=path + (str(i),)) for i, v in enumerate(data)]
    if not path or not isinstance(data, str) or not data or not _NAMES.search(path[-1]):
        return data
    name = ".".join(path)
    if secretstore.is_protected(data):
        raw = secretstore.reveal(data, name)
        if not raw:
            raise RuntimeError("A protected setting is unavailable to this account. Settings were preserved.")
    else:
        raw = data
    if len(raw) >= 10 and raw not in _known:
        _known.append(raw)
    if not writing:
        return raw
    if secretstore.is_protected(data):
        return data
    if sys.platform != "win32":
        return raw
    protected = secretstore.protect(raw, name)
    if not secretstore.is_protected(protected) or secretstore.reveal(protected, name, cache=False) != raw:
        raise RuntimeError("Windows credential protection unavailable. Settings were not saved.")
    return protected
