"""Pure-Python ISO/IEC 18004 QR Code encoder rendering directly to crisp SVG markup.

Supports Byte mode (UTF-8), Versions 1-16, Error Correction Levels L and M,
with zero third-party dependencies so SmartLinux can render scannable QR codes
directly into GTK4 via Gdk.Texture.
"""

from __future__ import annotations

from typing import Dict, List, Tuple

# Alignment pattern center coordinates (ISO/IEC 18004 Annex E) for Versions 1..16
_ALIGNMENT_CENTERS: Dict[int, List[int]] = {
    1: [],
    2: [6, 18],
    3: [6, 22],
    4: [6, 26],
    5: [6, 30],
    6: [6, 34],
    7: [6, 22, 38],
    8: [6, 24, 42],
    9: [6, 26, 46],
    10: [6, 28, 50],
    11: [6, 30, 54],
    12: [6, 32, 58],
    13: [6, 34, 62],
    14: [6, 26, 46, 66],
    15: [6, 26, 48, 70],
    16: [6, 26, 50, 74],
}

# (ec_cw_per_block, g1_blocks, g1_data_cw, g2_blocks, g2_data_cw)
_EC_TABLE: Dict[str, Dict[int, Tuple[int, int, int, int, int]]] = {
    "L": {
        1: (7, 1, 19, 0, 0),
        2: (10, 1, 34, 0, 0),
        3: (15, 1, 55, 0, 0),
        4: (20, 1, 80, 0, 0),
        5: (26, 1, 108, 0, 0),
        6: (18, 2, 68, 0, 0),
        7: (20, 2, 78, 0, 0),
        8: (24, 2, 97, 0, 0),
        9: (30, 2, 116, 0, 0),
        10: (18, 2, 68, 2, 69),
        11: (20, 4, 81, 0, 0),
        12: (24, 2, 92, 2, 93),
        13: (26, 4, 107, 0, 0),
        14: (30, 3, 115, 1, 116),
        15: (22, 5, 87, 1, 88),
        16: (24, 5, 98, 1, 99),
    },
    "M": {
        1: (10, 1, 16, 0, 0),
        2: (16, 1, 28, 0, 0),
        3: (26, 1, 44, 0, 0),
        4: (18, 2, 32, 0, 0),
        5: (24, 2, 43, 0, 0),
        6: (16, 4, 27, 0, 0),
        7: (18, 4, 31, 0, 0),
        8: (22, 2, 38, 2, 39),
        9: (22, 3, 36, 2, 37),
        10: (26, 4, 43, 1, 44),
        11: (30, 1, 50, 4, 51),
        12: (22, 6, 36, 2, 37),
        13: (22, 8, 37, 1, 38),
        14: (24, 4, 40, 5, 41),
        15: (24, 5, 41, 5, 42),
        16: (28, 7, 45, 3, 46),
    },
}

_ECC_FORMAT_BITS = {"L": 0b01, "M": 0b00}

# GF(256) exp/log tables with primitive polynomial 0x11D
_GF_EXP = [0] * 512
_GF_LOG = [0] * 256
_val = 1
for _i in range(255):
    _GF_EXP[_i] = _val
    _GF_LOG[_val] = _i
    _val <<= 1
    if _val & 0x100:
        _val ^= 0x11D
for _i in range(255, 512):
    _GF_EXP[_i] = _GF_EXP[_i - 255]


def _gf_mul(a: int, b: int) -> int:
    if a == 0 or b == 0:
        return 0
    return _GF_EXP[_GF_LOG[a] + _GF_LOG[b]]


def _rs_generator_poly(degree: int) -> List[int]:
    poly = [1]
    for i in range(degree):
        next_poly = [0] * (len(poly) + 1)
        factor = _GF_EXP[i]
        for j, coeff in enumerate(poly):
            next_poly[j] ^= coeff
            next_poly[j + 1] ^= _gf_mul(coeff, factor)
        poly = next_poly
    return poly


def _rs_remainder(data: List[int], ec_len: int) -> List[int]:
    gen = _rs_generator_poly(ec_len)
    rem = [0] * ec_len
    for byte in data:
        factor = byte ^ rem[0]
        rem = rem[1:] + [0]
        if factor != 0:
            for i in range(ec_len):
                rem[i] ^= _gf_mul(gen[i + 1], factor)
    return rem


def _select_version(payload_len: int, ecc: str) -> int:
    table = _EC_TABLE[ecc]
    for ver in range(1, 17):
        _, g1_b, g1_d, g2_b, g2_d = table[ver]
        total_data_cw = g1_b * g1_d + g2_b * g2_d
        count_bits = 8 if ver <= 9 else 16
        required_bits = 4 + count_bits + payload_len * 8
        if required_bits <= total_data_cw * 8:
            return ver
    raise ValueError(f"QR payload too large ({payload_len} bytes) for versions 1-16 at ECC {ecc}.")


def _encode_data_codewords(payload: bytes, ver: int, ecc: str) -> List[int]:
    _, g1_b, g1_d, g2_b, g2_d = _EC_TABLE[ecc][ver]
    total_data_cw = g1_b * g1_d + g2_b * g2_d
    total_bits = total_data_cw * 8

    bits: List[int] = []

    def append_bits(value: int, length: int) -> None:
        for shift in range(length - 1, -1, -1):
            bits.append((value >> shift) & 1)

    # Mode indicator: Byte mode (0100)
    append_bits(0b0100, 4)
    # Character count indicator
    count_bits = 8 if ver <= 9 else 16
    append_bits(len(payload), count_bits)
    # Data bytes
    for b in payload:
        append_bits(b, 8)
    # Terminator (up to 4 zero bits)
    term_len = min(4, total_bits - len(bits))
    append_bits(0, term_len)
    # Pad to byte boundary
    while len(bits) % 8 != 0:
        bits.append(0)

    codewords = [0] * (len(bits) // 8)
    for i in range(len(codewords)):
        byte = 0
        for j in range(8):
            byte = (byte << 1) | bits[i * 8 + j]
        codewords[i] = byte

    # Pad alternating 0xEC, 0x11
    pad_bytes = (0xEC, 0x11)
    pad_idx = 0
    while len(codewords) < total_data_cw:
        codewords.append(pad_bytes[pad_idx])
        pad_idx ^= 1

    return codewords


def _interleave_blocks(data_cw: List[int], ver: int, ecc: str) -> List[int]:
    ec_len, g1_b, g1_d, g2_b, g2_d = _EC_TABLE[ecc][ver]
    data_blocks: List[List[int]] = []
    ec_blocks: List[List[int]] = []

    offset = 0
    for _ in range(g1_b):
        blk = data_cw[offset : offset + g1_d]
        offset += g1_d
        data_blocks.append(blk)
        ec_blocks.append(_rs_remainder(blk, ec_len))
    for _ in range(g2_b):
        blk = data_cw[offset : offset + g2_d]
        offset += g2_d
        data_blocks.append(blk)
        ec_blocks.append(_rs_remainder(blk, ec_len))

    result: List[int] = []
    max_data_len = max(len(b) for b in data_blocks)
    for i in range(max_data_len):
        for blk in data_blocks:
            if i < len(blk):
                result.append(blk[i])
    for i in range(ec_len):
        for blk in ec_blocks:
            result.append(blk[i])
    return result


def _format_bits(ecc: str, mask: int) -> int:
    data = (_ECC_FORMAT_BITS[ecc] << 3) | mask
    rem = data << 10
    for shift in range(14, 9, -1):
        if (rem >> shift) & 1:
            rem ^= 0x537 << (shift - 10)
    return ((data << 10) | rem) ^ 0x5412


def _version_bits(ver: int) -> int:
    rem = ver << 12
    for shift in range(17, 11, -1):
        if (rem >> shift) & 1:
            rem ^= 0x1F25 << (shift - 12)
    return (ver << 12) | rem


def _build_function_matrix(ver: int) -> Tuple[List[List[int]], List[List[bool]]]:
    size = 17 + 4 * ver
    grid = [[0] * size for _ in range(size)]
    is_func = [[False] * size for _ in range(size)]

    def set_func(r: int, c: int, val: int) -> None:
        if 0 <= r < size and 0 <= c < size:
            grid[r][c] = val
            is_func[r][c] = True

    def draw_finder(top: int, left: int) -> None:
        for dr in range(-1, 8):
            for dc in range(-1, 8):
                r, c = top + dr, left + dc
                if 0 <= r < size and 0 <= c < size:
                    in_outer = 0 <= dr <= 6 and 0 <= dc <= 6
                    on_border = dr in (0, 6) or dc in (0, 6)
                    in_center = 2 <= dr <= 4 and 2 <= dc <= 4
                    set_func(r, c, 1 if (in_outer and (on_border or in_center)) else 0)

    draw_finder(0, 0)
    draw_finder(0, size - 7)
    draw_finder(size - 7, 0)

    # Timing patterns
    for i in range(8, size - 8):
        bit = 1 if i % 2 == 0 else 0
        set_func(6, i, bit)
        set_func(i, 6, bit)

    # Alignment patterns
    centers = _ALIGNMENT_CENTERS[ver]
    for r_c in centers:
        for c_c in centers:
            if (r_c == 6 and c_c == 6) or (r_c == 6 and c_c == size - 7) or (r_c == size - 7 and c_c == 6):
                continue
            for dr in range(-2, 3):
                for dc in range(-2, 3):
                    val = 1 if (max(abs(dr), abs(dc)) in (0, 2)) else 0
                    set_func(r_c + dr, c_c + dc, val)

    # Reserve format info strips + dark module
    for i in range(9):
        if i != 6:
            set_func(8, i, 0)
            set_func(i, 8, 0)
    for i in range(size - 8, size):
        set_func(8, i, 0)
    for i in range(size - 7, size):
        set_func(i, 8, 0)
    set_func(size - 8, 8, 1)  # Always dark module

    # Version info blocks for V >= 7
    if ver >= 7:
        vbits = _version_bits(ver)
        for i in range(18):
            bit = (vbits >> i) & 1
            r = i // 3
            c = size - 11 + (i % 3)
            set_func(r, c, bit)
            set_func(c, r, bit)

    return grid, is_func


def _place_codewords(grid: List[List[int]], is_func: List[List[bool]], codewords: List[int]) -> None:
    size = len(grid)
    bit_idx = 0
    total_bits = len(codewords) * 8

    col = size - 1
    upward = True
    while col > 0:
        if col == 6:
            col -= 1
        rows = range(size - 1, -1, -1) if upward else range(size)
        for row in rows:
            for dc in (0, -1):
                c = col + dc
                if not is_func[row][c]:
                    if bit_idx < total_bits:
                        byte = codewords[bit_idx >> 3]
                        bit = (byte >> (7 - (bit_idx & 7))) & 1
                    else:
                        bit = 0
                    grid[row][c] = bit
                    bit_idx += 1
        col -= 2
        upward = not upward


def _mask_condition(mask: int, r: int, c: int) -> bool:
    if mask == 0:
        return (r + c) % 2 == 0
    if mask == 1:
        return r % 2 == 0
    if mask == 2:
        return c % 3 == 0
    if mask == 3:
        return (r + c) % 3 == 0
    if mask == 4:
        return ((r // 2) + (c // 3)) % 2 == 0
    if mask == 5:
        return ((r * c) % 2 + (r * c) % 3) == 0
    if mask == 6:
        return (((r * c) % 2 + (r * c) % 3) % 2) == 0
    return (((r + c) % 2 + (r * c) % 3) % 2) == 0


def _apply_format_bits(grid: List[List[int]], ecc: str, mask: int) -> None:
    size = len(grid)
    fbits = _format_bits(ecc, mask)

    # Top-left strip (bit 0 at (8,0) .. skipping timing at 6 .. up to (0,8))
    tl_coords = [
        (8, 0), (8, 1), (8, 2), (8, 3), (8, 4), (8, 5), (8, 7), (8, 8),
        (7, 8), (5, 8), (4, 8), (3, 8), (2, 8), (1, 8), (0, 8),
    ]
    for i, (r, c) in enumerate(tl_coords):
        grid[r][c] = (fbits >> (14 - i)) & 1

    # Bottom-left (bits 14..8) and top-right (bits 7..0)
    for i in range(7):
        grid[size - 1 - i][8] = (fbits >> (14 - i)) & 1
    for i in range(8):
        grid[8][size - 8 + i] = (fbits >> (7 - i)) & 1


def _penalty_score(grid: List[List[int]]) -> int:
    size = len(grid)
    penalty = 0

    # Rule 1: adjacent modules in row/col of same color (5+)
    for r in range(size):
        run_color = grid[r][0]
        run_len = 1
        for c in range(1, size):
            if grid[r][c] == run_color:
                run_len += 1
            else:
                if run_len >= 5:
                    penalty += 3 + (run_len - 5)
                run_color = grid[r][c]
                run_len = 1
        if run_len >= 5:
            penalty += 3 + (run_len - 5)

    for c in range(size):
        run_color = grid[0][c]
        run_len = 1
        for r in range(1, size):
            if grid[r][c] == run_color:
                run_len += 1
            else:
                if run_len >= 5:
                    penalty += 3 + (run_len - 5)
                run_color = grid[r][c]
                run_len = 1
        if run_len >= 5:
            penalty += 3 + (run_len - 5)

    # Rule 2: 2x2 blocks of same color
    for r in range(size - 1):
        for c in range(size - 1):
            v = grid[r][c]
            if v == grid[r][c + 1] == grid[r + 1][c] == grid[r + 1][c + 1]:
                penalty += 3

    # Rule 4: dark/light balance
    dark = sum(sum(row) for row in grid)
    total = size * size
    deviation = abs(dark * 20 - total * 10) // total
    penalty += deviation * 10

    return penalty


def encode_qr_matrix(data: str, *, ecc: str = "M") -> List[List[int]]:
    """Encodes a UTF-8 string into a square 0/1 QR Code module matrix."""
    ecc_upper = ecc.upper()
    if ecc_upper not in _EC_TABLE:
        raise ValueError(f"Unsupported ECC level: {ecc}. Use 'L' or 'M'.")

    payload = data.encode("utf-8")
    ver = _select_version(len(payload), ecc_upper)
    data_cw = _encode_data_codewords(payload, ver, ecc_upper)
    all_cw = _interleave_blocks(data_cw, ver, ecc_upper)

    base_grid, is_func = _build_function_matrix(ver)
    _place_codewords(base_grid, is_func, all_cw)

    size = len(base_grid)
    best_grid: List[List[int]] | None = None
    best_score = 10**9

    for mask in range(8):
        cand = [row[:] for row in base_grid]
        for r in range(size):
            for c in range(size):
                if not is_func[r][c] and _mask_condition(mask, r, c):
                    cand[r][c] ^= 1
        _apply_format_bits(cand, ecc_upper, mask)
        score = _penalty_score(cand)
        if score < best_score:
            best_score = score
            best_grid = cand

    assert best_grid is not None
    return best_grid


def render_qr_svg(
    data: str,
    *,
    ecc: str = "M",
    border: int = 4,
    pixel_size: int = 260,
    dark: str = "#1F1A17",
    light: str = "#FFFFFF",
) -> str:
    """Renders a UTF-8 payload as a crisp, scannable SVG QR code string."""
    matrix = encode_qr_matrix(data, ecc=ecc)
    n = len(matrix)
    view_size = n + 2 * border

    path_parts: List[str] = []
    for r, row in enumerate(matrix):
        y = r + border
        c = 0
        while c < n:
            if row[c]:
                start = c
                while c < n and row[c]:
                    c += 1
                width = c - start
                path_parts.append(f"M{start + border} {y}h{width}v1h-{width}z")
            else:
                c += 1

    path_d = "".join(path_parts)
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{pixel_size}" height="{pixel_size}" '
        f'viewBox="0 0 {view_size} {view_size}" shape-rendering="crispEdges">'
        f'<rect width="{view_size}" height="{view_size}" fill="{light}"/>'
        f'<path d="{path_d}" fill="{dark}"/>'
        f"</svg>"
    )
