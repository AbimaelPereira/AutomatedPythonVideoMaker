"""`uv run python -m worker [--once]`: consome app_jobs e, a cada volta, as publicações."""

import argparse
import time

from app.core.db import SessionLocal
from worker.loop import step


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--once", action="store_true", help="esvazia a fila (jobs e publicações vencidas) e sai")
    ap.add_argument("--interval", type=float, default=1.0)
    args = ap.parse_args()
    with SessionLocal() as session:
        n = 0
        while True:
            ran, published = step(session)
            n += ran
            if not (ran or published):
                if args.once:
                    break
                time.sleep(args.interval)
        print(f"{n} jobs executados")


if __name__ == "__main__":
    main()
