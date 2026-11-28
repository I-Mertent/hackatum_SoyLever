"""Time limits for live LLM calls (actor, appraisal, review).

The OpenAI SDK's defaults wait up to 600 s for a response and then retry twice on their
own, so a single stalled connection could freeze a chat turn for half an hour. Every
live call therefore passes an explicit timeout, and the clients the modules create
retry at most ``CLIENT_MAX_RETRIES`` times. Each limit can be changed with an
environment variable, in seconds (see the module that uses it).
"""

import os

CLIENT_MAX_RETRIES = 1


def seconds(env: str, default: float) -> float:
    """``env`` as a positive number of seconds, or ``default`` if unset or invalid."""
    try:
        value = float(os.environ.get(env, ""))
    except ValueError:
        return default
    return value if value > 0 else default
