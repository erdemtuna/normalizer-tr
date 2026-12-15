import argparse
from pathlib import Path
from typing import TYPE_CHECKING

from .consumer import consume, prepare
from .evidence import finalize
from .wheel import wheel

if TYPE_CHECKING:
    from collections.abc import Callable


def main() -> None:
    actions: dict[str, Callable[[Path], object]] = {
        "prepare": prepare,
        "wheel": wheel,
        "consume": consume,
        "finalize": finalize,
    }
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=tuple(actions))
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    actions[args.action](args.output)


if __name__ == "__main__":
    main()
