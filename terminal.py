#!/usr/bin/env python3
"""The Terminal (client). Run: python3 terminal.py   Stop: Ctrl+C"""
import time

import packets
import terminal_network as network
import terminal_ui as ui

# The three states of the Terminal
STARTUP = "startup"
LOOKING = "looking for a Depot"
WAITING = "waiting for a verdict"

RETRY_DELAY = 3             # seconds to wait if we cannot listen for offers
BLOCK_SECONDS = 10          # how long to avoid a Depot that failed

RESULT_TO_STATISTIC = {
    packets.RESULT_GRANTED: "won",
    packets.RESULT_DENIED: "lost",
    packets.RESULT_UNAVAILABLE: "unavailable",
}


def run_round(ip, tcp_port, name, petition, stats):
    """One full round with a Depot: connect, send, wait, show the verdict."""
    with network.connect(ip, tcp_port) as sock:  # `with` closes the socket
        network.send_petition(sock, name, petition)
        start = time.monotonic()
        with ui.seconds_counter("Petition sent. Waiting for a rival and for "
                                "the Overseer..."):
            result, rival_name, rationale = network.receive_verdict(sock)
    stats[RESULT_TO_STATISTIC[result]] += 1
    if result != packets.RESULT_UNAVAILABLE:
        stats["wait_seconds"] += time.monotonic() - start
    ui.show_verdict(result, rival_name, rationale)
    ui.show_statistics(stats)


def run_terminal():
    """Move between the three states forever."""
    stats = {"won": 0, "lost": 0, "unavailable": 0, "failures": 0,
             "wait_seconds": 0.0}
    name, petition = "", ""
    blocked_until = {}      # (ip, port) of a failed Depot -> when to retry it
    state = STARTUP

    while True:
        if state == STARTUP:
            name = ui.ask_name(name)
            petition = ui.ask_petition(petition)
            state = LOOKING

        elif state == LOOKING:
            try:
                with ui.seconds_counter(
                        "\nTerminal started, listening for offers..."):
                    ip, tcp_port, depot_name = network.find_depot(blocked_until)
            except OSError as error:
                ui.show(f"Cannot listen for offers: {error}", ui.RED)
                time.sleep(RETRY_DELAY)
                continue
            ui.show(f"Received offer from Depot {depot_name} at {ip}", ui.GREEN)
            state = WAITING

        elif state == WAITING:
            try:
                run_round(ip, tcp_port, name, petition, stats)
                state = STARTUP
            except (OSError, ValueError) as error:
                # OSError: refused, disconnected or timed out.
                # ValueError: the Depot sent a corrupted packet.
                stats["failures"] += 1
                blocked_until[(ip, tcp_port)] = time.monotonic() + BLOCK_SECONDS
                ui.show(f"Depot {depot_name} failed: {error}. "
                        "Your petition is kept, looking for a Depot again.",
                        ui.RED)
                state = LOOKING


def main():
    ui.show_banner()
    try:
        run_terminal()
    except (KeyboardInterrupt, EOFError):  # Ctrl+C or Ctrl+D
        ui.show("\nTerminal stopped. Stay hungry, citizen.", ui.CYAN)


if __name__ == "__main__":
    main()
