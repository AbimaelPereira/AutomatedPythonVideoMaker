"""`uv run python -m worker [--once]`: consome app_jobs com executores falsos."""

import argparse
import time

from app.core.db import SessionLocal
from worker.loop import drain, run_one


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--once", action="store_true", help="esvazia a fila e sai")
    ap.add_argument("--interval", type=float, default=1.0)
    args = ap.parse_args()
    with SessionLocal() as session:
        if args.once:
            print(f"{drain(session)} jobs executados")
            return
        while True:
            if not run_one(session):
                time.sleep(args.interval)


if __name__ == "__main__":
    main()
