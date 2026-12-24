"""Network side of the Terminal. Nothing here prints or asks for input."""
import socket
import time

import packets

OFFER_PORT = 13137          # fixed by the assignment
ANY_ADDRESS = ""            # listen on all network interfaces
UDP_BUFFER_SIZE = 2048      # larger than any offer
CONNECT_TIMEOUT = 5         # seconds to connect and to send the petition
VERDICT_TIMEOUT = 180       # our guess: a Depot may wait 30+ s for a rival


def find_depot(blocked_until):
    """Wait for a valid offer. Returns (ip, tcp_port, depot_name).

    `blocked_until` maps (ip, port) of a Depot that failed to the time when
    we may try it again.
    """
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        # Lets two Terminals on the same computer listen on the same port.
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEPORT, 1)
        sock.bind((ANY_ADDRESS, OFFER_PORT))
        while True:
            # recvfrom() sleeps until a packet arrives, so this loop is
            # not busy-waiting.
            data, (ip, _udp_port) = sock.recvfrom(UDP_BUFFER_SIZE)
            try:
                tcp_port, depot_name = packets.unpack_offer(data)
            except ValueError:
                continue  # interference on the shared network: ignore it
            if time.monotonic() >= blocked_until.get((ip, tcp_port), 0):
                return ip, tcp_port, depot_name


def connect(ip, tcp_port):
    """Open a TCP connection to a Depot."""
    return socket.create_connection((ip, tcp_port), timeout=CONNECT_TIMEOUT)


def send_petition(sock, citizen_name, petition):
    sock.sendall(packets.pack_petition(citizen_name, petition))


def receive_verdict(sock):
    """Returns (result, rival_name, rationale)."""
    return packets.receive_verdict(sock, time.monotonic() + VERDICT_TIMEOUT)
