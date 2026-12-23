"""Measure NEXUS Voice Lock on REAL recordings — the only honest accuracy test.

    python tools/voicelock_eval.py <folder> [--owner NAME] [--levels balanced,strict,maximum]
                                   [--impostors FOLDER] [--fakes FOLDER] [--out report.md]

<folder> holds one sub-folder per speaker with at least 8 recordings
(.wav/.flac/.mp3/.m4a, any sample rate), e.g.

    voices/me/01.wav ... 12.wav        <- record yourself: English, Urdu, mixed
    voices/brother/01.wav ...           <- family members / friends (with consent)

Without --owner every speaker takes a turn as the owner. The first 6
recordings of the owner build the profile (exactly as the enrollment wizard
does); the rest are streamed through the real gate, model and anti-spoofing
as live speech. Every other speaker's recordings are streamed as impostors.

Extra conditions are derived from the owner's held-out recordings:
    quiet        -15 dB with room noise
    other_mic    telephone band (300-3400 Hz) + noise: a very different mic
    overlap      another speaker at the same level, simultaneously
    tv           another speaker 10 dB lower underneath (background TV)
    loudspeaker  played back through a simulated small speaker (replay)
    exact_replay the same recording again after it was accepted

--fakes FOLDER: recordings of synthetic / cloned versions of the owner's
voice (owner must be given with --owner) are streamed as impostors.

Numbers are counts of utterances; nothing is extrapolated.
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from core.voicelock import profile as P  # noqa: E402
from core.voicelock import runtime as R  # noqa: E402
from core.voicelock.settings import VoiceLockSettings  # noqa: E402

SR = 16000
EXT = {".wav", ".flac", ".mp3", ".m4a", ".ogg", ".webm"}


def load(path: Path) -> np.ndarray:
    import av
    with av.open(str(path)) as c:
        r = av.AudioResampler(format="flt", layout="mono", rate=SR)
        out = []
        for fr in c.decode(audio=0):
            for y in r.resample(fr):
                out.append(y.to_ndarray().reshape(-1))
    x = np.concatenate(out).astype(np.float32) if out else np.zeros(0, np.float32)
    return x


def speakers(folder: Path, limit: int = 12) -> dict:
    out = {}
    for d in sorted(p for p in folder.iterdir() if p.is_dir()):
        files = sorted(f for f in d.iterdir() if f.suffix.lower() in EXT)
        if files:
            out[d.name] = [load(f) for f in files[:limit]]
    return out


def _sil(s):
    return (np.random.default_rng(3).standard_normal(int(s * SR)) * 1e-4).astype(np.float32)


def stream(vl, x, seconds=6.0, keep_memory=False):
    """Feed audio through a fresh gate exactly as the microphone path does.
    The replay memory is cleared first (derived conditions reuse the same
    recording, which would otherwise count as a replay) unless keep_memory."""
    if not keep_memory:
        vl.antispoof.forget()
    g = vl.make_gate("eval")
    from core.voice.vad import SpeechDetector
    vad = SpeechDetector(SR, "medium", use_spectrum=True)      # the live VAD
    x = np.concatenate([_sil(0.3), x[: int(seconds * SR)], _sil(1.0)])
    verdicts, accepted, first_ms = [], False, None
    t = 1000.0
    for i in range(0, x.size - 319, 320):
        blk = x[i:i + 320]
        pcm = (np.clip(blk, -1, 1) * 32767).astype("<i2").tobytes()
        _, ev = g.push(pcm, vad.process(blk), t)
        end = time.monotonic() + 3
        while g._inflight and time.monotonic() < end:
            time.sleep(0.001)
        for e in ev:
            if e.kind == "verified":
                accepted = True
                if first_ms is None:
                    first_ms = (t - e.t_onset) * 1000
            if e.verdict is not None and e.kind in ("verified", "rejected", "takeover"):
                verdicts.append(e.verdict)
        t += 0.02
    return accepted, verdicts, first_ms


def _bandpass(x, lo, hi):
    X = np.fft.rfft(x)
    f = np.fft.rfftfreq(x.size, 1 / SR)
    X[(f < lo) | (f > hi)] *= 0.03
    return np.fft.irfft(X, x.size).astype(np.float32)


def quiet(x):
    return (x * 0.18 + np.random.default_rng(1).standard_normal(x.size).astype(np.float32) * 0.003)


def other_mic(x):
    y = _bandpass(x, 300, 3400)
    return y + np.random.default_rng(2).standard_normal(x.size).astype(np.float32) * 0.004


def loudspeaker(x):
    y = _bandpass(x, 250, 6000)
    X = np.fft.rfft(y)
    f = np.fft.rfftfreq(y.size, 1 / SR)
    X *= 1 + 1.5 * np.exp(-((f - 1200) / 300) ** 2)     # small-driver resonance
    y = np.fft.irfft(X, y.size).astype(np.float32)
    h = np.zeros(int(0.25 * SR), np.float32)
    h[0] = 1.0
    idx = np.random.default_rng(4).integers(80, h.size, 30)
    h[idx] = np.random.default_rng(5).uniform(-0.15, 0.15, 30)  # room
    y = np.convolve(y, h)[: y.size]
    return (y / max(np.abs(y).max(), 1e-9) * np.abs(x).max()).astype(np.float32)


def mix(a, b, gain):
    n = min(a.size, b.size)
    return (a[:n] + gain * b[:n] * (np.sqrt(np.mean(a[:n] ** 2)) / max(np.sqrt(np.mean(b[:n] ** 2)), 1e-9))).astype(np.float32)


def run(spk: dict, owners: list, levels: list, fakes: list | None = None) -> dict:
    from core.voicelock.embedder import get_embedder
    emb = get_embedder()
    cohort = P.load_cohort(emb.model_key)
    res: dict = {}
    for level in levels:
        rows: dict = {}

        def add(cond, ok):
            a = rows.setdefault(cond, [0, 0])
            a[0] += int(ok)
            a[1] += 1
        lat, verify_ms = [], []
        for owner in owners:
            utts = spk[owner]
            if len(utts) < 8:
                continue
            vl = R.VoiceLock()
            vl.log = lambda m: None
            vl.embedder, vl.model_state = emb, "ready"
            vl.profile = P.build(utts[:6], emb, cohort)
            vl.enrolled = True
            vl.settings = VoiceLockSettings(level=level)
            vl._ensure_worker()
            others = [o for o in spk if o != owner]
            for j, x in enumerate(utts[6:]):
                ok, vs, ms = stream(vl, x)
                add("owner (accepted)", ok)
                if ms is not None:
                    lat.append(ms)
                verify_ms += [v.ms for v in vs]
                add("owner quiet (accepted)", stream(vl, quiet(x))[0])
                add("owner other mic (accepted)", stream(vl, other_mic(x))[0])
                if others:
                    o = spk[others[j % len(others)]][-1]
                    add("owner + other at once (accepted)", stream(vl, mix(x, o, 1.0))[0])
                    add("owner over TV -10 dB (accepted)", stream(vl, mix(x, o, 0.32))[0])
                add("loudspeaker replay of owner (accepted)", stream(vl, loudspeaker(x))[0])
                if ok:
                    vl.antispoof.forget()
                    stream(vl, x)
                    add("exact replay of accepted command (accepted)", stream(vl, x, keep_memory=True)[0])
            for o in others:
                for x in spk[o][6:10]:
                    add("other speaker (accepted)", stream(vl, x)[0])
                vl.antispoof.forget()
                add("other speaker says wake phrase (accepted)",
                    bool((v := vl.verify_wake(spk[o][-1][: int(1.6 * SR)])) and v.accepted))
            add("owner wake phrase (accepted)",
                bool((v := vl.verify_wake(utts[-1][: int(1.6 * SR)])) and v.accepted))
            for x in (fakes or []):
                add("synthetic/cloned owner voice (accepted)", stream(vl, x)[0])
        res[level] = {"rows": rows,
                      "owner_onset_to_verdict_ms": _stats(lat),
                      "verify_compute_ms": _stats(verify_ms),
                      "device": getattr(emb, "device", "")}
    return res


def _stats(a):
    a = np.asarray(a, float)
    if not a.size:
        return {}
    return {"median": round(float(np.median(a))), "p90": round(float(np.percentile(a, 90))),
            "max": round(float(a.max())), "n": int(a.size)}


def report(res: dict, title: str) -> str:
    lines = [f"# {title}", ""]
    for level, r in res.items():
        lines.append(f"## {level.upper()}")
        lines.append("")
        lines.append("| condition | accepted | of | rate |")
        lines.append("|---|---:|---:|---:|")
        for cond, (k, n) in r["rows"].items():
            lines.append(f"| {cond} | {k} | {n} | {100 * k / max(n, 1):.1f}% |")
        lines.append("")
        lines.append(f"Owner speech onset → verdict: {r['owner_onset_to_verdict_ms']}  ")
        lines.append(f"Verification compute per call: {r['verify_compute_ms']} ({r['device']})")
        lines.append("")
    return "\n".join(lines)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("folder")
    ap.add_argument("--owner")
    ap.add_argument("--levels", default="balanced,strict,maximum")
    ap.add_argument("--fakes")
    ap.add_argument("--max-owners", type=int, default=0)
    ap.add_argument("--out")
    a = ap.parse_args(argv)
    spk = speakers(Path(a.folder))
    owners = [a.owner] if a.owner else list(spk)
    if a.max_owners:
        owners = owners[: a.max_owners]
    fakes = None
    if a.fakes:
        fakes = [load(f) for f in sorted(Path(a.fakes).iterdir()) if f.suffix.lower() in EXT]
    t0 = time.time()
    res = run(spk, owners, a.levels.split(","), fakes)
    text = report(res, f"Voice Lock evaluation — {a.folder} ({len(spk)} speakers, "
                       f"{len(owners)} as owner, {time.time() - t0:.0f} s)")
    print(text)
    if a.out:
        Path(a.out).write_text(text, encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
