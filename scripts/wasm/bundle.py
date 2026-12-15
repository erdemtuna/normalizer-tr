"""Build the browser bundle and enforce its compressed size budget."""

import gzip
import os
import shutil
import subprocess
import tomllib
from pathlib import Path

from scripts.common import ROOT

TARGET = "wasm32-unknown-unknown"
PROFILE = "wasm-release"
BINDING = ROOT / "bindings" / "wasm"
GZIP_BUDGET = 512 * 1024
RUNTIME_FILES = (
    "index.mjs",
    "runtime.mjs",
    "generated/normalizer_tr.js",
    "generated/normalizer_tr_bg.wasm",
)


def build_bundle(binder: str, target_dir: Path, bundle: Path) -> None:
    lock = tomllib.loads((ROOT / "Cargo.lock").read_text(encoding="utf-8"))
    (version,) = [
        package["version"]
        for package in lock["package"]
        if package["name"] == "wasm-bindgen"
    ]
    actual = subprocess.check_output([binder, "--version"], text=True).strip()
    if actual != f"wasm-bindgen {version}":
        raise RuntimeError(f"Expected wasm-bindgen {version}, got {actual}")
    subprocess.run(
        [
            "cargo",
            "build",
            "--locked",
            "-p",
            "normalizer-tr-wasm",
            "--target",
            TARGET,
            "--target-dir",
            str(target_dir),
            "--profile",
            PROFILE,
        ],
        cwd=ROOT,
        check=True,
    )
    subprocess.run(
        [
            binder,
            str(target_dir / TARGET / PROFILE / "normalizer_tr_wasm.wasm"),
            "--target",
            "web",
            "--out-dir",
            str(bundle / "generated"),
            "--out-name",
            "normalizer_tr",
            "--remove-name-section",
            "--remove-producers-section",
        ],
        check=True,
    )
    for name in ("index.mjs", "index.d.mts", "runtime.mjs"):
        shutil.copyfile(BINDING / "js" / name, bundle / name)


def check_size(bundle: Path) -> None:
    rows: list[tuple[str, int, int]] = []
    for name in RUNTIME_FILES:
        content = (bundle / name).read_bytes()
        rows.append((name, len(content), len(gzip.compress(content, compresslevel=9))))
    raw = sum(row[1] for row in rows)
    compressed = sum(row[2] for row in rows)
    report = "\n".join(
        [
            "## WASM runtime size",
            "",
            "| File | Raw bytes | Gzip-9 bytes |",
            "| --- | ---: | ---: |",
            *(f"| `{name}` | {size:,} | {gz:,} |" for name, size, gz in rows),
            f"| **Total** | **{raw:,}** | **{compressed:,}** |",
            "",
            f"Gzip-9 budget: {GZIP_BUDGET:,} bytes (separate compression per asset).",
        ]
    )
    print(report, flush=True)
    if summary := os.environ.get("GITHUB_STEP_SUMMARY"):
        with Path(summary).open("a", encoding="utf-8") as stream:
            stream.write(f"{report}\n")
    if compressed > GZIP_BUDGET:
        raise RuntimeError(
            f"WASM bundle exceeds gzip budget by {compressed - GZIP_BUDGET} bytes"
        )
