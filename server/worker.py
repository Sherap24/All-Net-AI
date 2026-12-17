"""Standalone worker process: ``python -m server.worker``.

Runs the same job loop as the inline thread (``WORKER_INLINE=true``) against the
same ``DATABASE_URL`` and ``STORAGE_DIR``. Use it when the API runs with
``WORKER_INLINE=false``. Note: with local-disk storage the worker must share the
storage volume with the API (same machine/container volume).
"""

from __future__ import annotations

import argparse
import logging
import signal

from server.app import entitlements
from server.app.config import Settings
from server.app.db import init_db, make_engine, make_session_factory
from server.app.storage import LocalStorage
from server.app.worker import Worker


def build_worker(settings: Settings) -> Worker:
    entitlements.configure(settings.beta_all_pro)
    engine = make_engine(settings.database_url)
    init_db(engine)
    return Worker(settings, make_session_factory(engine), LocalStorage(settings.storage_dir))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="All Net AI analysis worker")
    ap.add_argument("--once", action="store_true", help="drain the queue once and exit")
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    worker = build_worker(Settings.from_env())
    worker.release_stale_claims()
    if args.once:
        n = worker.run_pending()
        logging.getLogger("allnet.worker").info("ran %d job(s)", n)
        return 0

    def _stop(*_):
        worker.stop(timeout=0)

    signal.signal(signal.SIGTERM, _stop)
    signal.signal(signal.SIGINT, _stop)
    worker.loop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
