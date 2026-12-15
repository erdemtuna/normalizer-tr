import zipfile
from pathlib import Path


def wheel(output: Path) -> Path:
    candidates = list((output / "packages").glob("normalizer_tr-*.whl"))
    if len(candidates) != 1:
        raise RuntimeError("expected one authoritative wheel")
    return inspect_wheel(candidates[0])


def inspect_wheel(path: Path) -> Path:
    with zipfile.ZipFile(path) as archive:
        names = archive.namelist()
        if any(
            name.startswith("integrations/") or name.endswith((".pt", ".wav"))
            for name in names
        ):
            raise RuntimeError("wheel includes engine/model assets")
        if not any("LICENSE-UNICODE" in name for name in names) or not any(
            "THIRD_PARTY_NOTICES" in name for name in names
        ):
            raise RuntimeError("compiled dependency/owned notices are absent")
        metadata = archive.read(
            next(name for name in names if name.endswith("/METADATA"))
        ).decode()
        if (
            "Requires-Dist: torch" in metadata
            or "Requires-Dist: huggingface" in metadata
        ):
            raise RuntimeError("wheel depends on engine packages")
        identity = archive.read("normalizer_tr/__init__.py").decode()
        if "LEGACY_RULESET_ID" in identity or "ruleset_id" in identity:
            raise RuntimeError("removed selector remains in the wheel facade")
    return path
