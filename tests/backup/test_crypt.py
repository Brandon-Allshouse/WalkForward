"""The encrypted stream: what goes in comes out, and nothing altered ever does."""

from __future__ import annotations

import io

import pytest

from tests.backup.conftest import PASSWORD
from walkforward.backup import crypt
from walkforward.backup.crypt import (
    CHUNK_BYTES,
    HEADER,
    SEAL_BYTES,
    BackupError,
    DecryptingReader,
    EncryptingWriter,
    check_password,
)


def sealed(data: bytes, password: str = PASSWORD) -> bytes:
    out = io.BytesIO()
    with EncryptingWriter(out, password) as w:
        for i in range(0, len(data), 700_000):
            w.write(data[i : i + 700_000])
        w.flush()
    return out.getvalue()


def opened(blob: bytes, password: str = PASSWORD) -> bytes:
    return io.BufferedReader(DecryptingReader(io.BytesIO(blob), password)).read()


@pytest.mark.parametrize("size", [0, 1, CHUNK_BYTES, CHUNK_BYTES + 1, 2 * CHUNK_BYTES, 2_500_000])
def test_round_trip(size: int) -> None:
    data = (bytes(range(251)) * (size // 251 + 1))[:size]
    blob = sealed(data)
    chunks = max(1, -(-size // CHUNK_BYTES))
    assert len(blob) == HEADER.size + size + chunks * SEAL_BYTES
    assert opened(blob) == data
    if size > 100:
        assert data[:100] not in blob
        assert sealed(data) != blob  # its own salt and key each time


def test_every_kind_of_damage_is_found() -> None:
    blob = sealed(bytes(2 * CHUNK_BYTES + 10))
    step, start = CHUNK_BYTES + SEAL_BYTES, HEADER.size
    first, second, rest = blob[start : start + step], blob[start + step : start + 2 * step], blob[-26:]
    with pytest.raises(BackupError, match="wrong password, or"):
        opened(blob, PASSWORD + "x")
    flipped = bytearray(blob)
    flipped[start + step + 5] ^= 1
    head = blob[:start]
    for bad in (bytes(flipped), blob[:-1], blob[: start + 2 * step], blob + b"x", head + first + rest):
        with pytest.raises(BackupError, match=r"damaged or cut off \(after"):
            opened(bad)
    for bad in (head + second + first + rest, head, head[:20] + b"\x00" + head[21:] + first):
        with pytest.raises(BackupError, match="wrong password, or"):
            opened(bad)
    for bad in (b"", b"PK\x03\x04" + bytes(100), blob[:20]):
        with pytest.raises(BackupError, match="not a WalkForward backup"):
            opened(bad)


@pytest.mark.parametrize("cost", [(40, 8, 1), (0, 8, 1), (4, 8, 200)])
def test_a_tampered_header_cannot_ask_for_endless_work(cost: tuple[int, int, int]) -> None:
    header = HEADER.pack(crypt.MAGIC, bytes(16), bytes(7), *cost)
    with pytest.raises(BackupError, match="impossible key"):
        opened(header + bytes(100))


def test_a_cost_that_scrypt_refuses() -> None:
    header = HEADER.pack(crypt.MAGIC, bytes(16), bytes(7), 17, 1, 1)  # n must stay below 2^(16 r)
    with pytest.raises(BackupError, match="impossible key"):
        opened(header + bytes(100))


def test_an_interrupted_writer_leaves_no_valid_end() -> None:
    out = io.BytesIO()

    def breaks_off() -> None:
        with EncryptingWriter(out, PASSWORD) as w:
            w.write(bytes(CHUNK_BYTES + 5))
            raise OSError("boom")

    with pytest.raises(OSError, match="boom"):
        breaks_off()
    with pytest.raises(BackupError):
        opened(out.getvalue())


@pytest.mark.parametrize(
    ("password", "why"),
    [
        ("", "empty"),
        ("   ", "empty"),
        ("short-1A", "too weak"),
        ("abababababababababab", "too weak"),
        ("my-Password-is-very-long-7", "first words"),
        ("maple tiger canoe lantern", "may only hold"),
        ("maple$tiger#canoe'lantern", "may only hold"),
        ("m\u00e4ple-tiger-canoe-lantern", "may only hold"),
    ],
)
def test_bad_passwords_are_refused_without_showing_them(password: str, why: str) -> None:
    with pytest.raises(BackupError, match=why) as err:
        check_password(password, 16)
    if password.strip():
        assert password not in str(err.value)


def test_a_good_password_passes() -> None:
    check_password(PASSWORD, 16)
