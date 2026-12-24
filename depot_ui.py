"""Screen of the Depot: log lines and the dashboard."""
import threading
import time

from terminal_ui import (BOLD, CYAN, GRAY, GREEN, IS_SCREEN, LINE, RED, RESET,
                         YELLOW)

# Many threads print. The lock keeps their lines from mixing.
print_lock = threading.Lock()


def show(text, color=""):
    with print_lock:
        print(f"{color}{text}{RESET}" if IS_SCREEN else text, flush=True)


def log(text, color=""):
    show(f"[{time.strftime('%H:%M:%S')}] {text}", color)


def show_banner(depot_name):
    show(f"{LINE}\n   [ $_$ ]   RATION DEPOT: {depot_name}\n"
         f"             One eats. One does not.\n{LINE}", BOLD + CYAN)


class Dashboard:
    """Counts what happened tonight. Safe to use from many threads."""

    def __init__(self):
        self.lock = threading.Lock()
        self.served = 0             # Terminals that received a verdict
        self.failed_terminals = 0   # bad petitions and lost connections
        self.fake_rivals = 0
        self.overseer_errors = 0
        self.unavailable = 0        # pairs that got 0xF
        self.verdict_times = []     # seconds, one for each judged pair

    def add(self, counter):
        """Add 1 to a counter, given by its name."""
        with self.lock:   # "+= 1" is a read and a write, so it needs a lock
            setattr(self, counter, getattr(self, counter) + 1)

    def add_verdict_time(self, seconds):
        with self.lock:
            self.verdict_times.append(seconds)

    def show(self):
        with self.lock:
            times = self.verdict_times
            slowest = max(times, default=0)
            average = sum(times) / len(times) if times else 0
            text = (f"{LINE}\n"
                    f"  Terminals served: {self.served}   "
                    f"Terminals failed: {self.failed_terminals}\n"
                    f"  Pairs judged: {len(times)}   "
                    f"Fake rivals: {self.fake_rivals}   "
                    f"No verdict: {self.unavailable}\n"
                    f"  Overseer errors survived: {self.overseer_errors}\n"
                    f"  Verdict time: average {average:.1f}s, "
                    f"slowest {slowest:.1f}s\n{LINE}")
        show(text, CYAN)
