#!/usr/bin/env python3
"""The Depot (server). Run: python3 depot.py   Stop: Ctrl+C

To test on one computer, with mock_overseer.py: python3 depot.py --local
"""
import pathlib
import re
import sys
import threading
import time

import depot_network as network
import depot_ui as ui
import overseer_client as overseer
import packets

DEPOT_NAME = "The Last Crumb"   # TODO: put your team's name here
RIVAL_WAIT = 30                 # seconds; the assignment says at least 30
ACCEPT_RETRY_DELAY = 1          # seconds
ANONYMOUS = "Anonymous"         # for a Terminal that sent an empty name

FAKE_RIVAL_NAME = "Gary from Accounting"
FAKE_PETITION_FILE = pathlib.Path(__file__).with_name("worst-petition.txt")

UNAVAILABLE_MESSAGE = ("The Overseer is unavailable. Nobody eats and nobody "
                       "is blamed. Please try again.")

# For tests on one computer (--local)
LOCAL_BROADCAST = "127.255.255.255"
LOCAL_OVERSEER = "http://127.0.0.1:8000"


class Citizen:
    """One side of a pair. A fake rival has no socket."""

    def __init__(self, name, petition, sock=None):
        self.name = name or ANONYMOUS
        self.petition = petition
        self.sock = sock
        self.finished = threading.Event()   # set after the verdict was sent


class WaitingList:
    """Citizens without a rival. The lock lets one thread in at a time."""

    def __init__(self):
        self.lock = threading.Lock()
        self.citizens = []

    def find_rival(self, citizen):
        """Return a waiting rival, or add `citizen` to the list and return None.

        Both happen under one lock. Otherwise two citizens could arrive
        together, both see an empty list, and both wait.
        """
        with self.lock:
            while self.citizens:
                rival = self.citizens.pop(0)   # first come, first served
                if network.is_connected(rival.sock):
                    return rival
            self.citizens.append(citizen)
            return None

    def leave(self, citizen):
        """Leave the list. Returns False if a rival already took us."""
        with self.lock:
            if citizen in self.citizens:
                self.citizens.remove(citizen)
                return True
            return False


class Depot:
    def __init__(self, overseer_url, fake_petition):
        self.overseer_url = overseer_url
        self.fake_petition = fake_petition
        self.waiting = WaitingList()
        self.dashboard = ui.Dashboard()

    # ---------- One Terminal, in its own thread ----------

    def serve_terminal(self, sock, ip):
        """Handle one Terminal, from its petition to its verdict."""
        with sock:   # closes the socket however this ends
            try:
                name, petition = network.receive_petition(sock)
            except (OSError, ValueError) as error:
                self.dashboard.add("failed_terminals")
                ui.log(f"Rejected a Terminal at {ip}: {error}", ui.RED)
                return
            citizen = Citizen(name, petition, sock)
            ui.log(f"Petition from {citizen.name} at {ip}")
            self.pair_and_judge(citizen)
            network.say_goodbye(sock)

    def pair_and_judge(self, citizen):
        """Find a rival. The second citizen's thread judges for both."""
        rival = self.waiting.find_rival(citizen)
        if rival:
            self.judge_pair(rival, citizen)
            return

        ui.log(f"{citizen.name} is waiting for a rival", ui.GRAY)
        if citizen.finished.wait(RIVAL_WAIT):
            return   # a rival came, and its thread sent our verdict
        if not self.waiting.leave(citizen):
            citizen.finished.wait()   # a rival came, the Overseer is thinking
            return
        if not network.is_connected(citizen.sock):
            self.dashboard.add("failed_terminals")
            ui.log(f"{citizen.name} left before a rival came", ui.RED)
            return
        self.dashboard.add("fake_rivals")
        self.judge_pair(citizen, Citizen(FAKE_RIVAL_NAME, self.fake_petition))

    # ---------- One pair ----------

    def judge_pair(self, first, second):
        """Get a verdict and send it to both citizens."""
        ui.log(f"{first.name} vs {second.name}: the Overseer is thinking...",
               ui.YELLOW)
        try:
            results, rationale = self.get_verdict(first, second)
            self.send_result(first, results[0], second.name, rationale)
            self.send_result(second, results[1], first.name, rationale)
        finally:
            # Always wake the other thread, even after an unexpected error.
            first.finished.set()
            second.finished.set()
        self.dashboard.show()

    def get_verdict(self, first, second):
        """Returns ((result of first, result of second), rationale)."""
        start = time.monotonic()
        try:
            winner, rationale = overseer.judge(
                self.overseer_url,
                [(first.name, first.petition), (second.name, second.petition)],
                self.on_overseer_error)
        except overseer.OverseerUnavailable as error:
            self.dashboard.add("unavailable")
            ui.log(f"No verdict: {error}", ui.RED)
            return (packets.RESULT_UNAVAILABLE,) * 2, UNAVAILABLE_MESSAGE

        self.dashboard.add_verdict_time(time.monotonic() - start)
        names = (first.name, second.name)
        ui.log(f"{names[winner]} eats tonight", ui.GREEN)
        results = [packets.RESULT_DENIED, packets.RESULT_DENIED]
        results[winner] = packets.RESULT_GRANTED
        return results, use_names(rationale, names)

    def send_result(self, citizen, result, rival_name, rationale):
        """Send a verdict. A failure here must not hurt the other citizen."""
        if citizen.sock is None:
            return   # the fake rival
        try:
            network.send_verdict(citizen.sock, result, rival_name, rationale)
            self.dashboard.add("served")
        except OSError as error:
            self.dashboard.add("failed_terminals")
            ui.log(f"Could not send the verdict to {citizen.name}: {error}",
                   ui.RED)

    def on_overseer_error(self, reason):
        self.dashboard.add("overseer_errors")
        ui.log(f"Overseer error: {reason}", ui.RED)

    # ---------- The main loop ----------

    def accept_forever(self, server):
        """Give every Terminal that connects its own thread."""
        while True:
            try:
                sock, (ip, _port) = server.accept()   # sleeps until one comes
            except OSError as error:   # for example, too many open files
                ui.log(f"Cannot accept a Terminal: {error}", ui.RED)
                time.sleep(ACCEPT_RETRY_DELAY)
                continue
            threading.Thread(target=self.serve_terminal, args=(sock, ip),
                             daemon=True).start()


def use_names(rationale, names):
    """Replace "petition 0" and "petition 1" with the citizens' names."""
    return re.sub(r"\bpetition ([01])\b",
                  lambda match: names[int(match[1])],
                  rationale, flags=re.IGNORECASE)


def load_fake_petition():
    """Read the fake rival's petition, and check that it is legal."""
    text = FAKE_PETITION_FILE.read_text(encoding="utf-8").strip()
    if not 1 <= len(text.encode("utf-8")) <= packets.MAX_PETITION_BYTES:
        raise ValueError(f"{FAKE_PETITION_FILE.name} must be 1 to "
                         f"{packets.MAX_PETITION_BYTES} bytes")
    return text


def on_offer_change(error):
    if error:
        ui.log(f"Cannot send offers: {error}", ui.RED)
    else:
        ui.log("Sending offers again", ui.GREEN)


def main():
    if sys.argv[1:] not in ([], ["--local"]):
        sys.exit("Usage: python3 depot.py [--local]")
    local = "--local" in sys.argv
    overseer_url = LOCAL_OVERSEER if local else overseer.OVERSEER_URL
    broadcast = LOCAL_BROADCAST if local else network.BROADCAST_ADDRESS

    try:
        depot = Depot(overseer_url, load_fake_petition())
    except (OSError, ValueError) as error:
        sys.exit(f"Cannot load the fake petition: {error}")

    ui.show_banner(DEPOT_NAME)
    server, tcp_port = network.open_server()
    with server:
        ui.log("Depot started, listening on IP address "
               f"{network.find_my_ip()}")
        ui.log(f"TCP port {tcp_port}", ui.GRAY)
        # daemon=True: this thread does not keep the program alive on Ctrl+C.
        threading.Thread(
            target=network.broadcast_offers,
            args=(tcp_port, DEPOT_NAME, broadcast, on_offer_change),
            daemon=True).start()
        if overseer.is_online(overseer_url):
            ui.log("The Overseer is online", ui.GREEN)
        else:
            ui.log("The Overseer does not answer yet. Starting anyway.",
                   ui.YELLOW)
        depot.accept_forever(server)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        ui.show("\nDepot closed. The hungry may go home.", ui.CYAN)
