"""Build the static browser playground from the private WASM binding."""

import argparse
import json
import shutil
import tempfile
from pathlib import Path

from .check_wasm import BINDING, RUNTIME_FILES, build_bundle
from .common import ROOT, policy_contract_fixture

PRESETS = (
    ("slash-bare", "Belirsiz tarih"),
    ("compact-cents", "Para tutarı"),
    ("slash-cued", "Tarih"),
    ("time-dotted-suffix-intent", "Saat"),
    ("address-compound-no-apartment", "Adres"),
    ("identifier", "Korunan kod"),
)
SITE_FILES = ("index.html", "styles.css", "playground.mjs", "worker.mjs")


def build_site(binder, target_dir, output):
    output.mkdir(parents=True, exist_ok=True)
    if any(output.iterdir()):
        raise RuntimeError(f"Expected an empty playground output directory: {output}")

    catalog, _ = policy_contract_fixture()
    sources = {case["id"]: case["text"] for case in catalog if "hint" not in case}
    examples = [
        {"id": key, "label": label, "text": sources[key]} for key, label in PRESETS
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
            f"export const examples = {json.dumps(examples, ensure_ascii=False)};\n",
            encoding="utf-8",
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--wasm-bindgen", default="wasm-bindgen")
    parser.add_argument("--output", type=Path, default=ROOT / "target" / "playground")
    args = parser.parse_args()
    output = args.output.resolve()
    build_site(args.wasm_bindgen, ROOT / "target", output)
    print(f"Built playground: {output}")


if __name__ == "__main__":
    main()
