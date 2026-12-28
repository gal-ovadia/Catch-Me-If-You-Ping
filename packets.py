"""Packet formats shared by the Terminal and the Depot.

Every packet starts with a magic cookie and a message type.
In the struct formats: "!" = network byte order (big-endian), I = 4 bytes,
B = 1 byte, H = 2 bytes, 32s = exactly 32 bytes (padded with 0x00).
"""
import struct
import time

# ---------- struct format letters ----------
# The assignment sets the field sizes. We chose the letter for each size.
#
# !    Network byte order (big-endian): the most significant byte goes first.
#      Why: the assignment requires it, so every computer reads the same number.
#
# I    Unsigned integer, 4 bytes.
#      Why: the cookie 0xabcddcba has 8 hex digits, which is 4 bytes.
#
# B    Unsigned integer, 1 byte (0 to 255).
#      Why: the message type and the result are small numbers.
#
# H    Unsigned integer, 2 bytes (0 to 65535).
#      Why: a port can be up to 65535, and a petition length (up to 1024)
#      does not fit in 1 byte.
#
# 32s  Exactly 32 bytes of text. A short name is padded with 0x00.
#      Why: with a fixed size, the other side knows where the name ends.
#
# Example: "!IBH32s" = 4 + 1 + 2 + 32 = 39 bytes, the whole offer.
# -------------------------------------------

MAGIC_COOKIE = 0xabcddcba
TYPE_OFFER = 0x2
TYPE_PETITION = 0x3
TYPE_VERDICT = 0x4

RESULT_DENIED = 0x0
RESULT_GRANTED = 0x1
RESULT_UNAVAILABLE = 0xF

NAME_SIZE = 32
MAX_PETITION_BYTES = 1024
MAX_RATIONALE_BYTES = 65535     # the largest number that fits in 2 bytes

HEADER = struct.Struct("!IB")            # cookie, type (starts every packet)
OFFER = struct.Struct("!IBH32s")         # cookie, type, TCP port, Depot name
PETITION_BODY = struct.Struct("!32sH")   # citizen name, petition length
VERDICT_BODY = struct.Struct("!B32sH")   # result, rival name, rationale length


# ---------- Text helpers ----------

def encode_name(name):
    """Encode a name as at most 32 bytes, without cutting a letter in half."""
    cut = name.encode("utf-8", "replace")[:NAME_SIZE]
    # A Hebrew letter takes 2 bytes; "ignore" drops a half letter at the end.
    return cut.decode("utf-8", "ignore").encode("utf-8")


def decode_text(data):
    """Decode text from the network and remove control characters.

    Without this, another team could send color or clear-screen codes
    that would mess up our screen.
    """
    text = data.decode("utf-8", "replace")
    return "".join(char for char in text if char.isprintable() or char == "\n")


def decode_name(data):
    """Decode a 32-byte name field: the text ends at the first 0x00."""
    return decode_text(data.split(b"\x00")[0]).replace("\n", " ")


# ---------- Reading from TCP ----------

def receive_exactly(sock, size, deadline):
    """Read exactly `size` bytes, because one recv() may return only a part.

    `deadline` is a time.monotonic() value. Raises TimeoutError when it passes
    and ConnectionError if the other side closes the connection too early.
    """
    data = b""
    while len(data) < size:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError("timed out")
        sock.settimeout(remaining)
        chunk = sock.recv(size - len(data))
        if not chunk:  # recv() returns b"" when the other side has closed
            raise ConnectionError("the other side closed the connection")
        data += chunk
    return data


def receive_header(sock, expected_type, deadline):
    """Read the cookie and the type; raise ValueError if either is wrong."""
    cookie, message_type = HEADER.unpack(
        receive_exactly(sock, HEADER.size, deadline))
    if cookie != MAGIC_COOKIE:
        raise ValueError("wrong magic cookie")
    if message_type != expected_type:
        raise ValueError(f"unexpected message type {message_type:#x}")


# ---------- Offer (UDP, Depot to Terminal) ----------

def pack_offer(tcp_port, depot_name):
    return OFFER.pack(MAGIC_COOKIE, TYPE_OFFER, tcp_port,
                      encode_name(depot_name))


def unpack_offer(data):
    """Return (tcp_port, depot_name), or raise ValueError for a bad offer."""
    if len(data) != OFFER.size:
        raise ValueError("wrong offer size")
    cookie, message_type, tcp_port, name = OFFER.unpack(data)
    if cookie != MAGIC_COOKIE or message_type != TYPE_OFFER or tcp_port == 0:
        raise ValueError("not a valid offer")
    return tcp_port, decode_name(name)


# ---------- Petition (TCP, Terminal to Depot) ----------

def pack_petition(citizen_name, petition):
    text = petition.encode("utf-8", "replace")
    if not 1 <= len(text) <= MAX_PETITION_BYTES:
        raise ValueError(f"a petition must be 1 to {MAX_PETITION_BYTES} bytes")
    return (HEADER.pack(MAGIC_COOKIE, TYPE_PETITION)
            + PETITION_BODY.pack(encode_name(citizen_name), len(text))
            + text)


def receive_petition(sock, deadline):
    """Read a petition packet. Returns (citizen_name, petition)."""
    receive_header(sock, TYPE_PETITION, deadline)
    name, length = PETITION_BODY.unpack(
        receive_exactly(sock, PETITION_BODY.size, deadline))
    if not 1 <= length <= MAX_PETITION_BYTES:
        raise ValueError(f"bad petition length {length}")
    text = receive_exactly(sock, length, deadline)
    return decode_name(name), decode_text(text)


# ---------- Verdict (TCP, Depot to Terminal) ----------

def pack_verdict(result, rival_name, rationale):
    text = rationale.encode("utf-8", "replace")[:MAX_RATIONALE_BYTES]
    return (HEADER.pack(MAGIC_COOKIE, TYPE_VERDICT)
            + VERDICT_BODY.pack(result, encode_name(rival_name), len(text))
            + text)


def receive_verdict(sock, deadline):
    """Read a verdict packet. Returns (result, rival_name, rationale)."""
    receive_header(sock, TYPE_VERDICT, deadline)
    result, rival, length = VERDICT_BODY.unpack(
        receive_exactly(sock, VERDICT_BODY.size, deadline))
    if result not in (RESULT_GRANTED, RESULT_DENIED, RESULT_UNAVAILABLE):
        raise ValueError(f"unknown result {result:#x}")
    rationale = receive_exactly(sock, length, deadline)
    return result, decode_name(rival), decode_text(rationale)
