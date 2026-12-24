#!/usr/bin/env python3
"""A fake Overseer for testing the Depot at home. Not for submission.

Give it a list of behaviours, one per request:
    python3 mock_overseer.py busy crash ok
The last behaviour repeats for all later requests.
"""
import http.server
import json
import sys
import threading
import time

ADDRESS = ("127.0.0.1", 8000)
THINKING_TIME = 3
BUSY_SECONDS = 4
HANG_SECONDS = 3600
MAX_TEXT = 1024             # characters
MAX_NAME = 32
BEHAVIOURS = {
    "ok": "a verdict after a few seconds (the longer petition wins)",
    "busy": "429 with a Retry-After header",
    "crash": "500",
    "refuse": "400, as if our request was wrong",
    "garbage": "200, but the body is not JSON",
    "drop": "close the connection without an answer",
    "hang": "never answer",
}

behaviours = sys.argv[1:] or ["ok"]
behaviours_lock = threading.Lock()


def next_behaviour():
    with behaviours_lock:
        return behaviours.pop(0) if len(behaviours) > 1 else behaviours[0]


def is_legal(request):
    """Check the request the way the assignment describes it."""
    try:
        petitions = request["petitions"]
        return len(petitions) == 2 and all(
            1 <= len(p["text"]) <= MAX_TEXT and len(p["citizen"]) <= MAX_NAME
            for p in petitions)
    except (KeyError, TypeError):
        return False


class Overseer(http.server.BaseHTTPRequestHandler):
    def reply(self, status, body, headers=()):
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        for name, value in headers:
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(body)

    def reply_json(self, status, answer, headers=()):
        self.reply(status, json.dumps(answer).encode(), headers)

    def do_GET(self):
        if self.path == "/health":
            self.reply_json(200, {"status": "online"})
        else:
            self.reply_json(404, {"error": "not found"})

    def do_POST(self):
        size = int(self.headers.get("Content-Length", 0))
        try:
            request = json.loads(self.rfile.read(size))
        except ValueError:
            request = None
        if (self.path != "/adjudicate" or not is_legal(request)
                or self.headers.get("Content-Type") != "application/json"):
            self.reply_json(400, {"error": "bad request"})
            return

        behaviour = next_behaviour()
        print(f"behaviour: {behaviour}", flush=True)
        if behaviour == "ok":
            time.sleep(THINKING_TIME)
            lengths = [len(p["text"]) for p in request["petitions"]]
            winner = 0 if lengths[0] >= lengths[1] else 1
            self.reply_json(200, {
                "winner": winner,
                "rationale": f"Petition {winner} made an effort. "
                             f"The author of petition {1 - winner} did not."})
        elif behaviour == "busy":
            self.reply_json(429, {"error": "too many requests"},
                            [("Retry-After", str(BUSY_SECONDS))])
        elif behaviour == "crash":
            self.reply_json(500, {"error": "the Overseer has a headache"})
        elif behaviour == "refuse":
            self.reply_json(400, {"error": "bad request"})
        elif behaviour == "garbage":
            self.reply(200, b"<html>not JSON</html>")
        elif behaviour == "hang":
            time.sleep(HANG_SECONDS)
        # "drop": send nothing; the connection closes when we return


if __name__ == "__main__":
    if not set(behaviours) <= set(BEHAVIOURS):
        sys.exit("Choose from:\n" + "\n".join(
            f"  {name}: {meaning}" for name, meaning in BEHAVIOURS.items()))
    print(f"Mock Overseer listening on {ADDRESS[0]}:{ADDRESS[1]}", flush=True)
    try:
        http.server.ThreadingHTTPServer(ADDRESS, Overseer).serve_forever()
    except KeyboardInterrupt:
        pass
