import argparse
from pathlib import Path

from .inspection import PLATFORMS, PYTHONS, inspect
from .manifest import manifest, verify
from .preflight import check_versions, preflight
from .registry import REGISTRIES, verify_registry
from .source import SourceProvenance, resolve_source_run


def main() -> None:
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(dest="action", required=True)
    commands.add_parser("versions")
    check = commands.add_parser("inspect")
    check.add_argument("directory", type=Path)
    check.add_argument("--python", choices=PYTHONS)
    check.add_argument("--platform", choices=PLATFORMS)
    check.add_argument("--sdist", action="store_true")
    collect = commands.add_parser("manifest")
    collect.add_argument("directory", type=Path)
    collect.add_argument("--core", type=Path, required=True)
    collect.add_argument("--output", type=Path, required=True)
    publish = commands.add_parser("verify")
    publish.add_argument("directory", type=Path)
    publish.add_argument("--tag", required=True)
    before = commands.add_parser("preflight")
    before.add_argument("--tag", required=True)
    before.add_argument("--repository", required=True)
    registry = commands.add_parser("registry")
    registry.add_argument("directory", type=Path)
    registry.add_argument(
        "--registry", action="append", choices=REGISTRIES, required=True
    )
    registry.add_argument("--output", type=Path, required=True)
    registry.add_argument(
        "--wait-for-publication",
        action="store_true",
        help="Bounded waiting for missing, just-published PyPI metadata only",
    )
    registry.add_argument(
        "--source-run", help="Validated source run that must match the manifest"
    )
    registry.add_argument(
        "--source-head", help="Validated tag commit that must match the manifest"
    )
    registry.add_argument(
        "--source-tag", help="Validated release tag whose consumers are exercised"
    )
    source = commands.add_parser("source-run")
    source.add_argument("--run", required=True)
    source.add_argument("--repository", required=True)
    args = parser.parse_args()
    if args.action == "registry":
        provided = [
            value is not None
            for value in (args.source_run, args.source_head, args.source_tag)
        ]
        if any(provided) and not all(provided):
            parser.error(
                "--source-run, --source-head and --source-tag are required together"
            )
    if args.action == "inspect":
        inspect(args.directory, args.python, args.platform, sdist=args.sdist)
    elif args.action == "manifest":
        manifest(args.directory, args.core, args.output)
    elif args.action == "verify":
        verify(args.directory, args.tag)
    elif args.action == "preflight":
        preflight(args.tag, args.repository)
    elif args.action == "versions":
        check_versions()
    elif args.action == "source-run":
        resolve_source_run(args.run, args.repository)
    else:
        verify_registry(
            args.directory.resolve(),
            args.registry,
            args.output.resolve(),
            wait_for_publication=args.wait_for_publication,
            source=None
            if args.source_run is None
            else SourceProvenance(args.source_run, args.source_head, args.source_tag),
        )


if __name__ == "__main__":
    main()
