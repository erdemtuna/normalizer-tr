import re
import tomllib
from collections.abc import Mapping
from pathlib import Path

from scripts.common import ROOT

DEVELOPMENT_PROJECT = "pyproject.toml"
DEVELOPMENT_LOCK = "uv.lock"
BINDING_PROJECT = "bindings/python/pyproject.toml"
RETIRED_TOOL_FILES = (
    "bindings/python/constraints.lock",
    "bindings/python/requirements-dev.in",
    "bindings/python/requirements-dev.txt",
)
EXACT_PIN = re.compile(r"([A-Za-z0-9][A-Za-z0-9_.-]*)==([A-Za-z0-9][A-Za-z0-9.!+_-]*)")
# `tool==1.2` installer pins and `tool@1.2` runner pins such as `uvx ruff@0.17.6`.
INSTALLER_PIN = re.compile(r"\b([A-Za-z0-9_-]+)(?:==|@)v?[0-9][0-9.]*\b")
SETUP_UV_USE = re.compile(r"\buses:\s*['\"]?astral-sh/setup-uv@")
SETUP_UV_VERSION = re.compile(r"(?<![\w-])version\s*:")
STEP_START = re.compile(r"^\s*-\s")


def package_name(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def read_tool_pins(root: Path = ROOT) -> dict[str, str]:
    """Return the exact direct tool pins declared by the development dependency groups."""
    project = tomllib.loads((root / DEVELOPMENT_PROJECT).read_text(encoding="utf-8"))
    pins: dict[str, str] = {}
    for group, entries in project.get("dependency-groups", {}).items():
        for entry in entries:
            if isinstance(entry, dict) and entry.keys() == {"include-group"}:
                continue
            match = EXACT_PIN.fullmatch(entry) if isinstance(entry, str) else None
            if not match:
                raise RuntimeError(f"{group}: expected an exact tool pin: {entry!r}")
            name, version = package_name(match[1]), match[2]
            if pins.setdefault(name, version) != version:
                raise RuntimeError(f"conflicting tool pins: {name}")
    if not pins:
        raise RuntimeError("no development tool pins")
    return pins


def read_locked_versions(root: Path = ROOT) -> dict[str, str]:
    """Return every registry package in the universal lock, on any platform."""
    lock = tomllib.loads((root / DEVELOPMENT_LOCK).read_text(encoding="utf-8"))
    versions: dict[str, str] = {}
    for package in lock.get("package", []):
        if "registry" not in package.get("source", {}):
            continue
        name = package_name(package["name"])
        # A forked resolution would otherwise drop one version from pin checks and audits.
        if versions.setdefault(name, package["version"]) != package["version"]:
            raise RuntimeError(f"multiple locked versions are unsupported: {name}")
    return versions


def write_locked_requirements(output: Path, root: Path = ROOT) -> None:
    """Write marker-free exact pins so audits cover every platform's packages."""
    pins = sorted(read_locked_versions(root).items())
    if not pins:
        raise RuntimeError("no locked development packages")
    output.write_text(
        "".join(f"{name}=={version}\n" for name, version in pins), encoding="utf-8"
    )


def check_locked_pins(pins: Mapping[str, str], root: Path) -> None:
    locked = read_locked_versions(root)
    for name, version in pins.items():
        if locked.get(name) != version:
            raise RuntimeError(f"development lock differs: {name}")


def tool_version(name: str, root: Path = ROOT) -> str:
    pins = read_tool_pins(root)
    name = package_name(name)
    if name not in pins:
        raise RuntimeError(f"no direct tool pin: {name}")
    check_locked_pins({name: pins[name]}, root)
    return pins[name]


def check_tool_pins(root: Path = ROOT) -> None:
    for retired in RETIRED_TOOL_FILES:
        if (root / retired).exists():
            raise RuntimeError(f"retired tool lock remains: {retired}")
    pins = read_tool_pins(root)
    check_locked_pins(pins, root)
    build = tomllib.loads((root / BINDING_PROJECT).read_text(encoding="utf-8"))[
        "build-system"
    ]["requires"]
    maturin = [
        requirement
        for requirement in build
        if package_name(requirement.partition("==")[0]) == "maturin"
    ]
    if maturin != [f"maturin=={pins.get('maturin')}"]:
        raise RuntimeError("build-system pins a different maturin")
    pinned_tools = {*pins, "uv"}
    for consumer in tool_consumers(root):
        text = consumer.read_text(encoding="utf-8")
        for name in INSTALLER_PIN.findall(text):
            if package_name(name) in pinned_tools:
                raise RuntimeError(f"{consumer.name} duplicates a tool pin: {name}")
        if re.search(r'maturin-version:\s*["\']?[0-9]', text):
            raise RuntimeError(f"{consumer.name} duplicates the maturin action pin")
        if any(map(SETUP_UV_VERSION.search, setup_uv_steps(text))):
            raise RuntimeError(f"{consumer.name} duplicates the uv required-version")
        if any(Path(retired).name in text for retired in RETIRED_TOOL_FILES):
            raise RuntimeError(f"{consumer.name} references a retired tool lock")


def tool_consumers(root: Path) -> list[Path]:
    """Workflow, composite-action and local scripts that install development tools."""
    github = root / ".github"
    consumers = [
        *github.glob("workflows/*.y*ml"),
        *github.glob("actions/**/action.y*ml"),
    ]
    verification = root / "scripts/verify.ps1"
    if verification.exists():
        consumers.append(verification)
    return sorted(consumers)


def setup_uv_steps(workflow: str) -> list[str]:
    """Return the text of each workflow step that uses astral-sh/setup-uv."""
    lines = workflow.splitlines()
    steps = []
    for number, line in enumerate(lines):
        if not SETUP_UV_USE.search(line):
            continue
        start = number
        while start > 0 and not STEP_START.match(lines[start]):
            start -= 1
        step_indent = indentation(lines[start])
        end = number + 1
        while end < len(lines) and (
            not lines[end].strip() or indentation(lines[end]) > step_indent
        ):
            end += 1
        steps.append("\n".join(lines[start:end]))
    return steps


def indentation(line: str) -> int:
    return len(line) - len(line.lstrip(" "))
