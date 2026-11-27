from __future__ import annotations

import struct

from Crypto.Cipher import AES

from ap_modding.mmap_container import (
    AES_IV,
    AES_KEY,
    decode_mmap_bytes,
    xor_mmap_in_place,
)


def make_container(content: bytes) -> bytes:
    key = bytes(range(256)) * 16
    padding = 16 - len(key) % 16
    padded = key + bytes([padding]) * padding
    wrapped = AES.new(AES_KEY, AES.MODE_CBC, AES_IV).encrypt(padded)
    header = struct.pack("<II", 1, len(wrapped)) + wrapped
    encoded = bytearray(header + content)
    xor_mmap_in_place(encoded, len(header), key)
    return bytes(encoded)


def test_decodes_container_without_changing_source() -> None:
    content = bytes(range(251)) * 40
    encoded = make_container(content)
    result = decode_mmap_bytes(encoded)
    assert bytes(result.content) == content
    assert encoded != result.data


def test_mmap_operation_is_symmetric() -> None:
    key = bytes(range(256)) * 16
    data = bytearray(b"header" + bytes(range(251)) * 50)
    original = bytes(data)
    xor_mmap_in_place(data, 6, key)
    xor_mmap_in_place(data, 6, key)
    assert bytes(data) == original

