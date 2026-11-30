import argparse
import getpass
import os

import uvicorn

from .server import create_app


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Run the local Greenview proposal workspace.")
    parser.add_argument("--database", default="data/generated/pricing.sqlite3")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    key = os.environ.get("QUOTEAI_REVIEW_KEY") or getpass.getpass("Set a staff review key for this run: ")
    app = create_app(args.database, key, getpass.getuser())
    uvicorn.run(app, host="127.0.0.1", port=args.port)
