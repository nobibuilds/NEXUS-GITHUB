"""Offline release inventory. Run after Build-Windows.ps1 from the repository root."""
import ast
import hashlib
import json
import re
import tempfile
from pathlib import Path

import cv2
import numpy as np
from actions import file_controller as files
from core.action_loader import discover_actions
from main import TOOL_DECLARATIONS


def audit():
    root = Path(__file__).resolve().parents[1]
    dirs = "core actions dashboard providers plugins agents gui memory config locales models".split()
    code = list(root.glob("*.py"))
    for folder in dirs:
        code.extend((root / folder).rglob("*.py"))
    banned = re.compile(r"gesture[_ -]?(mouse|control|recogn|calibrat)|hand[_ -]?(landmark|tracking|gesture)|pinch[_ -]?(click|drag)|\b(from|import) mediapipe", re.I)
    for path in code:
        source = path.read_text(encoding="utf-8-sig")
        ast.parse(source, filename=str(path))
        assert not banned.search(source), path
    for name in ("requirements.txt", "packaging/windows/build-lock.txt"):
        assert "mediapipe" not in (root/name).read_text().lower()
    manifest = json.loads((root/"dist/NEXUS-manifest.json").read_text())
    dist = root/"dist/NEXUS"
    assert set(manifest) == {p.relative_to(dist).as_posix() for p in dist.rglob("*") if p.is_file()}
    for name, digest in manifest.items():
        assert not banned.search(name) and "mediapipe" not in name.lower(), name
        with (dist/name).open("rb") as f:
            assert hashlib.file_digest(f, "sha256").hexdigest() == digest, name
    # Module names are also stored inside PyInstaller, invisible in the folder manifest.
    from PyInstaller.archive.readers import CArchiveReader
    archive = CArchiveReader(str(dist/"NEXUS.exe"))
    modules = archive.open_embedded_archive("PYZ.pyz").toc
    for module in list(archive.toc) + list(modules):
        assert "mediapipe" not in module.lower() and not banned.search(module), module
    assert {"core.table_files","gui.vision_page","actions.image_objects"} <= set(modules)
    print(f"Checked {len(modules)} embedded Python module names including retained Vision code.")
    from gui.windows_setup import provider_settings
    from providers import registry
    for name in ("OpenAI","Ollama"):
        profile = provider_settings(name, "fixture" if name=="OpenAI" else "", "test-model")["providers"]
        for adapter in profile["pipeline"].values():
            if adapter:
                assert registry.get_declaration(adapter)
                assert not registry.missing_fields(adapter,profile["creds"].get(adapter,{}))
    assert provider_settings("Gemini Live","fixture","")["providers"]["mode"]=="gemini"
    print("Validated setup configuration shapes for Gemini, OpenAI and Ollama without live requests.")
    inline = {decl["name"] for decl in TOOL_DECLARATIONS}
    actions = discover_actions(root/"actions", inline)
    assert len(actions.names()) == 26 and len(inline) == 8
    assert all(record.valid for record in actions._all_records)
    print(f"{len(code)} Python files parsed. {len(manifest)} distribution hashes matched.")
    print("No hand-control matches in scanned source, dependencies or packaged paths.")
    print("File actions:", ", ".join(sorted(actions.names())))
    print("Inline:", ", ".join(sorted(inline)))
    models = dist/"_internal/models/face"
    face = cv2.FaceDetectorYN.create(str(next(models.glob("face_detection*.onnx"))),"",(320,320))
    assert face.detect(np.zeros((320,320,3), np.uint8))[1] is None
    encoder = cv2.FaceRecognizerSF.create(str(next(models.glob("face_recognition*.onnx"))),"")
    features = encoder.feature(np.zeros((112,112,3), np.uint8))
    assert features.size and np.isfinite(features).all()
    print("Blank image: YuNet no faces, SFace finite vector length", features.size)
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp)
        files.create_file(tmp,"alpha.txt","sample")
        assert "sample" in files.read_file(tmp,"alpha.txt")
        files.rename_file(tmp,"alpha.txt","beta.txt")
        assert not (path/"alpha.txt").exists() and (path/"beta.txt").read_text()=="sample"
        (path/"sub").mkdir()
        files.copy_file(tmp,"beta.txt",str(path/"sub"))
        assert (path/"sub/beta.txt").read_text()=="sample" and (path/"beta.txt").exists()
        print("Temporary file create, read, rename and copy verified on disk.")


if __name__ == "__main__":
    audit()
