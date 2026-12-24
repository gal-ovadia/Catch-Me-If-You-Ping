"""Calls the Overseer (the course's REST service) over HTTP, with retries.

Nothing here prints. The caller gets errors through the `on_error` function.
"""
import http.client
import json
import time
import urllib.error
import urllib.request

OVERSEER_URL = "http://172.30.0.1:8000"   # only reachable from the lab
HEALTH_TIMEOUT = 3          # seconds
ATTEMPT_TIMEOUT = 60        # seconds without an answer before we try again
TOTAL_TIMEOUT = 100         # seconds for all the attempts together
FIRST_RETRY_DELAY = 1       # seconds; doubles after every failure...
MAX_RETRY_DELAY = 16        # ...until it reaches this
TOO_MANY_REQUESTS = 429     # HTTP status: we passed the rate limit

# An HTTP proxy cannot reach the lab network, so ignore any proxy settings.
opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))


class OverseerUnavailable(Exception):
    """We gave up on getting a verdict from the Overseer."""


def is_online(base_url):
    """Ask GET /health if the Overseer is online."""
    try:
        with opener.open(base_url + "/health", timeout=HEALTH_TIMEOUT) as reply:
            return json.load(reply) == {"status": "online"}
    except (OSError, http.client.HTTPException, ValueError):
        return False


def ask_once(base_url, body, timeout):
    """One POST /adjudicate. Returns (winner, rationale) or raises an error."""
    request = urllib.request.Request(base_url + "/adjudicate", body,
                                     {"Content-Type": "application/json"})
    with opener.open(request, timeout=timeout) as reply:
        answer = json.load(reply)
    # Do not trust the answer blindly: check it before we use it.
    if (not isinstance(answer, dict)
            or answer.get("winner") not in (0, 1)
            or not isinstance(answer.get("rationale"), str)):
        raise ValueError("the Overseer sent a malformed verdict")
    return answer["winner"], answer["rationale"]


def requested_delay(error):
    """Seconds the Overseer asked us to wait (Retry-After), or None."""
    value = error.headers.get("Retry-After", "")
    return int(value) if value.isdecimal() else None


def judge(base_url, petitions, on_error):
    """Ask for a verdict on two (citizen, text) pairs, and retry on failure.

    Returns (winner, rationale). Raises OverseerUnavailable if there is no
    verdict in TOTAL_TIMEOUT seconds, or if trying again cannot help.
    """
    body = json.dumps({"petitions": [{"citizen": citizen, "text": text}
                                     for citizen, text in petitions]}).encode()
    deadline = time.monotonic() + TOTAL_TIMEOUT
    retry_delay = FIRST_RETRY_DELAY
    while True:
        delay = retry_delay
        remaining = deadline - time.monotonic()
        try:
            return ask_once(base_url, body, min(ATTEMPT_TIMEOUT, remaining))
        except urllib.error.HTTPError as error:   # status code is not 200
            on_error(f"HTTP {error.code}")
            if 400 <= error.code < 500 and error.code != TOO_MANY_REQUESTS:
                # 4xx: our request is wrong, sending it again will not help.
                raise OverseerUnavailable(f"HTTP {error.code}") from error
            asked = requested_delay(error)
            if asked is not None:
                delay = asked
        except (OSError, http.client.HTTPException, ValueError) as error:
            # Timed out, unreachable, cut in the middle, or not valid JSON.
            on_error(str(error) or type(error).__name__)
        if time.monotonic() + delay >= deadline:
            raise OverseerUnavailable("no verdict in time")
        time.sleep(delay)   # only this pair's thread sleeps
        retry_delay = min(retry_delay * 2, MAX_RETRY_DELAY)
