"""Checkout-source and cache rules that keep untrusted code out of shared caches.

Threat model: a job whose cache scope is the default branch must not build or
run code selected by someone without write access. GitHub already confines
`pull_request` runs, including their triggering merge commit, to the PR's cache
scope; that is why `github.sha` is trusted and CI may cache it. This policy
guards the refs a workflow selects explicitly.

Every `actions/checkout` `ref`/`repository` and every git/gh command that
fetches or rewrites source in a `run` script must draw only on classified
contexts:

* trusted: the triggering commit and repository, or the PR's target branch;
* PR-confined: PR head values and `github.event.before`, which carry untrusted
  code only in pull-request runs whose cache scope is `refs/pull/N/merge`;
* control: event metadata used to choose between the above.

Step outputs are at least step-derived and inherit the least trusted context
their producing step reads. Anything else, notably dispatch `inputs`, is
rejected. Shell variables in those commands must come from the workflow `env`
or name a runner value; variables exported through `$GITHUB_ENV` or assigned
in scripts are rejected, and command substitution or positional parameters are
reported as `shell.dynamic`.

PR-confined and step-derived checkouts are allowed only under classified
triggers, and checkouts that read a step output never beside declared dispatch
inputs, because a producing script can read the event payload. Composite actions cannot know
their caller's trigger and may use neither. As defense in depth, matching the
rule that jobs checking out untrusted refs configure no caches, such jobs may
use only actions whose caching is classified, with every cache switch off.

Reusable-workflow jobs (job-level `uses:`) are checked in the called workflow,
where `inputs` are rejected. Out of scope: code executed by called scripts
beyond the refs passed to them, and artifacts downloaded from other runs.

Triggers outside `UNPRIVILEGED_TRIGGERS`, such as `workflow_run` and
`pull_request_target`, may run the default branch's workflow with a
write-capable token on behalf of untrusted events. Such workflows grant nothing
at the top level (`permissions: {}`), declare a `permissions` mapping on every
job, and interpolate no expression into a step's `run`, `shell` (including an
inherited `defaults.run.shell`) or inline-script input: values reach scripts
only through `env`, where the shell treats them as data. Expressions in other action inputs, and steps of composite
actions or called workflows, are out of scope for this rule.
"""

import re
from collections.abc import Iterator
from dataclasses import dataclass
from enum import IntEnum
from pathlib import Path

from scripts.tests.ci.workflow_yaml import Node, load, mapping, scalar, sequence


class Trust(IntEnum):
    TRUSTED = 0
    STEP_DERIVED = 1
    PR_CONFINED = 2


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
# Triggers whose payload and refs are writer-controlled, main history, or PR-scoped.
CLASSIFIED_TRIGGERS = frozenset(
    {"pull_request", "push", "workflow_dispatch", "schedule"}
)
DISPATCH_TRIGGER = "workflow_dispatch"
# Triggers whose token is read-only for untrusted events or that only writers
# start; a called workflow's token is bounded by its caller's rules. Every other
# trigger is treated as privileged.
UNPRIVILEGED_TRIGGERS = CLASSIFIED_TRIGGERS | {"workflow_call"}
# Action inputs that are evaluated as scripts, like `run`; the runner matches
# input names case-insensitively.
INLINE_SCRIPT_INPUTS = {"actions/github-script": "script"}
INHERITED_SHELL = "defaults.run.shell"
CHECKOUT_ACTION = "actions/checkout"
CHECKOUT_ARGUMENTS = ("ref", "repository")
# Git and gh verbs that fetch objects or rewrite HEAD, the index or the tree.
CHECKOUT_COMMAND = re.compile(
    r"\bgit\b[^|;&\n]*?\s(?:fetch|pull|checkout|switch|worktree|clone|reset"
    r"|restore|merge|rebase|cherry-pick|am|apply|read-tree|submodule)\b"
    r"|\bgh\s+(?:pr\s+checkout|repo\s+clone)\b"
)
DYNAMIC_SHELL_VALUE = re.compile(r"\$\(|`|\$\{?[0-9@*#?!$-]")
DYNAMIC_SOURCE = "${{ shell.dynamic }}"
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
# Actions allowed beside untrusted checkouts: each option enables a cache
# unless set to `false` (its default shown); an empty tuple never caches.
# Unlisted actions, including local ones and dedicated cache actions, fail.
ACTION_CACHE_SWITCHES: dict[str, tuple[tuple[str, str], ...]] = {
    "actions/checkout": (),
    "actions/upload-artifact": (),
    "actions/download-artifact": (),
    "dtolnay/rust-toolchain": (),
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
    shell: str = ""
    shell_source: str = "shell"


@dataclass(frozen=True)
class Job:
    label: str
    steps: tuple[Step, ...]
    reusable_workflow: str
    permissions: Node = None


@dataclass(frozen=True)
class Workflow:
    """Jobs with their triggers; `None` marks a composite action's unknown caller."""

    triggers: frozenset[str] | None
    jobs: tuple[Job, ...]
    dispatch_inputs: bool = False
    permissions: Node = None


class UntrustedSourceError(ValueError):
    pass


def repository_files(root: Path) -> list[Path]:
    github = root / ".github"
    return sorted(
        [*github.glob("workflows/*.y*ml"), *github.glob("actions/**/action.y*ml")]
    )


def violations(label: str, text: str) -> list[str]:
    workflow = workflow_model(label, text)
    return [
        *(
            problem
            for job in workflow.jobs
            for problem in job_violations(job, workflow)
        ),
        *privileged_violations(label, workflow),
    ]


def workflow_model(label: str, text: str) -> Workflow:
    document = mapping(load(text), label)
    if "runs" in document:
        runs = mapping(document["runs"], f"{label}: runs")
        steps = sequence(runs.get("steps"), f"{label}: runs: steps")
        return Workflow(None, (Job(label, step_models(label, {}, steps, ""), ""),))
    workflow_env = mapping(document.get("env"), f"{label}: env")
    workflow_shell = default_shell(document, label)
    jobs = []
    for name, value in mapping(document.get("jobs"), f"{label}: jobs").items():
        context = f"{label}: {name}"
        job = mapping(value, context)
        env = {**workflow_env, **mapping(job.get("env"), f"{context}: env")}
        steps = sequence(job.get("steps"), f"{context}: steps")
        shell = default_shell(job, context) or workflow_shell
        jobs.append(
            Job(
                context,
                step_models(context, env, steps, shell),
                scalar(job.get("uses"), context),
                job.get("permissions"),
            )
        )
    on = document.get("on")
    dispatch = (
        mapping(on, f"{label}: on").get(DISPATCH_TRIGGER)
        if isinstance(on, dict)
        else None
    )
    return Workflow(
        trigger_names(on, label),
        tuple(jobs),
        bool(mapping(dispatch, f"{label}: {DISPATCH_TRIGGER}").get("inputs")),
        document.get("permissions"),
    )


def default_shell(owner: dict[str, Node], label: str) -> str:
    """Return the `defaults.run.shell` that steps without their own `shell` use."""
    defaults = mapping(owner.get("defaults"), f"{label}: defaults")
    return scalar(
        mapping(defaults.get("run"), f"{label}: defaults: run").get("shell"), label
    )


def trigger_names(node: Node, label: str) -> frozenset[str]:
    if isinstance(node, str):
        return frozenset({node})
    if isinstance(node, list):
        return frozenset(scalar(item, f"{label}: on") for item in node)
    return frozenset(mapping(node, f"{label}: on"))


def step_models(
    label: str, env: dict[str, Node], steps: list[Node], shell: str
) -> tuple[Step, ...]:
    """Model `steps` with their inherited `env` and, for `run` steps, default `shell`."""
    models = []
    for number, node in enumerate(steps, 1):
        context = f"{label}: step {number}"
        step = mapping(node, context)
        uses = scalar(step.get("uses"), context)
        name = scalar(step.get("id") or step.get("name") or uses or "run", context)
        run = scalar(step.get("run"), context)
        own_shell = scalar(step.get("shell"), context)
        inherited = shell if run else ""
        models.append(
            Step(
                label=f"{context} ({name})",
                uses=uses.split("@", 1)[0].lower(),
                with_=mapping(step.get("with"), context),
                env={**env, **mapping(step.get("env"), context)},
                run=run,
                id=scalar(step.get("id"), context),
                shell=own_shell or inherited,
                shell_source="shell" if own_shell else INHERITED_SHELL,
            )
        )
    return tuple(models)


def job_violations(job: Job, workflow: Workflow) -> Iterator[str]:
    producers = {step.id: step for step in job.steps if step.id}
    least_trusted = Trust.TRUSTED
    for step, sink in checkout_sinks(job):
        try:
            trust = classify(sink, producers, frozenset())
        except UntrustedSourceError as error:
            yield f"{step.label}: checkout source {error}"
            continue
        least_trusted = max(least_trusted, trust)
        if trust >= Trust.STEP_DERIVED:
            yield from trigger_problems(
                step, trust, workflow, reads_output=bool(STEP_OUTPUT.search(sink))
            )
    if least_trusted >= Trust.STEP_DERIVED:
        for step in job.steps:
            if step.uses and (problem := cache_problem(step)):
                yield f"{step.label}: {problem} beside PR or step-derived checkouts"


def privileged_violations(label: str, workflow: Workflow) -> Iterator[str]:
    """Require explicit token grants and env-only script values under privileged triggers."""
    privileged = (workflow.triggers or UNPRIVILEGED_TRIGGERS) - UNPRIVILEGED_TRIGGERS
    if not privileged:
        return
    kind = ", ".join(sorted(privileged))
    if workflow.permissions != {}:
        yield f"{label}: {kind} workflow must set top-level `permissions: {{}}`"
    for job in workflow.jobs:
        if not isinstance(job.permissions, dict):
            yield f"{job.label}: {kind} job must declare a `permissions` mapping"
        for step in job.steps:
            for source, script in inline_scripts(step):
                for expression in EXPRESSION.findall(script):
                    yield (
                        f"{step.label}: {kind} {source} interpolates "
                        f"`{expression.strip()}`; pass it through `env`"
                    )


def inline_scripts(step: Step) -> Iterator[tuple[str, str]]:
    """Yield each script-evaluated text of `step` with the key it comes from."""
    yield "run", step.run
    yield step.shell_source, step.shell
    script_input = INLINE_SCRIPT_INPUTS.get(step.uses)
    for name, value in step.with_.items():
        if name.lower() == script_input:
            yield f"`{name}` input", scalar(value, step.label)


def trigger_problems(
    step: Step, trust: Trust, workflow: Workflow, *, reads_output: bool
) -> Iterator[str]:
    """Reject triggers whose payload could choose a derived checkout's code."""
    kind = "PR-derived" if trust is Trust.PR_CONFINED else "step-derived"
    if workflow.triggers is None:
        yield f"{step.label}: {kind} checkout in a composite action"
        return
    if unclassified := workflow.triggers - CLASSIFIED_TRIGGERS:
        yield (
            f"{step.label}: {kind} checkout with unclassified trigger(s) "
            f"{', '.join(sorted(unclassified))}"
        )
    if reads_output and workflow.dispatch_inputs:
        yield f"{step.label}: step-output checkout beside declared dispatch inputs"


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
                if DYNAMIC_SHELL_VALUE.search(line):
                    yield step, DYNAMIC_SOURCE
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


def classify(text: str, producers: dict[str, Step], visiting: frozenset[str]) -> Trust:
    """Return the least trusted context that `text` reads."""
    trust = Trust.TRUSTED
    for expression in EXPRESSION.findall(text):
        for output in STEP_OUTPUT.finditer(expression):
            producer = producers.get(output["id"])
            if producer is None or producer.uses or output["id"] in visiting:
                raise UntrustedSourceError(
                    f"`{output[0]}` has no classifiable run step"
                )
            produced = classify(
                producer_inputs(producer), producers, visiting | {output["id"]}
            )
            trust = max(trust, produced, Trust.STEP_DERIVED)
        remainder = STRING_LITERAL.sub("", STEP_OUTPUT.sub("", expression))
        for context in CONTEXT_PATH.finditer(remainder):
            path = context[0]
            if context["call"] or path in LITERAL_WORDS or path in CONTROL_CONTEXTS:
                continue
            if path in PR_CONFINED_CONTEXTS:
                trust = Trust.PR_CONFINED
            elif path not in TRUSTED_CONTEXTS:
                raise UntrustedSourceError(f"`{path}` is not a classified context")
    return trust


def producer_inputs(step: Step) -> str:
    values = [*step.env.values(), *step.with_.values()]
    return "\n".join([step.run, *(scalar(value, step.label) for value in values)])


def cache_problem(step: Step) -> str | None:
    switches = ACTION_CACHE_SWITCHES.get(step.uses)
    if switches is None:
        return f"action `{step.uses}` with unclassified caching"
    for option, default in switches:
        if scalar(step.with_.get(option, default), step.label).lower() != "false":
            return f"cache option `{option}` enabled"
    return None
