"""Serve a built browser playground on localhost with portable MIME types."""

import argparse
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from scripts.common import ROOT


class PlaygroundHandler(SimpleHTTPRequestHandler):
    # typeshed declares this as an instance attribute, so a ClassVar override fails mypy.
    extensions_map = {  # noqa: RUF012 - see comment above
        **SimpleHTTPRequestHandler.extensions_map,
        ".mjs": "text/javascript",
        ".js": "text/javascript",
        ".wasm": "application/wasm",
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--directory", type=Path, default=ROOT / "target" / "playground"
    )
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    if not (args.directory / "index.html").is_file():
        parser.error(f"Build the playground first: {args.directory}")

    handler = partial(PlaygroundHandler, directory=args.directory.resolve())
    with ThreadingHTTPServer(("127.0.0.1", args.port), handler) as server:
        print(f"Playground: http://127.0.0.1:{server.server_port}/", flush=True)
        server.serve_forever()


if __name__ == "__main__":
    main()
