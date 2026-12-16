"""Checkout-source and cache rules that keep untrusted code out of shared caches.

Every `actions/checkout` `ref`/`repository` and every git/gh checkout command
in a `run` script must draw only on classified contexts:

* trusted: the triggering commit and repository, or the PR's target branch;
* PR-confined: PR head values and `github.event.before`, which carry untrusted
  code only in pull-request runs whose cache scope is `refs/pull/N/merge`;
* control: event metadata used to choose between the above.

Step outputs inherit the least trusted context their producing step reads.
Anything else, notably dispatch `inputs`, is rejected. Shell variables in
checkout commands must come from the workflow `env` or name a runner value;
variables exported through `$GITHUB_ENV` or assigned in scripts are rejected.
Workflows using
PR-confined values must not have privileged triggers that make those values
attacker-controlled in the default-branch scope, and jobs checking out such
values or step outputs must not configure caches. Scripts called by a step are
not inspected; refs reach them only through the expressions checked here.
"""

import re
from collections.abc import Iterator
from dataclasses import dataclass
from enum import IntEnum
from pathlib import Path

from scripts.tests.ci.workflow_yaml import Node, load, mapping, scalar, sequence


class Trust(IntEnum):
    TRUSTED = 0
    PR_CONFINED = 1


TRUSTED_CONTEXTS = frozenset(
    {
        "github.sha",
        "github.ref",
        "github.repository",
        "github.event.pull_request.base.sha",
        "github.event.pull_request.base.repo.full_name",
    }
)
PR_CONFINED_CONTEXTS = frozenset(
    {
        "github.event.pull_request.head.sha",
        "github.event.pull_request.head.repo.full_name",
        "github.event.before",
    }
)
CONTROL_CONTEXTS = frozenset({"github.event.action", "github.event_name"})
# Events whose PR-derived values are attacker-controlled in the default-branch scope.
PRIVILEGED_TRIGGERS = frozenset(
    {"pull_request_target", "workflow_run", "workflow_call", "issue_comment"}
)
CHECKOUT_ACTION = "actions/checkout"
CHECKOUT_ARGUMENTS = ("ref", "repository")
CHECKOUT_COMMAND = re.compile(
    r"\bgit\b[^|;&\n]*?\s(?:fetch|pull|checkout|switch|worktree|clone)\b"
    r"|\bgh\s+pr\s+checkout\b"
)
EXPRESSION = re.compile(r"\$\{\{(.*?)\}\}", re.DOTALL)
STRING_LITERAL = re.compile(r"'(?:[^']|'')*'")
CONTEXT_PATH = re.compile(r"[A-Za-z_][\w-]*(?:\.[\w-]+|\[\d+\])*(?P<call>\s*\()?")
LITERAL_WORDS = frozenset({"true", "false", "null"})
STEP_OUTPUT = re.compile(r"steps\.(?P<id>[\w-]+)\.outputs\.[\w-]+")
SHELL_VARIABLE = re.compile(r"\$\{?(?:env:)?(?P<name>[A-Za-z_]\w*)")
LINE_CONTINUATION = re.compile(r"[\\`][ \t]*\r?\n")
# Runner variables that name the same values as their contexts.
RUNNER_VARIABLE_CONTEXTS = {
    "GITHUB_SHA": "github.sha",
    "GITHUB_REF": "github.ref",
    "GITHUB_REPOSITORY": "github.repository",
    "GITHUB_HEAD_REF": "github.head_ref",
}
# Runner directories, which locate checkouts rather than select their code.
RUNNER_PATH_VARIABLES = frozenset({"GITHUB_WORKSPACE", "RUNNER_TEMP", "HOME", "PWD"})
ALWAYS_CACHING_ACTIONS = frozenset(
    {
        "actions/cache",
        "actions/cache/restore",
        "actions/cache/save",
        "swatinem/rust-cache",
        "mozilla-actions/sccache-action",
    }
)
# Options that enable an action's cache unless set to `false`, with their defaults.
CACHE_SWITCHES: dict[str, tuple[tuple[str, str], ...]] = {
    "astral-sh/setup-uv": (("enable-cache", "auto"),),
    "actions/setup-node": (("cache", "false"), ("package-manager-cache", "true")),
    "actions/setup-python": (("cache", "false"),),
    "actions/setup-java": (("cache", "false"),),
    "actions/setup-go": (("cache", "true"),),
    "pyo3/maturin-action": (("sccache", "false"),),
    "github/codeql-action/init": (("dependency-caching", "false"),),
}


@dataclass(frozen=True)
class Step:
    label: str
    uses: str
    with_: dict[str, Node]
    env: dict[str, Node]
    run: str
    id: str


@dataclass(frozen=True)
class Job:
    label: str
    env: dict[str, Node]
    steps: tuple[Step, ...]


def repository_files(root: Path) -> list[Path]:
    github = root / ".github"
    return sorted(
        [*github.glob("workflows/*.y*ml"), *github.glob("actions/**/action.y*ml")]
    )


def violations(label: str, text: str) -> list[str]:
    document = mapping(load(text), label)
    if "runs" in document:
        triggers: frozenset[str] = frozenset()
        runs = mapping(document["runs"], f"{label}: runs")
        jobs = [job_model(label, {}, {}, sequence(runs.get("steps"), label))]
    else:
        triggers = trigger_names(document.get("on"), label)
        workflow_env = mapping(document.get("env"), f"{label}: env")
        jobs = [
            job_model(
                f"{label}: {name}",
                workflow_env,
                mapping(job.get("env"), f"{label}: {name}: env"),
                sequence(job.get("steps"), f"{label}: {name}: steps"),
            )
            for name, value in mapping(document.get("jobs"), f"{label}: jobs").items()
            for job in [mapping(value, f"{label}: {name}")]
        ]
    found: list[str] = []
    for job in jobs:
        found.extend(job_violations(job, triggers))
    return found


def trigger_names(node: Node, label: str) -> frozenset[str]:
    if isinstance(node, str):
        return frozenset({node})
    if isinstance(node, list):
        return frozenset(scalar(item, f"{label}: on") for item in node)
    return frozenset(mapping(node, f"{label}: on"))


def job_model(
    label: str,
    workflow_env: dict[str, Node],
    job_env: dict[str, Node],
    steps: list[Node],
) -> Job:
    models = []
    for number, node in enumerate(steps, 1):
        step = mapping(node, f"{label}: step {number}")
        uses = scalar(step.get("uses"), label)
        models.append(
            Step(
                label=f"{label}: step {number} ({scalar(step.get('id') or step.get('name') or uses or 'run', label)})",
                uses=uses.split("@", 1)[0].lower(),
                with_=mapping(step.get("with"), label),
                env={**workflow_env, **job_env, **mapping(step.get("env"), label)},
                run=scalar(step.get("run"), label),
                id=scalar(step.get("id"), label),
            )
        )
    return Job(label, {**workflow_env, **job_env}, tuple(models))


def job_violations(job: Job, triggers: frozenset[str]) -> Iterator[str]:
    producers = {step.id: step for step in job.steps if step.id}
    untrusted_checkout = False
    for step, sink in checkout_sinks(job):
        try:
            trust, uses_output = classify(sink, producers, frozenset())
        except UntrustedSourceError as error:
            yield f"{step.label}: checkout source {error}"
            continue
        untrusted_checkout |= trust is Trust.PR_CONFINED or uses_output
        if trust is Trust.PR_CONFINED and triggers & PRIVILEGED_TRIGGERS:
            yield (
                f"{step.label}: PR-derived checkout with privileged trigger(s) "
                f"{', '.join(sorted(triggers & PRIVILEGED_TRIGGERS))}"
            )
    if untrusted_checkout:
        for step in job.steps:
            if configures_cache(step):
                yield f"{step.label}: cache configured in a job checking out PR or step-derived code"


def checkout_sinks(job: Job) -> Iterator[tuple[Step, str]]:
    """Yield text whose expressions select checked-out or fetched code."""
    for step in job.steps:
        if step.uses == CHECKOUT_ACTION:
            for argument in CHECKOUT_ARGUMENTS:
                if argument in step.with_:
                    yield step, scalar(step.with_[argument], step.label)
        for line in LINE_CONTINUATION.sub(" ", step.run).splitlines():
            if CHECKOUT_COMMAND.search(line):
                yield step, line
                for match in SHELL_VARIABLE.finditer(line):
                    yield step, shell_variable_source(step, match["name"])


def shell_variable_source(step: Step, name: str) -> str:
    """Return the expression a checkout command's shell variable stands for.

    Variables set outside the workflow `env` (for example through `$GITHUB_ENV`
    or a script assignment) are reported as unclassified `env` contexts.
    """
    if name in step.env:
        return scalar(step.env[name], step.label)
    if name in RUNNER_PATH_VARIABLES:
        return ""
    return f"${{{{ {RUNNER_VARIABLE_CONTEXTS.get(name, f'env.{name}')} }}}}"


class UntrustedSourceError(ValueError):
    pass


def classify(
    text: str, producers: dict[str, Step], visiting: frozenset[str]
) -> tuple[Trust, bool]:
    """Return the least trusted context `text` reads and whether it uses step outputs."""
    trust, uses_output = Trust.TRUSTED, False
    for expression in EXPRESSION.findall(text):
        for output in STEP_OUTPUT.finditer(expression):
            producer = producers.get(output["id"])
            if producer is None or producer.uses or output["id"] in visiting:
                raise UntrustedSourceError(
                    f"`{output[0]}` has no classifiable run step"
                )
            produced, _ = classify(
                producer_inputs(producer),
                producers,
                visiting | {output["id"]},
            )
            trust, uses_output = max(trust, produced), True
        remainder = STRING_LITERAL.sub("", STEP_OUTPUT.sub("", expression))
        for context in CONTEXT_PATH.finditer(remainder):
            path = context[0]
            if context["call"] or path in LITERAL_WORDS or path in CONTROL_CONTEXTS:
                continue
            if path in PR_CONFINED_CONTEXTS:
                trust = Trust.PR_CONFINED
            elif path not in TRUSTED_CONTEXTS:
                raise UntrustedSourceError(f"`{path}` is not a classified context")
    return trust, uses_output


def producer_inputs(step: Step) -> str:
    values = [*step.env.values(), *step.with_.values()]
    return "\n".join([step.run, *(scalar(value, step.label) for value in values)])


def configures_cache(step: Step) -> bool:
    if step.uses in ALWAYS_CACHING_ACTIONS:
        return True
    return any(
        scalar(step.with_.get(option, default), step.label).lower() != "false"
        for option, default in CACHE_SWITCHES.get(step.uses, ())
    )
