"""Build and check the browser binding against the native contract."""

import argparse
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from scripts.common import ROOT, policy_contract_fixture, write
from scripts.verification.contracts import probe

from .bundle import BINDING, build_bundle, check_size
from .packaging import pack
from .registry import REGISTRY, npm


def require_empty_output(output: Path) -> None:
    """Reject a bundle output that could mix stale files with the checked bundle."""
    if output.exists() and (not output.is_dir() or any(output.iterdir())):
        raise RuntimeError(f"Expected an empty bundle output directory: {output}")


def keep_bundle(bundle: Path, output: Path) -> None:
    """Copy the checked bundle, generated declarations included, for static analysis."""
    require_empty_output(output)
    shutil.copytree(bundle, output, dirs_exist_ok=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--wasm-bindgen", default="wasm-bindgen")
    parser.add_argument(
        "--chrome", type=Path, help="Chromium/Chrome for the worker smoke test"
    )
    parser.add_argument(
        "--npm-output", type=Path, help="Pack and test the public npm entry"
    )
    parser.add_argument(
        "--bundle-output",
        type=Path,
        help="Keep the checked bundle for type-checking the hand-written JavaScript",
    )
    args = parser.parse_args()
    bundle_output: Path | None = None
    if args.bundle_output is not None:
        bundle_output = args.bundle_output.resolve()
        # Fail before the slow build rather than after every check has passed.
        require_empty_output(bundle_output)

    target_dir = ROOT / "target"
    target_dir.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="check-wasm-", dir=target_dir) as directory:
        work = Path(directory)
        bundle = work / "bundle"
        build_bundle(args.wasm_bindgen, target_dir, bundle)
        check_size(bundle)
        catalog, _ = policy_contract_fixture()
        cases: list[dict[str, Any]] = [
            {key: case[key] for key in ("id", "text", "hint") if key in case}
            for case in catalog
        ]
        cases.extend(
            [
                {"id": "browser:unicode", "text": "🧪 o\u0308deme 25 TL; 1.234"},
                {"id": "error:empty", "text": ""},
                {"id": "error:bidi", "text": "a\u202e12"},
                {"id": "error:input-limit", "text": "ö" * 16_385},
                {
                    "id": "error:component-hint",
                    "text": "2 x 3",
                    "hint": {"start": 0, "end": 1, "kind": "cardinal"},
                },
            ]
        )
        inputs = work / "inputs.json"
        write(inputs, cases)
        probe(ROOT, work / "native", cases)
        test = [
            "node",
            str(BINDING / "tests" / "contract.mjs"),
            str(bundle),
            str(inputs),
            str(work / "native" / "outcomes.json"),
            str(args.chrome.resolve()) if args.chrome is not None else "",
        ]
        if args.npm_output is not None:
            archive = pack(args.wasm_bindgen, args.npm_output.resolve(), bundle)
            consumer = work / "npm-consumer"
            consumer.mkdir()
            write(consumer / "package.json", {"private": True})
            npm(
                "install",
                "--no-audit",
                "--no-fund",
                "--ignore-scripts",
                "--no-package-lock",
                "--registry",
                REGISTRY,
                str(archive),
                cwd=consumer,
            )
            entry = consumer / "entry.mjs"
            entry.write_text('export * from "normalizer-tr";\n', encoding="utf-8")
            test.append(str(entry))
        subprocess.run(test, check=True)
        if bundle_output is not None:
            keep_bundle(bundle, bundle_output)


if __name__ == "__main__":
    main()
