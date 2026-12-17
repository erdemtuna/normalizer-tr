"""Build the static browser playground from the private WASM binding."""

import argparse
import json
import shutil
import tempfile
from pathlib import Path

from scripts.common import ROOT, policy_contract_fixture, version

from .bundle import BINDING, RUNTIME_FILES, build_bundle
from .llms import write_agent_files

PRESETS = (
    ("slash-bare", "Ambiguous date (policies differ)", ("slash-bare",)),
    (
        "money-and-code",
        "Money and protected code (policies differ)",
        ("compact-cents", "identifier"),
    ),
    ("identifier", "Protected code (policies differ)", ("identifier",)),
    ("slash-cued", "Date with a cue", ("slash-cued",)),
    ("compact-cents", "Money amount", ("compact-cents",)),
    ("time-dotted-suffix-intent", "Time with a suffix", ("time-dotted-suffix-intent",)),
    ("address-compound-no-apartment", "Address", ("address-compound-no-apartment",)),
)
SITE_FILES = ("index.html", "styles.css", "playground.mjs", "worker.mjs")


def build_site(binder: str, target_dir: Path, output: Path) -> None:
    output.mkdir(parents=True, exist_ok=True)
    if any(output.iterdir()):
        raise RuntimeError(f"Expected an empty playground output directory: {output}")

    catalog, _ = policy_contract_fixture()
    sources = {case["id"]: case["text"] for case in catalog if "hint" not in case}
    examples = [
        {"id": key, "label": label, "text": "; ".join(sources[case] for case in cases)}
        for key, label, cases in PRESETS
    ]

    target_dir.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="playground-", dir=target_dir) as directory:
        bundle = Path(directory)
        build_bundle(binder, target_dir, bundle)
        (output / "generated").mkdir()
        for name in RUNTIME_FILES:
            shutil.copyfile(bundle / name, output / name)
        for name in SITE_FILES:
            shutil.copyfile(BINDING / "playground" / name, output / name)
        (output / "examples.mjs").write_text(
            f"export const examples = {json.dumps(examples, ensure_ascii=False)};\n"
            f"export const engineVersion = {json.dumps(version())};\n",
            encoding="utf-8",
        )
        write_agent_files(output)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--wasm-bindgen", default="wasm-bindgen")
    parser.add_argument("--output", type=Path, default=ROOT / "target" / "playground")
    args = parser.parse_args()
    output = args.output.resolve()
    build_site(args.wasm_bindgen, ROOT / "target", output)
    print(f"Built playground: {output}")


if __name__ == "__main__":
    main()
