"""Pack the checked WASM bundle for npm without publishing it."""

import argparse
import os
from pathlib import Path

from scripts.common import ROOT, version, write

from .packaging import pack
from .registry import (
    MANIFEST,
    check_dispatch,
    release_record,
    require_newer_than_latest,
    verify_artifact,
    verify_registry,
)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    build = commands.add_parser("pack")
    build.add_argument("--wasm-bindgen", default="wasm-bindgen")
    build.add_argument("--output", type=Path, default=ROOT / "target" / "wasm-npm")
    build.add_argument("--tag")
    commands.add_parser("preflight")
    verify = commands.add_parser("verify")
    verify.add_argument("directory", type=Path)
    verify.add_argument("--tag", required=True)
    verify.add_argument("--for-publish", action="store_true")
    registry = commands.add_parser("registry")
    registry.add_argument("directory", type=Path)
    args = parser.parse_args()
    if args.action == "pack":
        output = args.output.resolve()
        if args.tag is not None and args.tag != f"v{version()}":
            raise RuntimeError("Manifest requires the matching release tag")
        pack(args.wasm_bindgen, output)
        if args.tag is not None:
            write(output / MANIFEST, release_record(output, args.tag))
    elif args.action == "preflight":
        check_dispatch(
            os.environ["GITHUB_REPOSITORY"],
            os.environ["GITHUB_REF"],
            publish=os.environ["NPM_PUBLISH"] == "true",
            bootstrap=os.environ["NPM_BOOTSTRAP"] == "true",
        )
    elif args.action == "verify":
        record = verify_artifact(args.directory, args.tag)
        if args.for_publish:
            require_newer_than_latest(record["version"])
        print(record["file"])
    else:
        verify_registry(args.directory)


if __name__ == "__main__":
    main()
