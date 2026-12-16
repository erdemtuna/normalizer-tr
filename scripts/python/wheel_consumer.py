"""Standalone installed-wheel consumer. No repository imports or source path.

Run as `python -I scripts/python/wheel_consumer.py <output>` in an environment
holding only the wheel. Registry verification reads this file from the release
tag under verification, so it must import only the standard library and the
installed `normalizer_tr`.
"""

import argparse
import hashlib
import importlib.util
import json
import platform
import socket
import sys
from pathlib import Path
from typing import NoReturn

POLICIES = ("preserve", "reject", "fallback")
# The registry verifier reads this path and creates its directory.
REPORT = Path("reports", "python-consumer.json")
FALLBACKS = 2
PRIMARY_READINGS = (
    ("1 234,50TL", "bin iki yüz otuz dört Türk lirası elli kuruş"),
    ("5°C", "beş derece Santigrat"),
    ("ABC", "ABC"),
    ("tarih 03/04/2026", "tarih üç Nisan iki bin yirmi altı"),
    ("CHP ve AKP", "ce he pe ve a ke pe"),
    ("SGK'ya", "se ge kaya"),
    ("PDF'ten", "pe de eften"),
    ("CHP,AKP:", "ce he pe,a ke pe:"),
    ("Claude'a", "kloda"),
    ("ChatGPT", "çet ci pi ti"),
    ("GitHub Copilot", "git hab ko paylıt"),
    ("25kg;CHP,AKP", "yirmi beş kilogram;ce he pe,a ke pe"),
    ("Claude,Hugging Face,UNKNOWN", "Claude,Hugging Face,UNKNOWN"),
    ("90 km/sa", "doksan kilometre saat"),
    ("600 TL'dir", "altı yüz Türk lirasıdır"),
    ("2026/12/31", "otuz bir Aralık iki bin yirmi altı"),
    ("13:00-17:00 arasında", "on üç ile on yedi arasında"),
    ("2 x 5kg", "iki çarpı beş kilogram"),
    ("adres No:5 2 x 3 Kat:3", "adres numara beş iki çarpı üç kat üç"),
)


def _network_disabled(*_args: object, **_kwargs: object) -> NoReturn:
    raise RuntimeError("network disabled for consumer")


def consume(output: Path) -> None:
    # The wheel is installed only in the consumer environment.
    import normalizer_tr  # noqa: PLC0415 - optional outside the consumer environment
    from normalizer_tr import _native  # noqa: PLC0415 - optional outside the consumer environment

    if (
        importlib.util.find_spec("torch") is not None
        or importlib.util.find_spec("huggingface_hub") is not None
    ):
        raise RuntimeError("fresh binding consumer must not require engine packages")
    if "site-packages" not in normalizer_tr.__file__:
        raise RuntimeError("consumer imported source tree instead of installed wheel")
    # Poison socket construction for the rest of this consumer process.
    socket.socket = _network_disabled  # type: ignore[misc, assignment]
    normalizer = normalizer_tr.Normalizer()
    if normalizer.normalize("25 TL").normalized_text != "yirmi beş Türk lirası":
        raise RuntimeError("installed-wheel IO differs")
    for policy in POLICIES:
        for text, expected in PRIMARY_READINGS:
            result = normalizer.normalize(text, ambiguity_policy=policy)
            if (
                result.normalized_text != expected
                or not result.complete
                or result.fallback_used
            ):
                raise RuntimeError("installed-wheel primary policy contract differs")
    fallback = normalizer.normalize("AB12; hello🙂", ambiguity_policy="fallback")
    if (
        fallback.normalized_text != "a be bir iki; hello gülümseyen yüz"
        or not fallback.complete
        or fallback.issues
        or not fallback.fallback_used
        or len(fallback.fallbacks) != FALLBACKS
    ):
        raise RuntimeError("installed-wheel fallback IO differs")
    if hasattr(normalizer_tr, "LEGACY_RULESET_ID"):
        raise RuntimeError("removed public selector is still exported")
    native = Path(_native.__file__)
    report = {
        "normalizer_id": normalizer.normalizer_id,
        "native_sha256": hashlib.sha256(native.read_bytes()).hexdigest(),
        "python": platform.python_version(),
        "implementation": platform.python_implementation(),
        "executable": str(Path(sys.executable).resolve()),
        "native_path": str(native.resolve()),
        "build_version": normalizer_tr.BUILD_VERSION,
        "import_path": str(Path(normalizer_tr.__file__).resolve()),
        "network_used": False,
        "engine_required": False,
    }
    with (output / REPORT).open("x", encoding="utf-8") as stream:
        json.dump(report, stream, ensure_ascii=False, indent=2)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    consume(parser.parse_args().output)


if __name__ == "__main__":
    main()
