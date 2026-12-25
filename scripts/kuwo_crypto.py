#!/usr/bin/env python3
"""Token encoder compatible with the public music-link parser page.

The encoder is a small DES-like block transform used by the public web tool to
build its query token. It contains no secrets or account credentials.
"""

from __future__ import annotations

import base64

_SECRET_KEY = b"ylzsxkwm"
_U64 = (1 << 64) - 1
_ARRAY_E = [
    31, 0, 1, 2, 3, 4, -1, -1, 3, 4, 5, 6, 7, 8, -1, -1,
    7, 8, 9, 10, 11, 12, -1, -1, 11, 12, 13, 14, 15, 16, -1, -1,
    15, 16, 17, 18, 19, 20, -1, -1, 19, 20, 21, 22, 23, 24, -1, -1,
    23, 24, 25, 26, 27, 28, -1, -1, 27, 28, 29, 30, 31, 30, -1, -1,
]
_ARRAY_IP = [
    57, 49, 41, 33, 25, 17, 9, 1, 59, 51, 43, 35, 27, 19, 11, 3,
    61, 53, 45, 37, 29, 21, 13, 5, 63, 55, 47, 39, 31, 23, 15, 7,
    56, 48, 40, 32, 24, 16, 8, 0, 58, 50, 42, 34, 26, 18, 10, 2,
    60, 52, 44, 36, 28, 20, 12, 4, 62, 54, 46, 38, 30, 22, 14, 6,
]
_ARRAY_IP_1 = [
    39, 7, 47, 15, 55, 23, 63, 31, 38, 6, 46, 14, 54, 22, 62, 30,
    37, 5, 45, 13, 53, 21, 61, 29, 36, 4, 44, 12, 52, 20, 60, 28,
    35, 3, 43, 11, 51, 19, 59, 27, 34, 2, 42, 10, 50, 18, 58, 26,
    33, 1, 41, 9, 49, 17, 57, 25, 32, 0, 40, 8, 48, 16, 56, 24,
]
_ARRAY_LS = [1, 1, 2, 2, 2, 2, 2, 2, 1, 2, 2, 2, 2, 2, 2, 1]
_ARRAY_LS_MASK = [0, 1048577, 3145731]
_ARRAY_P = [
    15, 6, 19, 20, 28, 11, 27, 16, 0, 14, 22, 25, 4, 17, 30, 9,
    1, 7, 23, 13, 31, 26, 2, 8, 18, 12, 29, 5, 21, 10, 3, 24,
]
_ARRAY_PC_1 = [
    56, 48, 40, 32, 24, 16, 8, 0, 57, 49, 41, 33, 25, 17, 9, 1,
    58, 50, 42, 34, 26, 18, 10, 2, 59, 51, 43, 35, 62, 54, 46, 38,
    30, 22, 14, 6, 61, 53, 45, 37, 29, 21, 13, 5, 60, 52, 44, 36,
    28, 20, 12, 4, 27, 19, 11, 3,
]
_ARRAY_PC_2 = [
    13, 16, 10, 23, 0, 4, -1, -1, 2, 27, 14, 5, 20, 9, -1, -1,
    22, 18, 11, 3, 25, 7, -1, -1, 15, 6, 26, 19, 12, 1, -1, -1,
    40, 51, 30, 36, 46, 54, -1, -1, 29, 39, 50, 44, 32, 47, -1, -1,
    43, 48, 38, 55, 33, 52, -1, -1, 45, 41, 49, 35, 28, 31, -1, -1,
]
_MATRIX_NS_BOX = [
    [14, 4, 3, 15, 2, 13, 5, 3, 13, 14, 6, 9, 11, 2, 0, 5, 4, 1, 10, 12, 15, 6, 9, 10, 1, 8, 12, 7, 8, 11, 7, 0, 0, 15, 10, 5, 14, 4, 9, 10, 7, 8, 12, 3, 13, 1, 3, 6, 15, 12, 6, 11, 2, 9, 5, 0, 4, 2, 11, 14, 1, 7, 8, 13],
    [15, 0, 9, 5, 6, 10, 12, 9, 8, 7, 2, 12, 3, 13, 5, 2, 1, 14, 7, 8, 11, 4, 0, 3, 14, 11, 13, 6, 4, 1, 10, 15, 3, 13, 12, 11, 15, 3, 6, 0, 4, 10, 1, 7, 8, 4, 11, 14, 13, 8, 0, 6, 2, 15, 9, 5, 7, 1, 10, 12, 14, 2, 5, 9],
    [10, 13, 1, 11, 6, 8, 11, 5, 9, 4, 12, 2, 15, 3, 2, 14, 0, 6, 13, 1, 3, 15, 4, 10, 14, 9, 7, 12, 5, 0, 8, 7, 13, 1, 2, 4, 3, 6, 12, 11, 0, 13, 5, 14, 6, 8, 15, 2, 7, 10, 8, 15, 4, 9, 11, 5, 9, 0, 14, 3, 10, 7, 1, 12],
    [7, 10, 1, 15, 0, 12, 11, 5, 14, 9, 8, 3, 9, 7, 4, 8, 13, 6, 2, 1, 6, 11, 12, 2, 3, 0, 5, 14, 10, 13, 15, 4, 13, 3, 4, 9, 6, 10, 1, 12, 11, 0, 2, 5, 0, 13, 14, 2, 8, 15, 7, 4, 15, 1, 10, 7, 5, 6, 12, 11, 3, 8, 9, 14],
    [2, 4, 8, 15, 7, 10, 13, 6, 4, 1, 3, 12, 11, 7, 14, 0, 12, 2, 5, 9, 10, 13, 0, 3, 1, 11, 15, 5, 6, 8, 9, 14, 14, 11, 5, 6, 4, 1, 3, 10, 2, 12, 15, 0, 13, 2, 8, 5, 11, 8, 0, 15, 7, 14, 9, 4, 12, 7, 10, 9, 1, 13, 6, 3],
    [12, 9, 0, 7, 9, 2, 14, 1, 10, 15, 3, 4, 6, 12, 5, 11, 1, 14, 13, 0, 2, 8, 7, 13, 15, 5, 4, 10, 8, 3, 11, 6, 10, 4, 6, 11, 7, 9, 0, 6, 4, 2, 13, 1, 9, 15, 3, 8, 15, 3, 1, 14, 12, 5, 11, 0, 2, 12, 14, 7, 5, 10, 8, 13],
    [4, 1, 3, 10, 15, 12, 5, 0, 2, 11, 9, 6, 8, 7, 6, 9, 11, 4, 12, 15, 0, 3, 10, 5, 14, 13, 7, 8, 13, 14, 1, 2, 13, 6, 14, 9, 4, 1, 2, 14, 11, 13, 5, 0, 1, 10, 8, 3, 0, 11, 3, 5, 9, 4, 15, 2, 7, 8, 12, 15, 10, 7, 6, 12],
    [13, 7, 10, 0, 6, 9, 5, 15, 8, 4, 3, 10, 11, 14, 12, 5, 2, 11, 9, 6, 15, 12, 0, 3, 4, 1, 14, 13, 1, 2, 7, 8, 1, 2, 12, 15, 10, 4, 0, 3, 13, 14, 6, 9, 7, 8, 9, 6, 15, 1, 5, 12, 3, 10, 14, 5, 8, 7, 11, 0, 4, 13, 2, 11],
]


def _bit_transform(positions: list[int], count: int, value: int) -> int:
    result = 0
    for index in range(count):
        source = positions[index]
        if source >= 0 and (value >> source) & 1:
            result |= 1 << index
    return result


def _des64(subkeys: list[int], block: int) -> int:
    e = [0] * 8
    n = [0, 0]
    f = _bit_transform(_ARRAY_IP, 64, block)
    n[0] = f & 0xFFFFFFFF
    n[1] = (f >> 32) & 0xFFFFFFFF
    for round_index in range(16):
        value = n[1]
        value = _bit_transform(_ARRAY_E, 64, value) ^ subkeys[round_index]
        for index in range(8):
            e[index] = (value >> (8 * index)) & 0xFF
        f = 0
        for index in range(7, -1, -1):
            f = (f << 4) | _MATRIX_NS_BOX[index][e[index]]
        value = _bit_transform(_ARRAY_P, 32, f)
        old_left = n[0]
        n = [n[1], old_left ^ value]
    n.reverse()
    f = ((n[1] << 32) & 0xFFFFFFFF00000000) | (n[0] & 0xFFFFFFFF)
    return _bit_transform(_ARRAY_IP_1, 64, f)


def _sub_keys(key: int, subkeys: list[int]) -> None:
    n = _bit_transform(_ARRAY_PC_1, 56, key)
    for index in range(16):
        shift = _ARRAY_LS[index]
        mask = _ARRAY_LS_MASK[shift]
        n = ((n & mask) << (28 - shift) | ((n & (~mask & _U64)) >> shift)) & ((1 << 56) - 1)
        subkeys[index] = _bit_transform(_ARRAY_PC_2, 64, n)


def _crypt(data: bytes, key: bytes, decrypt: int = 0) -> bytes:
    key_value = 0
    for index in range(8):
        key_value |= key[index] << (8 * index)
    block_count = len(data) // 8
    subkeys = [0] * 16
    _sub_keys(key_value, subkeys)
    if decrypt == 1:
        for index in range(8):
            subkeys[index], subkeys[15 - index] = subkeys[15 - index], subkeys[index]
    blocks: list[int] = []
    for block_index in range(block_count):
        value = 0
        for byte_index in range(8):
            value |= data[byte_index + 8 * block_index] << (8 * byte_index)
        blocks.append(value)
    output_blocks = [0] * ((1 + 8 * (block_count + 1)) // 8)
    for block_index in range(block_count):
        output_blocks[block_index] = _des64(subkeys, blocks[block_index])
    tail = data[8 * block_count:]
    tail_value = 0
    for index in range(len(data) % 8):
        tail_value |= tail[index] << (8 * index)
    if tail or decrypt == 0:
        output_blocks[block_count] = _des64(subkeys, tail_value)
    output = bytearray()
    for value in output_blocks:
        for byte_index in range(8):
            output.append((value >> (8 * byte_index)) & 0xFF)
    return bytes(output)


def encrypt_query(value: str) -> str:
    """Return the base64 query token expected by the public parser endpoint."""
    return base64.b64encode(_crypt(value.encode("utf-8"), _SECRET_KEY, 0)).decode("ascii")


def decrypt_query(value: str) -> str:
    """Inverse helper kept for symmetric verification."""
    raw = base64.b64decode(value)
    return _crypt(raw, _SECRET_KEY, 1).rstrip(b"\x00").decode("utf-8", errors="replace")