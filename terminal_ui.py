"""User interface of the Terminal: everything that prints or asks for input."""
import contextlib
import sys
import threading
import time

import packets

# design
RED, GREEN, YELLOW, CYAN = "\033[91m", "\033[92m", "\033[93m", "\033[96m"
BOLD, GRAY, RESET = "\033[1m", "\033[90m", "\033[0m"
LINE = "=" * 60
LETTER_DELAY = 0.02         # seconds between letters in the typewriter effect
MAX_TYPING_TIME = 4         # a long rationale is typed faster, to fit in this

# Colors and animation only make sense on a real screen, not in a log file.
IS_SCREEN = sys.stdout.isatty()


def show(text, color=""):
    print(f"{color}{text}{RESET}" if IS_SCREEN else text, flush=True)


def show_banner():
    show(f"{LINE}\n   [ O_O ]   RATION TERMINAL\n"
         f"             The Overseer is watching.\n{LINE}", BOLD + CYAN)


def ask_name(previous):
    """Ask for a citizen name. Enter alone reuses the previous one."""
    hint = f" [Enter = {previous}]" if previous else ""
    while True:
        name = input(f"\nCitizen name{hint}: ").strip() or previous
        if not name:
            show("A citizen must have a name.", YELLOW)
            continue
        sent = packets.encode_name(name).decode("utf-8")
        if sent != name:
            show(f"The name is too long, it will be sent as: {sent}", YELLOW)
        return sent


def ask_petition(previous):
    """Ask for a petition that fits. Enter alone reuses the previous one."""
    hint = " [Enter = same as before]" if previous else ""
    while True:
        petition = input(f"Your petition{hint}: ").strip() or previous
        # The limit is in bytes, not letters: a Hebrew letter takes 2 bytes.
        size = len(petition.encode("utf-8", "replace"))
        if 1 <= size <= packets.MAX_PETITION_BYTES:
            show(f"{size}/{packets.MAX_PETITION_BYTES} bytes used", GRAY)
            return petition
        show(f"A petition must be 1 to {packets.MAX_PETITION_BYTES} bytes, "
             f"this one is {size}.", YELLOW)


@contextlib.contextmanager
def seconds_counter(message):
    """Show how many seconds have passed while the `with` block is running."""
    show(message, CYAN)
    finished = threading.Event()

    def count():
        start = time.monotonic()
        # wait(1) sleeps for a second, or returns True once we are finished.
        while not finished.wait(1):
            seconds = int(time.monotonic() - start)
            print(f"\r{GRAY}  ... {seconds}s{RESET}", end="", flush=True)

    counter = threading.Thread(target=count, daemon=True)
    if IS_SCREEN:
        counter.start()
    try:
        yield
    finally:  # runs even if the block failed, so the counter always stops
        finished.set()
        if IS_SCREEN:
            counter.join()
            print("\r\033[K", end="", flush=True)  # erase the counter line


def type_slowly(text):
    """Typewriter effect for the Overseer's rationale."""
    if not IS_SCREEN or not text:
        print(text, flush=True)
        return
    delay = min(LETTER_DELAY, MAX_TYPING_TIME / len(text))
    for letter in text:
        print(letter, end="", flush=True)
        time.sleep(delay)
    print()


def show_verdict(result, rival_name, rationale):
    titles = {
        packets.RESULT_GRANTED: ("RATION GRANTED", GREEN),
        packets.RESULT_DENIED: ("RATION DENIED", RED),
        packets.RESULT_UNAVAILABLE: ("THE OVERSEER IS UNAVAILABLE", YELLOW),
    }
    title, color = titles[result]
    show(f"\n{LINE}\n   {title}\n{LINE}", BOLD + color)
    show(f"Rival: {rival_name}")
    type_slowly(rationale)


def show_statistics(stats):
    judged = stats["won"] + stats["lost"]
    show(f"\nRations won: {stats['won']} of {judged}", BOLD)
    if judged:
        show(f"Win rate: {100 * stats['won'] / judged:.0f}%   "
             f"Average wait: {stats['wait_seconds'] / judged:.1f}s", GRAY)
    show(f"Overseer unavailable: {stats['unavailable']}   "
         f"Failed connections: {stats['failures']}", GRAY)
23