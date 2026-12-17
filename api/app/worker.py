"""RQ worker entry point: `python -m app.worker`."""

from __future__ import annotations

import logging

from redis import Redis
from rq import Queue, Worker

from .config import get_settings


def main():
    logging.basicConfig(level=logging.INFO)
    url = get_settings().redis_url
    if not url:
        raise SystemExit("REDIS_URL is not set: the worker needs Redis")
    conn = Redis.from_url(url)
    Worker([Queue("emt", connection=conn)], connection=conn).work(with_scheduler=True)


if __name__ == "__main__":
    main()
