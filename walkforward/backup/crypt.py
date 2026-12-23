"""The encrypted container of a backup: password -> key, and a stream cut into sealed chunks.

    header   magic, salt, nonce prefix, scrypt cost            (part of every chunk's seal)
    chunks   1 MiB of data each, AES-256-GCM, 16-byte seal; nonce = prefix, chunk number, "last chunk" flag

Every archive has its own random salt, so its own key. A changed, missing, moved or cut-off chunk breaks a
seal: nothing is handed on before its seal has been checked. The primitives come from `cryptography`
(OpenSSL); Python's standard library has no authenticated cipher.
"""

from __future__ import annotations

import hashlib
import io
import os
import re
import struct
import unicodedata
from types import TracebackType
from typing import TYPE_CHECKING, BinaryIO

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

if TYPE_CHECKING:
    from typing_extensions import Buffer

MAGIC = b"WFBACKUP1\n"
HEADER = struct.Struct(">10s16s7sBBB")
CHUNK_BYTES = 1024 * 1024
SEAL_BYTES = 16
SCRYPT = (17, 8, 1)  # log2(n), r, p: 128 MiB and a good part of a second for every guess
MAX_SCRYPT = (20, 16, 4)  # a tampered header must not ask for more

# Others mean something to Docker Compose or to .env files ($, #, quotes, spaces): the program would then get
# another password than the one the owner wrote down.
_PASSWORD = re.compile(r"[A-Za-z0-9_.,:+=@%!-]+")
_WEAK = ("password", "passwort", "walkforward", "backup", "qwerty", "123456", "abcdef", "letmein")
MIN_DISTINCT = 8


class BackupError(RuntimeError):
    """A backup, check or restore can't go on. The message never holds the password."""


def check_password(password: str, min_length: int) -> None:
    """Refuse a password that is empty, weak, or read differently by Docker than it was written."""
    if not password.strip():
        raise BackupError("BACKUP_PASSWORD is empty")
    if not _PASSWORD.fullmatch(password):
        raise BackupError(
            "BACKUP_PASSWORD may only hold the letters a-z and A-Z, digits and - _ . , : + = @ % ! "
            "(no spaces, quotes, # or $: Docker would change them)"
        )
    if len(password) < min_length or len(set(password)) < MIN_DISTINCT:
        raise BackupError(
            f"BACKUP_PASSWORD is too weak: at least {min_length} characters, {MIN_DISTINCT} of them "
            "different. Four or five random words joined by dashes are good"
        )
    if any(word in password.lower() for word in _WEAK):
        raise BackupError("BACKUP_PASSWORD holds one of the first words anybody would guess; choose others")


def _key(password: str, salt: bytes, cost: tuple[int, int, int]) -> bytes:
    log_n, r, p = cost
    if not all(1 <= have <= most for have, most in zip(cost, MAX_SCRYPT, strict=True)):
        raise BackupError("the archive is damaged: its header asks for an impossible key")
    n = 2**log_n
    secret = unicodedata.normalize("NFC", password).encode()
    try:
        return hashlib.scrypt(secret, salt=salt, n=n, r=r, p=p, maxmem=256 * n * r + 2**20, dklen=32)
    except ValueError as exc:
        raise BackupError("the archive is damaged: its header asks for an impossible key") from exc


def _nonce(prefix: bytes, number: int, last: bool) -> bytes:
    return prefix + struct.pack(">IB", number, last)


class EncryptingWriter:
    """What is written to it lands sealed in `out`. Use it as a context manager: leaving it normally writes
    the last chunk; after an exception that chunk is missing, so the file can never pass for complete."""

    def __init__(self, out: BinaryIO, password: str) -> None:
        salt, self._prefix = os.urandom(16), os.urandom(7)
        self._header = HEADER.pack(MAGIC, salt, self._prefix, *SCRYPT)
        self._cipher = AESGCM(_key(password, salt, SCRYPT))
        self._out = out
        self._buffer = bytearray()
        self._number = 0
        out.write(self._header)

    def write(self, data: Buffer) -> int:
        view = memoryview(data).cast("B")
        self._buffer += view
        while len(self._buffer) > CHUNK_BYTES:  # never seal a full buffer early: it may be the last
            self._seal(last=False)
        return len(view)

    def flush(self) -> None:
        """Nothing to do: a chunk is written when it is full."""

    def _seal(self, *, last: bool) -> None:
        nonce = _nonce(self._prefix, self._number, last)
        data = bytes(self._buffer[:CHUNK_BYTES])
        del self._buffer[:CHUNK_BYTES]
        self._out.write(self._cipher.encrypt(nonce, data, self._header))
        self._number += 1

    def __enter__(self) -> EncryptingWriter:
        return self

    def __exit__(
        self, kind: type[BaseException] | None, exc: BaseException | None, trace: TracebackType | None
    ) -> None:
        if kind is None:
            self._seal(last=True)


class DecryptingReader(io.RawIOBase):
    """The data of an `EncryptingWriter`'s file, each chunk only after its seal was checked."""

    def __init__(self, source: BinaryIO, password: str) -> None:
        super().__init__()
        self._source = source
        self._header = source.read(HEADER.size)
        if len(self._header) != HEADER.size or not self._header.startswith(MAGIC):
            raise BackupError("this is not a WalkForward backup, or its start is damaged")
        _, salt, self._prefix, *cost = HEADER.unpack(self._header)
        self._cipher = AESGCM(_key(password, salt, (cost[0], cost[1], cost[2])))
        self._ahead = source.read(CHUNK_BYTES + SEAL_BYTES)
        self._data = memoryview(b"")
        self._number = 0
        self._done = False

    def readable(self) -> bool:
        return True

    def _open_next(self) -> None:
        sealed, self._ahead = self._ahead, self._source.read(CHUNK_BYTES + SEAL_BYTES)
        last = not self._ahead
        try:
            data = self._cipher.decrypt(_nonce(self._prefix, self._number, last), sealed, self._header)
        except (InvalidTag, ValueError) as exc:
            if self._number == 0:
                raise BackupError("wrong password, or the archive is damaged near its start") from exc
            raise BackupError(
                f"the archive is damaged or cut off (after {self._number * CHUNK_BYTES:,} good bytes)"
            ) from exc
        self._data = memoryview(data)
        self._number += 1
        self._done = last

    def readinto(self, buffer: Buffer) -> int:
        while not self._data and not self._done:
            self._open_next()
        view = memoryview(buffer).cast("B")
        n = min(len(view), len(self._data))
        view[:n] = self._data[:n]
        self._data = self._data[n:]
        return n
