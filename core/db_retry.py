"""
Retry a database operation that MariaDB cancelled because of a deadlock.

We always lock rows in the same order, which prevents almost all deadlocks. MariaDB can still
choose to cancel one of two busy transactions (error 1213), and the right response is simply to
run it again. Never use this on something that talks to the outside world (such as an M-Pesa
request), because a retry would repeat it.
"""
import functools
import logging
import random
import time

from django.db import OperationalError, connection

logger = logging.getLogger(__name__)

DEADLOCK = 1213
LOCK_WAIT_TIMEOUT = 1205


def is_retryable(exc):
    return isinstance(exc, OperationalError) and bool(exc.args) and exc.args[0] in (DEADLOCK, LOCK_WAIT_TIMEOUT)


def retry_on_deadlock(attempts=3):
    def decorator(func):
        @functools.wraps(func)
        def wrapper(*args, **kwargs):
            for attempt in range(1, attempts + 1):
                try:
                    return func(*args, **kwargs)
                except OperationalError as exc:
                    # Inside someone else's open transaction we cannot safely start over: pass it up.
                    if not is_retryable(exc) or connection.in_atomic_block or attempt == attempts:
                        raise
                    logger.warning("Database deadlock in %s (attempt %s of %s): trying again", func.__name__, attempt, attempts)
                    time.sleep(random.uniform(0.02, 0.1) * attempt)

        return wrapper

    return decorator
