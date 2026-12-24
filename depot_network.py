"""Network side of the Depot, facing the Terminals. Nothing here prints."""
import socket
import time

import packets

OFFER_PORT = 13137                      # fixed by the assignment
BROADCAST_ADDRESS = "255.255.255.255"   # everyone on our network
OFFER_INTERVAL = 1                      # seconds, fixed by the assignment
ANY_ADDRESS = ""                        # accept on all network interfaces
ANY_FREE_PORT = 0                       # the system chooses, the offer tells
WAITING_CONNECTIONS = 100               # connections waiting for accept()
PETITION_TIMEOUT = 10                   # seconds to receive a whole petition
SEND_TIMEOUT = 5                        # seconds to send a verdict
GOODBYE_TIMEOUT = 2                     # seconds for the Terminal to close
DISCARD_SIZE = 1024
TEST_ADDRESS = ("172.30.0.1", 8000)     # any lab address, see find_my_ip()


def find_my_ip():
    """Our IP address on the lab network.

    connect() on a UDP socket sends nothing. It only makes the system choose
    which of our addresses it would use to reach TEST_ADDRESS.
    """
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        try:
            sock.connect(TEST_ADDRESS)
            return sock.getsockname()[0]
        except OSError:
            return "unknown"


def open_server():
    """Open the TCP socket for petitions. Returns (server, port)."""
    server = socket.create_server((ANY_ADDRESS, ANY_FREE_PORT),
                                  backlog=WAITING_CONNECTIONS)
    return server, server.getsockname()[1]


def broadcast_offers(tcp_port, depot_name, address, on_change):
    """Send an offer every second, forever.

    Calls on_change(error) when sending starts to fail, and on_change(None)
    when it works again, so that the log does not get a line every second.
    """
    offer = packets.pack_offer(tcp_port, depot_name)
    last_error = None
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        while True:
            try:
                sock.sendto(offer, (address, OFFER_PORT))
                error = None
            except OSError as problem:   # for example, the network is down
                error = str(problem)
            if error != last_error:
                on_change(error)
                last_error = error
            time.sleep(OFFER_INTERVAL)


def receive_petition(sock):
    """Returns (citizen_name, petition)."""
    name, text = packets.receive_petition(
        sock, time.monotonic() + PETITION_TIMEOUT)
    if not text.strip():
        raise ValueError("the petition is blank")
    return name, text


def is_connected(sock):
    """Check, without waiting, that the Terminal has not closed."""
    sock.setblocking(False)
    try:
        # MSG_PEEK looks at the data without removing it. b"" means closed.
        return sock.recv(1, socket.MSG_PEEK) != b""
    except BlockingIOError:   # nothing to read: connected and silent
        return True
    except OSError:           # the connection was reset
        return False


def send_verdict(sock, result, rival_name, rationale):
    sock.settimeout(SEND_TIMEOUT)
    sock.sendall(packets.pack_verdict(result, rival_name, rationale))


def say_goodbye(sock):
    """Let the Terminal close first, as in the assignment's example run.

    If we close while unread data is waiting (a Terminal that sent too much),
    TCP sends a reset, and the Terminal may lose the verdict.
    """
    deadline = time.monotonic() + GOODBYE_TIMEOUT
    try:
        sock.shutdown(socket.SHUT_WR)   # "we will not send anything more"
        while (remaining := deadline - time.monotonic()) > 0:
            sock.settimeout(remaining)
            if not sock.recv(DISCARD_SIZE):
                return
    except OSError:
        pass   # the Terminal is already gone, there is nothing left to do
