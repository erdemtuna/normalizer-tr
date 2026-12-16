"""A fail-closed reader for the block-style YAML subset used by GitHub workflows.

Workflow policy tests must see every key, so unsupported syntax (anchors,
aliases, tags, flow mappings, multi-line plain or quoted scalars, tabs,
duplicate keys) raises instead of being approximated.
"""

import json
import re
from typing import TypeAlias

Node: TypeAlias = str | list["Node"] | dict[str, "Node"] | None

BLOCK_SCALAR = re.compile(r"[|>][+-]?[1-9]?")
MAPPING_ENTRY = re.compile(r"(?P<key>[A-Za-z0-9_][\w./-]*):(?:\s+(?P<value>.*))?")
UNSUPPORTED_VALUE_START = ("&", "*", "!", "{", "%", "@", "`")


class WorkflowSyntaxError(ValueError):
    pass


def load(text: str) -> Node:
    reader = _Reader(text.splitlines())
    document = reader.node(0)
    if reader.peek() is not None:
        raise reader.error("unexpected content after the document")
    return document


def mapping(node: Node, context: str) -> dict[str, Node]:
    if node is None:
        return {}
    if not isinstance(node, dict):
        raise WorkflowSyntaxError(f"{context}: expected a mapping")
    return node


def sequence(node: Node, context: str) -> list[Node]:
    if node is None:
        return []
    if not isinstance(node, list):
        raise WorkflowSyntaxError(f"{context}: expected a sequence")
    return node


def scalar(node: Node, context: str) -> str:
    if node is None:
        return ""
    if not isinstance(node, str):
        raise WorkflowSyntaxError(f"{context}: expected a scalar")
    return node


def strip_comment(text: str) -> str:
    quote = None
    for index, char in enumerate(text):
        if quote is None and char in "'\"":
            quote = char
        elif char == quote:
            quote = None
        elif (
            quote is None and char == "#" and (index == 0 or text[index - 1].isspace())
        ):
            return text[:index].rstrip()
    return text


class _Reader:
    def __init__(self, lines: list[str]) -> None:
        self.lines = lines
        self.index = 0

    def error(self, message: str) -> WorkflowSyntaxError:
        return WorkflowSyntaxError(f"line {self.index + 1}: {message}")

    def peek(self) -> tuple[int, str] | None:
        while self.index < len(self.lines):
            raw = self.lines[self.index]
            content = strip_comment(raw.strip())
            if content and content != "---":
                prefix = raw[: len(raw) - len(raw.lstrip())]
                if "\t" in prefix:
                    raise self.error("tab indentation")
                return len(prefix), content
            self.index += 1
        return None

    def node(self, indent: int) -> Node:
        line = self.peek()
        if line is None or line[0] < indent:
            return None
        actual, content = line
        if content == "-" or content.startswith("- "):
            return self.sequence(actual)
        return self.mapping(actual, None)

    def mapping(self, indent: int, first: str | None) -> dict[str, Node]:
        result: dict[str, Node] = {}
        while True:
            if first is None:
                line = self.peek()
                if line is None or line[0] < indent:
                    return result
                if line[0] > indent:
                    raise self.error("unexpected indentation")
                content = line[1]
                self.index += 1
            else:
                content, first = first, None
            entry = MAPPING_ENTRY.fullmatch(content)
            if entry is None:
                self.index -= 1
                raise self.error("expected a `key: value` entry")
            key = entry["key"]
            if key in result:
                self.index -= 1
                raise self.error(f"duplicate key `{key}`")
            result[key] = self.value(entry["value"] or "", indent)

    def sequence(self, indent: int) -> list[Node]:
        items: list[Node] = []
        while True:
            line = self.peek()
            if line is None or line[0] < indent:
                return items
            actual, content = line
            if actual > indent:
                raise self.error("unexpected indentation")
            if not (content == "-" or content.startswith("- ")):
                return items
            self.index += 1
            rest = content[1:].lstrip()
            column = indent + len(content) - len(rest)
            if not rest:
                items.append(self.node(indent + 1))
            elif MAPPING_ENTRY.fullmatch(rest):
                items.append(self.mapping(column, rest))
            else:
                items.append(self.value(rest, indent))

    def value(self, text: str, indent: int) -> Node:
        if not text:
            line = self.peek()
            if line is not None and line[0] > indent:
                return self.node(line[0])
            if line is not None and line[0] == indent and line[1].startswith("- "):
                return self.sequence(indent)
            return None
        if BLOCK_SCALAR.fullmatch(text):
            return self.block_scalar(indent)
        if text == "{}":
            parsed: Node = {}
        elif text.startswith(UNSUPPORTED_VALUE_START):
            raise self.error(f"unsupported YAML value `{text}`")
        else:
            parsed = self.flow_value(text)
        line = self.peek()
        if line is not None and line[0] > indent:
            raise self.error("multi-line plain scalars are unsupported")
        return parsed

    def flow_value(self, text: str) -> Node:
        if text.startswith("["):
            if not text.endswith("]") or any(char in text[1:-1] for char in "[]{}"):
                raise self.error("only single-line flat flow sequences are supported")
            inner = text[1:-1].strip()
            return (
                [self.flow_value(item.strip()) for item in inner.split(",")]
                if inner
                else []
            )
        if text.startswith("'"):
            if len(text) < 2 or not text.endswith("'"):
                raise self.error("unterminated single-quoted scalar")
            return text[1:-1].replace("''", "'")
        if text.startswith('"'):
            try:
                decoded = json.loads(text)
            except json.JSONDecodeError as error:
                raise self.error("unsupported double-quoted scalar") from error
            if not isinstance(decoded, str):
                raise self.error("unsupported double-quoted scalar")
            return decoded
        return text

    def block_scalar(self, indent: int) -> str:
        body: list[str] = []
        while self.index < len(self.lines):
            raw = self.lines[self.index]
            if raw.strip() and len(raw) - len(raw.lstrip(" ")) <= indent:
                break
            body.append(raw)
            self.index += 1
        content = [line for line in body if line.strip()]
        margin = min((len(line) - len(line.lstrip(" ")) for line in content), default=0)
        return "\n".join(line[margin:] for line in body).rstrip("\n")
