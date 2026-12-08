"""Inert publication-boundary candidate. No Git invocation, network or credentials.

Pure inputs must be supplied by the trusted controller, never candidate files.
A successful admission check is NOT publication permission or pack custody proof.
This bounded profile supports new own-work, linear SHA1 branch histories only.
No accepted-history exemption, human/platform exception, tags or custom packs.
Unsupported identities/routes STOP FOR REVIEW, they are not declared malicious.
"""

import hashlib
import re
from dataclasses import dataclass

# Accounts that may own the repositories. Keep equal to .github/credit-owner.json.
OWNERS = ("soliskit", "Soliskit-Studio")

IDENTITY = b"David Solis <doze.inept.0n@icloud.com>"
HEX = re.compile(r"[a-f0-9]{40}")
ORDINARY = frozenset({"why", "how", "tags"})


class StopForReview(ValueError):
    pass


def require(condition, reason):
    if not condition:
        raise StopForReview(reason)


@dataclass(frozen=True)
class Object:
    kind: str
    raw: bytes


def oid(obj):
    require(type(obj) is Object and type(obj.raw) is bytes, "raw object required")
    require(obj.kind in {"commit", "tree", "blob"}, "unsupported object kind")
    return hashlib.sha1(
        obj.kind.encode() + b" " + str(len(obj.raw)).encode() + b"\0" + obj.raw
    ).hexdigest()


def full_message(message):
    require(
        message.strip() and b"\0" not in message and b"\r" not in message,
        "empty or ambiguous message",
    )
    try:
        text = message.decode("utf-8", "strict")
    except UnicodeError as error:
        raise StopForReview("unqualified message encoding") from error
    marker = r"(?:co[ -]?author(?:ed)?[ -]?by|claude[ -]?session|reviewed[ -]by|signed[ -]off[ -]by|acked[ -]by|tested[ -]by|assisted[ -]by|generated[ -]by)"
    for original in text.splitlines():
        line = original.strip().casefold()
        for _ in range(20):
            match = re.match(r"([a-z][a-z0-9 _-]{0,80})\s*:\s*(.*)$", line)
            if not match or match[1].strip() not in ORDINARY:
                break
            line = match[2].strip()
        else:
            raise StopForReview("excessive nested fields")
        require(
            not re.search(r"(?:^|[\s;])" + marker + r"\b", line),
            "credit marker requires review",
        )
        match = re.match(r"([a-z][a-z0-9 _-]{0,80})\s*[:=]", line)
        require(not match, "unrecognized message field requires review")


def commit(key, obj, expected_message):
    require(
        HEX.fullmatch(key) and oid(obj) == key and obj.kind == "commit",
        "commit object identity",
    )
    require(
        len(obj.raw) <= 65536 and b"\0" not in obj.raw and b"\r" not in obj.raw,
        "commit size/encoding",
    )
    try:
        header, message = obj.raw.split(b"\n\n", 1)
        rows = header.split(b"\n")
        require(
            len(rows) in {3, 4} and rows[0].startswith(b"tree "),
            "unsupported headers/root or single parent required",
        )
        tree = rows[0][5:].decode("ascii")
        require(HEX.fullmatch(tree), "tree id")
        parent = None
        if len(rows) == 4:
            require(rows[1].startswith(b"parent "), "parent header")
            parent = rows.pop(1)[7:].decode("ascii")
            require(HEX.fullmatch(parent), "parent id")
        for prefix, row in zip((b"author ", b"committer "), rows[1:], strict=True):
            require(row.startswith(prefix), "independent identity header order")
            match = re.fullmatch(
                rb"(.+>) ([0-9]{1,12}) ([+-][0-9]{4})", row[len(prefix) :]
            )
            require(match is not None, "identity/timestamp encoding")
            require(match[1] == IDENTITY, "identity not qualified for own-work route")
            require(
                int(match[3][1:3]) <= 23 and int(match[3][3:]) <= 59, "timestamp zone"
            )
        full_message(message)
        require(
            type(expected_message) is bytes and message == expected_message,
            "complete message differs from controller expectation",
        )
        return tree, parent
    except (UnicodeError, ValueError) as error:
        if isinstance(error, StopForReview):
            raise
        raise StopForReview("malformed commit") from error
