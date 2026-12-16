"""Compare public outcomes of a base and head across the shared fixtures.

The report is review evidence; golden tests approve behavior. With
`--require-changelog`, versioned outcome changes also need a new Unreleased
`Behavior changes` entry (docs/compatibility.md).
"""

import argparse
import json
import os
import shutil
import subprocess
import tomllib
from collections.abc import Iterable, Sequence
from pathlib import Path
from typing import TypeAlias, TypedDict

from scripts.common import (
    ROOT,
    JsonObject,
    append_step_summary,
    check_source_revisions,
    policy_contract_fixture,
    source_revisions,
    write,
)
from scripts.verification.changelog import BEHAVIOR_CHANGES, UNRELEASED, entry, read

POLICIES = {"preserve", "reject", "fallback"}
UNVERSIONED_RESULT_FIELDS = ("normalizer_id",)
"""Result provenance that changes every release; never compared."""
UNVERSIONED_ISSUE_FIELDS = ("explanation",)
"""Human-readable issue text: reported, but not a versioned change."""
FAILURE_ERRORS = frozenset({"Internal", "Panic"})
"""Errors that mean normalization failed rather than produced an outcome."""
PANIC = "Panic"
"""Probe outcome for a panic; a head panic always fails the comparison."""

ProbeKey: TypeAlias = tuple[str, str]


class ProbeRow(TypedDict):
    id: str
    policy: str
    outcome: JsonObject


class ContractChange(TypedDict):
    id: str
    policy: str
    before: JsonObject
    after: JsonObject


def semantic_outcome(outcome: JsonObject) -> JsonObject:
    value: JsonObject = json.loads(json.dumps(outcome))
    for field in UNVERSIONED_RESULT_FIELDS:
        value.get("result", {}).pop(field, None)
    return value


def versioned_outcome(outcome: JsonObject) -> JsonObject:
    """Return the outcome without fields that are not part of the contract."""
    value = semantic_outcome(outcome)
    for issues in (value.get("result", {}).get("issues", []), value.get("issues", [])):
        for issue in issues:
            for field in UNVERSIONED_ISSUE_FIELDS:
                issue.pop(field, None)
    return value


def is_failure_fix(change: ContractChange) -> bool:
    """The patch exception: a base panic or internal error no longer fails.

    The head may return a result or, for the same input under Reject or with
    an invalid hint, a documented error such as `Unresolved`.
    """
    return (
        change["before"].get("error") in FAILURE_ERRORS
        and change["after"].get("error") not in FAILURE_ERRORS
    )


def behavior_changes(changes: Iterable[ContractChange]) -> list[ContractChange]:
    return [
        change
        for change in changes
        if not is_failure_fix(change)
        and versioned_outcome(change["before"]) != versioned_outcome(change["after"])
    ]


def require_recorded_behavior_changes(
    base_changelog: str, head_changelog: str, changes: Sequence[ContractChange]
) -> None:
    """Versioned outcome changes need an edit to Unreleased `Behavior changes`.

    Any edit counts, including removing an unreleased entry whose change a pull
    request reverts; reviewers judge whether the text describes the change.
    """
    changed = behavior_changes(changes)
    if not changed:
        return
    base = entry(base_changelog, UNRELEASED)
    head = entry(head_changelog, UNRELEASED)
    recorded = (None if head is None else head.section(BEHAVIOR_CHANGES)) or None
    previous = (None if base is None else base.section(BEHAVIOR_CHANGES)) or None
    if recorded != previous:
        return
    policies: dict[str, list[str]] = {}
    for change in changed:
        policies.setdefault(change["id"], []).append(change["policy"])
    listed = "\n".join(
        f"  {case}: {', '.join(sorted(names))}" for case, names in policies.items()
    )
    misspelled = [] if head is None else head.misspelled_reserved_headings()
    hint = "".join(
        f" Rename '### {written}' to '### {reserved}'."
        for written, reserved in misspelled
    )
    raise RuntimeError(
        f"{len(changed)} public outcomes changed across {len(policies)} inputs, but "
        f"the {UNRELEASED} '### {BEHAVIOR_CHANGES}' section of CHANGELOG.md did not."
        f"{hint} Describe the affected inputs there (see docs/compatibility.md):\n"
        + listed
    )


def index_rows(
    rows: Iterable[ProbeRow], case_ids: Iterable[str] | None = None
) -> dict[ProbeKey, JsonObject]:
    indexed: dict[ProbeKey, JsonObject] = {}
    for row in rows:
        key = (row["id"], row["policy"])
        if key in indexed or key[1] not in POLICIES:
            raise RuntimeError(f"duplicate or invalid probe row: {key}")
        indexed[key] = semantic_outcome(row["outcome"])
    if not indexed:
        raise RuntimeError("probe produced no cases")
    expected_ids = {key[0] for key in indexed} if case_ids is None else set(case_ids)
    expected = {(case_id, policy) for case_id in expected_ids for policy in POLICIES}
    if indexed.keys() != expected:
        raise RuntimeError(
            f"probe case/policy coverage differs: missing={sorted(expected - indexed.keys())}, "
            f"unexpected={sorted(indexed.keys() - expected)}"
        )
    return indexed


def compare(
    base: Iterable[ProbeRow],
    head: Iterable[ProbeRow],
    case_ids: Iterable[str] | None = None,
) -> list[ContractChange]:
    case_ids = None if case_ids is None else set(case_ids)
    before, after = index_rows(base, case_ids), index_rows(head, case_ids)
    if before.keys() != after.keys():
        raise RuntimeError("base and head probes did not run the same cases")
    return [
        {"id": key[0], "policy": key[1], "before": before[key], "after": after[key]}
        for key in before
        if before[key] != after[key]
    ]


def inputs(base: Path, head: Path) -> list[JsonObject]:
    cases: list[JsonObject] = []
    seen: set[str] = set()
    for origin, root in (("base", base), ("head", head)):
        for case in policy_contract_fixture(root)[0]:
            payload: JsonObject = {
                key: case[key] for key in ("id", "text", "hint") if key in case
            }
            fingerprint = json.dumps(payload, sort_keys=True)
            if fingerprint not in seen:
                seen.add(fingerprint)
                cases.append({**payload, "id": f"{origin}:{case['id']}"})
    cases.extend(
        [
            {"id": "error:empty", "text": ""},
            {"id": "error:bidi", "text": "a\u202e12"},
            {
                "id": "error:component-hint",
                "text": "2 x 3",
                "hint": {"start": 0, "end": 1, "kind": "cardinal"},
            },
        ]
    )
    return cases


def probe(root: Path, directory: Path, cases: Sequence[JsonObject]) -> list[ProbeRow]:
    directory.mkdir()
    manifest = directory / "Cargo.toml"
    dependency = tomllib.loads((ROOT / "Cargo.toml").read_text(encoding="utf-8"))[
        "dev-dependencies"
    ]["serde_json"]
    manifest.write_text(
        "[workspace]\n"
        '[package]\nname="contract-probe"\nversion="0.0.0"\nedition="2024"\n'
        '[[bin]]\nname="contract-probe"\n'
        f"path={json.dumps((ROOT / 'scripts' / 'rust' / 'contract_probe.rs').as_posix())}\n"
        "[dependencies]\n"
        f"normalizer-tr={{path={json.dumps(root.as_posix())},features=['serde']}}\n"
        f"serde_json={json.dumps(dependency)}\n",
        encoding="utf-8",
    )
    env = {**os.environ, "CARGO_TARGET_DIR": str(directory / "target")}
    shutil.copyfile(root / "Cargo.lock", directory / "Cargo.lock")
    subprocess.run(
        ["cargo", "build", "--release", "--manifest-path", str(manifest)],
        env=env,
        check=True,
    )
    subprocess.run(
        [
            "cargo",
            "metadata",
            "--locked",
            "--no-deps",
            "--format-version",
            "1",
            "--manifest-path",
            str(manifest),
        ],
        env=env,
        stdout=subprocess.DEVNULL,
        check=True,
    )
    executable = (
        directory
        / "target"
        / "release"
        / ("contract-probe.exe" if os.name == "nt" else "contract-probe")
    )
    completed = subprocess.run(
        [str(executable)],
        input=json.dumps(cases),
        text=True,
        encoding="utf-8",
        stdout=subprocess.PIPE,
        check=True,
    )
    rows: list[ProbeRow] = json.loads(completed.stdout)
    index_rows(rows, {case["id"] for case in cases})
    write(directory / "outcomes.json", rows)
    return rows


def run_comparison(base: Path, head: Path, output: Path) -> list[ContractChange]:
    revisions = source_revisions(base, head, ROOT)
    output.mkdir()
    cases = inputs(base, head)
    write(output / "inputs.json", cases)
    before = probe(base, output / "base", cases)
    after = probe(head, output / "head", cases)
    changes = compare(before, after, {case["id"] for case in cases})
    check_source_revisions(revisions)
    panicked = sorted(
        f"{row['id']}:{row['policy']}"
        for row in after
        if row["outcome"].get("error") == PANIC
    )
    write(
        output / "comparison.json",
        {
            "base_sha": revisions[base],
            "head_sha": revisions[head],
            "tooling_sha": revisions[ROOT],
            "cases": len(cases),
            "changes": changes,
        },
    )
    versioned = {
        (change["id"], change["policy"]) for change in behavior_changes(changes)
    }
    summary = (
        f"## Public behavior comparison\n\n{len(changes)} changed case/policy outcomes "
        f"across {len(cases)} inputs; {len(versioned)} change versioned fields. "
        "Full before/after records: `comparison.json`.\n"
        "\nIntentional changes belong in reviewed golden fixtures and migration notes. "
        "The CI contracts job also requires an edit to the Unreleased "
        "`Behavior changes` changelog section for versioned changes "
        "(docs/compatibility.md).\n"
    )
    if panicked:
        summary += "\nThe head panicked; this fails the comparison:\n\n" + "".join(
            f"- {key}\n" for key in panicked
        )
    if changes:
        summary += (
            "\n| Case | Policy | Versioned | Changed fields |\n|---|---|---|---|\n"
        )
        for row in changes:
            old, new = row["before"], row["after"]
            fields = [
                key
                for key in sorted(old.keys() | new.keys())
                if old.get(key) != new.get(key)
            ]
            if "result" in fields and "result" in old and "result" in new:
                fields = [
                    f"result.{key}"
                    for key in sorted(old["result"].keys() | new["result"].keys())
                    if old["result"].get(key) != new["result"].get(key)
                ]
            if is_failure_fix(row):
                marker = "failure fix"
            else:
                marker = "yes" if (row["id"], row["policy"]) in versioned else "no"
            summary += (
                f"| {row['id']} | {row['policy']} | {marker} | {', '.join(fields)} |\n"
            )
    (output / "summary.md").write_text(summary, encoding="utf-8")
    append_step_summary(summary)
    print(summary)
    if panicked:
        raise RuntimeError(f"head panicked on {len(panicked)} case/policy outcomes")
    return changes


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", required=True, type=Path)
    parser.add_argument("--head", type=Path, default=ROOT)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument(
        "--require-changelog",
        action="store_true",
        help="fail when versioned outcomes change without a Behavior changes edit",
    )
    args = parser.parse_args()
    base, head = args.base.resolve(), args.head.resolve()
    changes = run_comparison(base, head, args.output.resolve())
    if args.require_changelog:
        require_recorded_behavior_changes(read(base), read(head), changes)


if __name__ == "__main__":
    main()
