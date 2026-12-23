"""NEXUS Voice Lock — owner-only voice.

Speaker VERIFICATION (is this the enrolled owner?) in front of the existing
speech RECOGNITION (what was said). Everything runs locally; nothing in this
package sends audio or voiceprints anywhere.

    features.py   Kaldi log-Mel features (NumPy)
    embedder.py   speaker-embedding model (ONNX; optional SpeechBrain ECAPA)
    models.py     model files, integrity check, first-run download
    quality.py    recording checks, silence trimming, one-voice check
    profile.py    the owner's profile: build, calibrate, score, encrypted store
    antispoof.py  replay / channel / optional ML spoof checks
    verifier.py   one accept / reject / need-more decision
    gate.py       per-utterance gate between the microphone and the provider
    auth.py       Windows Hello / recovery PIN for protected changes
    runtime.py    process-wide service tying it together
    settings.py   preferences (levels, toggles)

See docs/VOICE_LOCK.md.
"""
