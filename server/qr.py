"""A small QR code maker (byte mode, error correction level M, versions 1-6), as SVG.

Only used for the link to a lane's watch page, so short texts (up to 106 bytes) are enough.
Written here instead of a package: the Pi gets its Python packages from apt, often without internet
at the range. Follows ISO/IEC 18004; checked with OpenCV's QR readers (all versions and masks).
"""
from __future__ import annotations

# level M, per version: (data codewords per block, number of blocks, EC codewords per block)
_BLOCKS = {1: (16, 1, 10), 2: (28, 1, 16), 3: (44, 1, 26), 4: (32, 2, 18), 5: (43, 2, 24), 6: (27, 4, 16)}

# ---- Reed-Solomon over GF(256), polynomial 0x11D ------------------------------------------
_EXP = [0] * 512
_LOG = [0] * 256
_x = 1
for _i in range(255):
    _EXP[_i] = _x
    _LOG[_x] = _i
    _x <<= 1
    if _x & 0x100:
        _x ^= 0x11D
for _i in range(255, 512):
    _EXP[_i] = _EXP[_i - 255]


def _mul(a: int, b: int) -> int:
    return 0 if a == 0 or b == 0 else _EXP[_LOG[a] + _LOG[b]]


def _ec_codewords(data: list[int], n: int) -> list[int]:
    gen = [1]                                   # product of (x - a^i), i = 0..n-1, highest power first
    for i in range(n):
        gen = [a ^ _mul(b, _EXP[i]) for a, b in zip(gen + [0], [0] + gen)]
    rem = [0] * n
    for d in data:
        factor = d ^ rem[0]
        rem = rem[1:] + [0]
        for j in range(n):
            rem[j] ^= _mul(gen[j + 1], factor)
    return rem


# ---- the symbol ---------------------------------------------------------------------------
def _codewords(text: bytes) -> tuple[int, list[int]]:
    """Smallest version that holds the text, and all codewords (data and EC, interleaved)."""
    for version, (per_block, blocks, ec) in _BLOCKS.items():
        if len(text) + 2 <= per_block * blocks:   # mode + length take 12 bits, the end at most 4
            break
    else:
        raise ValueError(f"text too long for a QR code: {len(text)} bytes (max 106)")
    capacity = per_block * blocks
    bits = "0100" + f"{len(text):08b}" + "".join(f"{b:08b}" for b in text)
    bits += "0" * min(4, capacity * 8 - len(bits))
    bits += "0" * (-len(bits) % 8)
    data = [int(bits[i:i + 8], 2) for i in range(0, len(bits), 8)]
    pad = [0xEC, 0x11]
    data += [pad[i % 2] for i in range(capacity - len(data))]
    split = [data[i * per_block:(i + 1) * per_block] for i in range(blocks)]
    ecs = [_ec_codewords(b, ec) for b in split]
    out = [b[i] for i in range(per_block) for b in split]
    out += [e[i] for i in range(ec) for e in ecs]
    return version, out


_MASKS = [
    lambda x, y: (x + y) % 2 == 0,
    lambda x, y: y % 2 == 0,
    lambda x, y: x % 3 == 0,
    lambda x, y: (x + y) % 3 == 0,
    lambda x, y: (x // 3 + y // 2) % 2 == 0,
    lambda x, y: x * y % 2 + x * y % 3 == 0,
    lambda x, y: (x * y % 2 + x * y % 3) % 2 == 0,
    lambda x, y: ((x + y) % 2 + x * y % 3) % 2 == 0,
]


class _Symbol:
    def __init__(self, version: int):
        self.size = 17 + 4 * version
        self.dark = [[False] * self.size for _ in range(self.size)]
        self.fixed = [[False] * self.size for _ in range(self.size)]
        self._functions(version)

    def set(self, x: int, y: int, dark: bool, fixed: bool = True) -> None:
        self.dark[y][x] = dark
        if fixed:
            self.fixed[y][x] = True

    def _functions(self, version: int) -> None:
        s = self.size
        for i in range(s):                      # timing lines
            self.set(6, i, i % 2 == 0)
            self.set(i, 6, i % 2 == 0)
        for cx, cy in ((3, 3), (s - 4, 3), (3, s - 4)):   # finders with their light border
            for dy in range(-4, 5):
                for dx in range(-4, 5):
                    x, y = cx + dx, cy + dy
                    if 0 <= x < s and 0 <= y < s:
                        d = max(abs(dx), abs(dy))
                        self.set(x, y, d not in (2, 4))
        if version >= 2:                        # one alignment pattern (versions 2-6)
            c = 4 * version + 10
            for dy in range(-2, 3):
                for dx in range(-2, 3):
                    self.set(c + dx, c + dy, max(abs(dx), abs(dy)) != 1)
        self.format_bits(0)                     # reserve the format areas (and the dark module)

    def format_bits(self, mask: int) -> None:
        data = (0 << 3) | mask                  # level M = 00
        rem = data
        for _ in range(10):
            rem = (rem << 1) ^ ((rem >> 9) * 0x537)
        bits = ((data << 10) | rem) ^ 0x5412
        bit = lambda i: (bits >> i) & 1 == 1
        s = self.size
        for i in range(6):
            self.set(8, i, bit(i))
        self.set(8, 7, bit(6))
        self.set(8, 8, bit(7))
        self.set(7, 8, bit(8))
        for i in range(9, 15):
            self.set(14 - i, 8, bit(i))
        for i in range(8):
            self.set(s - 1 - i, 8, bit(i))
        for i in range(8, 15):
            self.set(8, s - 15 + i, bit(i))
        self.set(8, s - 8, True)                # always dark

    def place(self, codewords: list[int]) -> None:
        s, i, total = self.size, 0, len(codewords) * 8
        right = s - 1
        while right >= 1:
            if right == 6:                      # skip the vertical timing line
                right = 5
            upward = ((right + 1) & 2) == 0
            for vert in range(s):
                y = s - 1 - vert if upward else vert
                for x in (right, right - 1):
                    if not self.fixed[y][x] and i < total:
                        self.dark[y][x] = (codewords[i >> 3] >> (7 - (i & 7))) & 1 == 1
                        i += 1
            right -= 2

    def apply_mask(self, mask: int) -> None:
        f = _MASKS[mask]
        for y in range(self.size):
            for x in range(self.size):
                if not self.fixed[y][x] and f(x, y):
                    self.dark[y][x] = not self.dark[y][x]

    def penalty(self) -> int:
        """Lower is easier to read: long runs, 2x2 blocks, finder look-alikes, dark/light balance."""
        s, d, p = self.size, self.dark, 0
        lines = [row for row in d] + [[d[y][x] for y in range(s)] for x in range(s)]
        for line in lines:
            run = 1
            for a, b in zip(line, line[1:]):
                if a == b:
                    run += 1
                else:
                    p += run - 2 if run >= 5 else 0
                    run = 1
            p += run - 2 if run >= 5 else 0
            text = "".join("1" if m else "0" for m in line)
            p += 40 * (text.count("10111010000") + text.count("00001011101"))
        for y in range(s - 1):
            for x in range(s - 1):
                if d[y][x] == d[y][x + 1] == d[y + 1][x] == d[y + 1][x + 1]:
                    p += 3
        dark = sum(map(sum, d))
        p += 10 * (abs(dark * 20 - s * s * 10) // (s * s))
        return p


def matrix(text: str) -> list[list[bool]]:
    """The QR code of `text` as rows of modules (True = dark), without the quiet zone."""
    version, codewords = _codewords(text.encode("utf-8"))
    best = None
    for mask in range(8):
        sym = _Symbol(version)
        sym.place(codewords)
        sym.apply_mask(mask)
        sym.format_bits(mask)
        score = sym.penalty()
        if best is None or score < best[0]:
            best = (score, sym)
    return best[1].dark


def svg(text: str, quiet: int = 4) -> str:
    """The QR code as an SVG picture (scales to any size; black on white, with the quiet zone)."""
    m = matrix(text)
    n = len(m) + 2 * quiet
    path = "".join(f"M{x + quiet} {y + quiet}h1v1h-1z" for y, row in enumerate(m) for x, dark in enumerate(row) if dark)
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {n} {n}" shape-rendering="crispEdges">'
            f'<rect width="{n}" height="{n}" fill="#fff"/><path d="{path}" fill="#000"/></svg>')
