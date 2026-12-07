"""CLI entry point for mandi-price-tracker."""

import argparse
import os
from pathlib import Path
import sys
import uvicorn

from .db import MandiStore
from .fetcher import DEFAULT_RESOURCE_ID, fetch_and_store, seed_sample_data
from .web import create_app


def _load_dotenv(path: Path) -> None:
    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        s = line.strip()
        if not s or s.startswith("#") or "=" not in s:
            continue
        k, v = s.split("=", 1)
        if k.strip() and k.strip() not in os.environ:
            os.environ[k.strip()] = v.strip().strip('"').strip("'")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="mandi-price-tracker", description="Agmarknet daily crop price tracker.")
    parser.add_argument("--db", default="mandi_prices.sqlite", help="SQLite DB path.")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_seed = sub.add_parser("seed", help="Load sample Agmarknet prices into SQLite.")
    p_seed.add_argument("--file", default="examples/sample_mandi_prices.json")

    p_fetch = sub.add_parser("fetch", help="Fetch latest prices from data.gov.in.")
    p_fetch.add_argument("--state", default="")
    p_fetch.add_argument("--force", action="store_true")

    p_serve = sub.add_parser("serve", help="Start FastAPI web dashboard.")
    p_serve.add_argument("--port", type=int, default=8002)
    return parser


def main(argv: list[str] | None = None) -> int:
    _load_dotenv(Path.cwd() / ".env")
    parser = build_parser()
    args = parser.parse_args(argv)
    db_path = Path(args.db)

    if args.cmd == "serve":
        sample = Path("examples/sample_mandi_prices.json")
        uvicorn.run(create_app(db_path, sample_path=sample), host="127.0.0.1", port=args.port)
        return 0

    store = MandiStore(db_path)
    try:
        if args.cmd == "seed":
            n = seed_sample_data(store, Path(args.file))
            print(f"Seeded {n} sample mandi price record(s).")
            return 0

        if args.cmd == "fetch":
            res = fetch_and_store(
                store=store,
                api_key=os.environ.get("DATA_GOV_API_KEY", ""),
                resource_id=os.environ.get("AGMARKNET_RESOURCE_ID", DEFAULT_RESOURCE_ID),
                state=args.state,
                ttl_minutes=float(os.environ.get("CACHE_TTL_MINUTES", "60") or 60),
                force=args.force,
            )
            print(f"[{res['status']}] {res['message']}")
            return 0
    finally:
        store.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
