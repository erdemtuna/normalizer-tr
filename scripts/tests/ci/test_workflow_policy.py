"""Workflow checkout sources and caches keep untrusted code out of shared caches."""

import re
import textwrap
import unittest
from textwrap import indent

from scripts.common import ROOT
from scripts.tests.ci.workflow_policy import (
    repository_files,
    violations,
    workflow_model,
)
from scripts.tests.ci.workflow_yaml import WorkflowSyntaxError, load

CHECKOUT = "actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1"


def workflow(on: str, steps: str) -> str:
    """Wrap `steps` in a one-job workflow; `on` is a trigger block or a flow list."""
    triggers = (
        f"on: {on}\n" if on.startswith("[") else "on:\n" + indent(f"{on}\n", "  ")
    )
    return (
        triggers
        + "jobs:\n  measure:\n    runs-on: ubuntu-24.04\n    steps:\n"
        + indent(steps, "      ")
    )


PRE_FIX_DISPATCH = f"""\
- id: reference
  env:
    PR_BASE_SHA: ${{{{ github.event.pull_request.base.sha }}}}
    REQUESTED_BASE_REF: ${{{{ inputs.base }}}}
  run: python -m scripts.ci.checks performance-reference
- uses: {CHECKOUT}
  with:
    ref: ${{{{ steps.reference.outputs.reference }}}}
- uses: {CHECKOUT}
  with:
    ref: ${{{{ github.event.pull_request.base.sha || inputs.base }}}}
"""
TRUSTED_BASELINE = """\
- id: baseline
  env:
    PR_BASE_SHA: ${{ github.event.pull_request.base.sha }}
  run: python -m scripts.ci.checks performance-reference
- uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1
  with:
    ref: ${{ steps.baseline.outputs.revision }}
"""
PR_HEAD = """\
- uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1
  with:
    repository: ${{ github.event.pull_request.head.repo.full_name || github.repository }}
    ref: ${{ github.event.pull_request.head.sha || github.sha }}
"""


class WorkflowPolicyTests(unittest.TestCase):
    def test_repository_workflows_and_actions_follow_the_policy(self) -> None:
        files = repository_files(ROOT)
        self.assertIn(ROOT / ".github/workflows/performance.yml", files)
        self.assertIn(ROOT / ".github/actions/install-wasm-bindgen/action.yml", files)
        for path in files:
            text = path.read_text(encoding="utf-8")
            with self.subTest(path=path.name):
                self.assertEqual(violations(path.name, text), [])
                # Every `uses:` line reaches the policy model, so no step escapes
                # the rules; reusable-workflow jobs are checked in the callee.
                jobs = workflow_model(path.name, text).jobs
                modeled = sum(1 for job in jobs for step in job.steps if step.uses)
                modeled += sum(1 for job in jobs if job.reusable_workflow)
                self.assertEqual(
                    modeled, len(re.findall(r"^\s*(?:- )?uses:", text, re.MULTILINE))
                )

    def test_dispatch_supplied_refs_are_rejected_directly_and_through_outputs(
        self,
    ) -> None:
        dispatch = "workflow_dispatch:\n  inputs:\n    base:\n      type: string"
        self.assertEqual(
            [
                problem.split(": checkout source ")[1]
                for problem in violations(
                    "pre-fix", workflow(dispatch, PRE_FIX_DISPATCH)
                )
            ],
            ["`inputs.base` is not a classified context"] * 2,
        )
        for steps in (
            f"- uses: {CHECKOUT}\n  with:\n    ref: ${{{{ inputs.base }}}}\n",
            f"- uses: {CHECKOUT}\n  with:\n    ref: ${{{{ github.event.inputs.base }}}}\n",
            TRUSTED_BASELINE.replace(
                "    PR_BASE_SHA:", "    BASE: ${{ inputs.base }}\n    PR_BASE_SHA:"
            ),
            TRUSTED_BASELINE.replace(
                "- id: baseline\n", "- id: baseline\n  uses: some/action@v1\n"
            ).replace("  run: python -m scripts.ci.checks performance-reference\n", ""),
        ):
            with self.subTest(steps=steps):
                problems = violations("dispatch", workflow(dispatch, steps))
                self.assertEqual(len(problems), 1, problems)
                self.assertIn("checkout source", problems[0])

    def test_unclassified_contexts_fail_closed(self) -> None:
        for source in (
            "github.head_ref",
            "github.event.workflow_run.head_sha",
            "github.event.client_payload.ref",
            "steps.missing.outputs.ref",
            "env.BASE",
        ):
            with self.subTest(source=source):
                steps = f"- uses: {CHECKOUT}\n  with:\n    ref: ${{{{ {source} }}}}\n"
                self.assertEqual(
                    len(violations("unclassified", workflow("pull_request:", steps))), 1
                )

    def test_trusted_refs_and_control_expressions_are_allowed(self) -> None:
        steps = (
            f"- uses: {CHECKOUT}\n  with:\n    ref: main\n"
            f"- uses: {CHECKOUT}\n  with:\n"
            "    ref: ${{ github.event_name == 'push' && github.sha || "
            "github.event.pull_request.base.sha }}\n"
            "- uses: astral-sh/setup-uv@v1\n"
            "- run: git fetch --no-tags origin main\n"
        )
        self.assertEqual(violations("trusted", workflow("push:", steps)), [])
        self.assertEqual(
            violations("baseline", workflow("workflow_dispatch:", TRUSTED_BASELINE)), []
        )

    def test_pr_derived_refs_require_classified_triggers(self) -> None:
        for trigger in ("pull_request:", "[push, workflow_dispatch, schedule]"):
            with self.subTest(trigger=trigger):
                self.assertEqual(violations("pr", workflow(trigger, PR_HEAD)), [])
        for trigger in (
            "pull_request_target:",
            "workflow_run:",
            "merge_group:",
            "[push, workflow_call]",
        ):
            with self.subTest(trigger=trigger):
                problems = violations("unclassified", workflow(trigger, PR_HEAD))
                self.assertEqual(len(problems), 2, problems)
                self.assertTrue(all("unclassified trigger" in row for row in problems))
        composite = "runs:\n  using: composite\n  steps:\n" + indent(PR_HEAD, "    ")
        problems = violations("action", composite)
        self.assertEqual(len(problems), 2, problems)
        self.assertTrue(all("composite action" in row for row in problems))

    def test_step_derived_refs_require_classified_triggers_without_inputs(
        self,
    ) -> None:
        # A producing script can read `$GITHUB_EVENT_PATH`, so its trigger matters.
        for trigger in ("pull_request:", "[push, workflow_dispatch, schedule]"):
            with self.subTest(trigger=trigger):
                self.assertEqual(
                    violations("derived", workflow(trigger, TRUSTED_BASELINE)), []
                )
        unclassified = "step-derived checkout with unclassified trigger"
        for trigger, message in (
            ("pull_request_target:", unclassified),
            ("workflow_run:", unclassified),
            ("repository_dispatch:", unclassified),
            ("issue_comment:", unclassified),
            (
                "workflow_dispatch:\n  inputs:\n    base:\n      type: string",
                "step-output checkout beside declared dispatch inputs",
            ),
        ):
            with self.subTest(trigger=trigger):
                problems = violations("derived", workflow(trigger, TRUSTED_BASELINE))
                self.assertEqual(len(problems), 1, problems)
                self.assertIn(message, problems[0])
        # Plain PR-head expressions are empty on dispatch, whatever its inputs.
        dispatch = "workflow_dispatch:\n  inputs:\n    base:\n      type: string"
        self.assertEqual(violations("inputs", workflow(dispatch, PR_HEAD)), [])
        composite = "runs:\n  using: composite\n  steps:\n" + indent(
            TRUSTED_BASELINE, "    "
        )
        self.assertEqual(
            [row.split(": ", 2)[-1] for row in violations("action", composite)],
            ["step-derived checkout in a composite action"],
        )

    def test_jobs_checking_out_pr_or_step_derived_code_cannot_configure_caches(
        self,
    ) -> None:
        caching = {
            "actions/cache@v4": "",
            "actions/cache/save@v4": "",
            "Swatinem/rust-cache@v2": "",
            "astral-sh/setup-uv@v1": "",
            "astral-sh/setup-uv@v2": "enable-cache: auto",
            "actions/setup-node@v4": "",
            "actions/setup-python@v5": "cache: pip",
            "actions/setup-go@v5": "",
            "PyO3/maturin-action@v1": "sccache: 'true'",
            "github/codeql-action/init@v3": "dependency-caching: true",
            "ruby/setup-ruby@v1": "bundler-cache: true",
            "actions/setup-dotnet@v4": "cache: true",
            "./.github/actions/install-wasm-bindgen": "",
            "docker://alpine:3": "",
        }
        disabled = {
            "actions/upload-artifact@v4": "name: evidence",
            "dtolnay/rust-toolchain@v1": "toolchain: '1.99.0'",
            "astral-sh/setup-uv@v1": "enable-cache: false",
            "actions/setup-node@v4": "package-manager-cache: false",
            "actions/setup-python@v5": "python-version: '3.13'",
            "actions/setup-go@v5": "cache: false",
            "PyO3/maturin-action@v1": "target: x86_64",
        }
        for checkout in (PR_HEAD, TRUSTED_BASELINE):
            for expected, table in ((1, caching), (0, disabled)):
                for action, options in table.items():
                    step = f"- uses: {action}\n" + (
                        f"  with:\n    {options}\n" if options else ""
                    )
                    with self.subTest(
                        action=action, options=options, checkout=checkout[:12]
                    ):
                        problems = violations(
                            "cache", workflow("pull_request:", checkout + step)
                        )
                        self.assertEqual(len(problems), expected, problems)

    def test_run_checkout_commands_are_classified(self) -> None:
        for run, expected in (
            ("git fetch origin ${{ inputs.ref }}", 1),
            ('git -C base checkout --detach "$REF"', 1),
            ("gh pr checkout ${{ github.event.pull_request.number }}", 1),
            ('git fetch origin "$GITHUB_HEAD_REF"', 1),
            ('|\n    git fetch origin \\\n      "${{ inputs.base }}"', 1),
            ('git checkout --detach "$TRUSTED"', 0),
            ('git -C "$RUNNER_TEMP/base" fetch origin "$GITHUB_SHA"', 0),
            ("git reset --hard ${{ inputs.base }}", 1),
            ("git restore --source ${{ inputs.base }} .", 1),
            ("git merge ${{ inputs.base }}", 1),
            ("gh repo clone ${{ inputs.repository }}", 1),
            ('git fetch origin "$(cat base.txt)"', 1),
            ('git checkout --detach "$1"', 1),
            ("git checkout --detach `cat base.txt`", 1),
            ('echo "$REF" && git diff HEAD', 0),
        ):
            steps = (
                "- env:\n    REF: ${{ github.head_ref }}\n"
                "    TRUSTED: ${{ github.sha }}\n"
                f"  run: {run}\n"
            )
            with self.subTest(run=run):
                self.assertEqual(
                    len(violations("run", workflow("pull_request:", steps))), expected
                )

    def test_variables_exported_outside_the_workflow_env_are_unclassified(
        self,
    ) -> None:
        steps = (
            '- run: echo "BASE=${{ github.sha }}" >> "$GITHUB_ENV"\n'
            '- run: git fetch origin "$BASE" && git checkout FETCH_HEAD\n'
        )
        self.assertEqual(
            [
                problem.split(": checkout source ")[1]
                for problem in violations("exported", workflow("push:", steps))
            ],
            ["`env.BASE` is not a classified context"],
        )

    def test_unsupported_yaml_fails_instead_of_hiding_keys(self) -> None:
        for text in (
            "on: push\njobs: &jobs {}\n",
            "on: push\njobs: *jobs\n",
            "on: push\njobs: {build: {}}\n",
            "on: push\nname: first\n  second\n",
            "on: push\nname: first\nname: second\n",
            "on:\n\tpush:\n",
            'on: push\nname: "unterminated\n',
            "on: push\njobs:\n  build:\n   steps: []\n  extra\n",
        ):
            with self.subTest(text=text), self.assertRaises(WorkflowSyntaxError):
                load(text)

    def test_supported_yaml_keeps_scalars_sequences_and_block_text(self) -> None:
        document = load(
            textwrap.dedent(
                """\
                # comment
                on:
                  push:
                    branches: [main, "release"]
                permissions: {}
                jobs:
                  build:
                    if: '!inputs.publish' # trailing comment
                    steps:
                    - uses: actions/checkout@v4 # pinned
                      with:
                        ref: ${{ github.sha }}
                    - run: |
                        # shell comment
                        echo "a: b" # kept
                    - plain
                """
            )
        )
        self.assertEqual(
            document,
            {
                "on": {"push": {"branches": ["main", "release"]}},
                "permissions": {},
                "jobs": {
                    "build": {
                        "if": "!inputs.publish",
                        "steps": [
                            {
                                "uses": "actions/checkout@v4",
                                "with": {"ref": "${{ github.sha }}"},
                            },
                            {"run": '# shell comment\necho "a: b" # kept'},
                            "plain",
                        ],
                    }
                },
            },
        )
