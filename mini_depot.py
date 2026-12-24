#!/usr/bin/env python3
"""A tiny fake Depot for testing the Terminal on one computer. Not for submission.

It never calls the Overseer. Give it a list of behaviours, one per connection:
    python3 mini_depot.py disconnect win lose
The last behaviour repeats for all later connections.
"""
import socket
import sys
import threading
import time

import packets

OFFER_PORT = 13137
LOCAL_BROADCAST = "127.255.255.255"   # stays inside this computer
DEPOT_NAME = "Mini Depot"
PETITION_TIMEOUT = 10
BEHAVIOURS = ("win", "lose", "unavailable", "split", "disconnect", "half",
              "garbage", "silent")


def send_offers(tcp_port):
    """Broadcast a bad packet and then a real offer, once every second."""
    offer = packets.pack_offer(tcp_port, DEPOT_NAME)
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        while True:
            sock.sendto(b"noise", (LOCAL_BROADCAST, OFFER_PORT))
            sock.sendto(offer, (LOCAL_BROADCAST, OFFER_PORT))
            time.sleep(1)


def answer(sock, behaviour):
    name, petition = packets.receive_petition(
        sock, time.monotonic() + PETITION_TIMEOUT)
    print(f"{behaviour}: petition from {name}: {petition[:60]}", flush=True)
    time.sleep(2)  # pretend that the Overseer is thinking
    win = packets.pack_verdict(packets.RESULT_GRANTED, "Boris",
                               f"{name} wrote a better petition than Boris.")
    if behaviour == "win":
        sock.sendall(win)
    elif behaviour == "lose":
        sock.sendall(packets.pack_verdict(packets.RESULT_DENIED, "Boris",
                                          "Boris was more convincing."))
    elif behaviour == "unavailable":
        sock.sendall(packets.pack_verdict(packets.RESULT_UNAVAILABLE, "Boris",
                                          "The Overseer did not answer."))
    elif behaviour == "split":       # one byte at a time
        for i in range(len(win)):
            sock.sendall(win[i:i + 1])
            time.sleep(0.01)
    elif behaviour == "half":        # disconnect in the middle of the verdict
        sock.sendall(win[:20])
    elif behaviour == "garbage":     # wrong magic cookie
        sock.sendall(b"HTTP/1.1 200 OK\r\n\r\n")
    elif behaviour == "silent":      # never answers
        time.sleep(3600)
    # "disconnect": send nothing; the connection closes when we return


def main():
    behaviours = sys.argv[1:] or ["win"]
    if not set(behaviours) <= set(BEHAVIOURS):
        sys.exit(f"Choose from: {', '.join(BEHAVIOURS)}")
    with socket.create_server(("", 0)) as server:  # port 0 = any free port
        port = server.getsockname()[1]
        threading.Thread(target=send_offers, args=(port,), daemon=True).start()
        print(f"Mini Depot listening on TCP port {port}", flush=True)
        while True:
            behaviour = behaviours.pop(0) if len(behaviours) > 1 else behaviours[0]
            connection, _address = server.accept()
            with connection:
                try:
                    answer(connection, behaviour)
                except (OSError, ValueError) as error:
                    print(f"Connection failed: {error}", flush=True)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
