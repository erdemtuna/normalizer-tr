import argparse
import json
import os
from pathlib import Path

from scripts.common import ROOT, append_step_summary

from .dependencies import check_tool_pins, tool_version, write_locked_requirements
from .gate import require_ci
from .performance_scope import select_performance_changes
from .scope import append_to_file_from_env, select_ci_scope


def main() -> None:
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
        from scripts.performance.baseline import (  # noqa: PLC0415
            latest_release,
            select_reference,
        )

        pr_base = os.environ.get("PR_BASE_SHA", "")
        release = None
        if not pr_base and os.environ.get("GITHUB_EVENT_NAME") == "workflow_dispatch":
            release = latest_release(ROOT)
        baseline = select_reference(pr_base, release.sha if release else "")
        append_to_file_from_env(
            "GITHUB_OUTPUT",
            f"requested={baseline.requested}\nrevision={baseline.revision}\n",
        )
        if release is not None:
            append_step_summary(
                "## Performance baseline\n\n"
                f"Manual dispatch measures against release `{release.name}` "
                f"(`{release.sha}`).\n"
            )
    elif args.action == "performance-scope":
        select_performance_changes(args.base_checkout)


if __name__ == "__main__":
    main()
