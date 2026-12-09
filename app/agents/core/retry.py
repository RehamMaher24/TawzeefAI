"""Simple retry helper for external tool and service calls."""

import time

from app.agents.config import settings as config


def run_with_retry(func, *args, retries=None, delay=None, non_retryable=(), **kwargs):
    """Run a function and retry a few times if a temporary error happens."""
    max_attempts = retries if retries is not None else config.MAX_RETRIES
    wait_time = delay if delay is not None else config.RETRY_BASE_DELAY

    last_error = None
    for attempt in range(1, max_attempts + 1):
        try:
            return func(*args, **kwargs)
        except non_retryable:
            raise
        except Exception as error:
            last_error = error
            if attempt < max_attempts and wait_time > 0:
                time.sleep(wait_time)

    raise last_error
