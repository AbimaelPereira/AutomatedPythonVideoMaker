"""`uv run python -m worker [--once] [--concurrency N]`: consome app_jobs (N threads) e, na thread 0, as publicações."""

import argparse

from app.core.config import settings
from app.core.db import SessionLocal
from worker.loop import serve
from app.generations import service as generations
from worker.recovery import recover_orphans


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--once", action="store_true", help="esvazia a fila (jobs e publicações vencidas) e sai")
    ap.add_argument("--interval", type=float, default=1.0)
    ap.add_argument("--concurrency", type=int, default=None, help="threads de jobs (default: WORKER_CONCURRENCY)")
    args = ap.parse_args()
    with SessionLocal() as session:  # antes das threads: órfãos de um worker que caiu
        recover_orphans(session)
        generations.recover_orphans(session)
    n = serve(args.concurrency or settings.WORKER_CONCURRENCY, SessionLocal, args.once, args.interval,
              gen_concurrency=settings.GENERATIONS_CONCURRENCY)
    print(f"{n} jobs executados")


if __name__ == "__main__":
    main()
