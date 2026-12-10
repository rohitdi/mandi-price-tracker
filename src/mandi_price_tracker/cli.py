"""CLI entry point for mandi-price-tracker."""

import argparse
import math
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


def _price_threshold(value: str) -> float:
    try:
        price = float(value)
    except ValueError:
        raise argparse.ArgumentTypeError("expected a finite non-negative price") from None
    if not math.isfinite(price) or price < 0:
        raise argparse.ArgumentTypeError("expected a finite non-negative price")
    return price


def _commodity(value: str) -> str:
    if not value.strip():
        raise argparse.ArgumentTypeError("commodity must not be empty")
    return value.strip()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="mandi-price-tracker", description="Agmarknet daily crop price tracker.")
    parser.add_argument("--db", default="mandi_prices.sqlite", help="SQLite DB path.")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_seed = sub.add_parser("seed", help="Load sample Agmarknet prices into SQLite.")
    p_seed.add_argument("--file", default="examples/sample_mandi_prices.json")

    p_fetch = sub.add_parser("fetch", help="Fetch latest prices from data.gov.in.")
    p_fetch.add_argument("--state", default="")
    p_fetch.add_argument("--force", action="store_true")

    p_alert = sub.add_parser("alert", help="Report latest cached modal prices above a threshold.")
    p_alert.add_argument("--commodity", required=True, type=_commodity)
    p_alert.add_argument("--above", required=True, type=_price_threshold, help="Strictly greater than this INR/quintal price.")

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

        if args.cmd == "alert":
            seen = set()
            matched = 0
            for row in store.search_prices(commodity=args.commodity, limit=-1):
                key = tuple(row[field] for field in ("state", "district", "market", "commodity", "variety"))
                if key in seen:
                    continue
                seen.add(key)
                if row["modal_price"] > args.above:
                    matched += 1
                    print(
                        f"{row['arrival_date']} {row['state']}/{row['district']}/{row['market']} "
                        f"{row['commodity']} ({row['variety']}): {row['modal_price']:g} > {args.above:g} INR/quintal"
                    )
            if not matched:
                print(f"No cached modal prices above {args.above:g} INR/quintal for {args.commodity}.")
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
