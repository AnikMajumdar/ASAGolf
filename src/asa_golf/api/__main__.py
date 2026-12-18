"""Run the API for local development: `uv run --env-file .env python -m asa_golf.api`.

The server binds to 127.0.0.1 only, so it is not reachable from other machines. There is deliberately no
option to change the host: exposing the API needs authentication and a hosting decision first.
"""

import argparse

import uvicorn


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the ASA Golf API on 127.0.0.1 for local development.")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--reload", action="store_true", help="restart when source files change")
    args = parser.parse_args()
    uvicorn.run("asa_golf.api.app:app", host="127.0.0.1", port=args.port, reload=args.reload)


if __name__ == "__main__":
    main()
