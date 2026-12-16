import argparse
import json
import os
from pathlib import Path

from scripts.common import ROOT, append_step_summary, append_to_file_from_env

from .dependencies import check_tool_pins, tool_version, write_locked_requirements
from .gate import require_ci
from .performance_scope import select_performance_changes
from .retry import GitHub, parse_run_id, retry_abandoned
from .scope import select_ci_scope
from .semver import checkout_release_type


def main() -> None:  # noqa: PLR0912 - one branch per subcommand
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "action",
        choices=(
            "gate",
            "scope",
            "pins",
            "tool-version",
            "locked-requirements",
            "performance-reference",
            "performance-scope",
            "semver-release-type",
            "retry-abandoned",
        ),
    )
    parser.add_argument("--base")
    parser.add_argument("--tool")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--base-checkout", type=Path)
    args = parser.parse_args()
    if args.action == "gate":
        require_ci(json.loads(os.environ["CI_NEEDS"]))
    elif args.action == "scope":
        select_ci_scope(os.environ["GITHUB_EVENT_NAME"], args.base)
    elif args.action == "pins":
        check_tool_pins()
    elif args.action == "tool-version":
        if not args.tool:
            parser.error("tool-version requires --tool")
        print(tool_version(args.tool))
    elif args.action == "locked-requirements":
        if not args.output:
            parser.error("locked-requirements requires --output")
        write_locked_requirements(args.output)
    elif args.action == "performance-reference":
        # Lazy: keep the required scope and gate entry points free of the performance stack.
        from scripts.performance.baseline import trusted_baseline  # noqa: PLC0415

        baseline = trusted_baseline(
            os.environ.get("GITHUB_EVENT_NAME", ""),
            os.environ.get("PR_BASE_SHA", ""),
            ROOT,
        )
        append_to_file_from_env(
            "GITHUB_OUTPUT",
            f"requested={baseline.requested}\nrevision={baseline.revision}\n",
        )
        if summary := baseline.summary():
            append_step_summary(summary)
    elif args.action == "performance-scope":
        select_performance_changes(args.base_checkout)
    elif args.action == "semver-release-type":
        if not args.base_checkout:
            parser.error("semver-release-type requires --base-checkout")
        print(checkout_release_type(args.base_checkout, ROOT))
    elif args.action == "retry-abandoned":
        try:
            run_id = parse_run_id(os.environ.get("CI_RUN_ID", ""))
        except ValueError as error:
            parser.error(str(error))
        retry_abandoned(GitHub(os.environ["GITHUB_REPOSITORY"]), run_id)


if __name__ == "__main__":
    main()
