"""Exact SVG path storage: a lossless token codec for master path data.

A master that a designer drew (or approved) must render exactly like its
source SVG. The browser parses path data into numbers, so the stored form
keeps every command letter, its absolute/relative case, and every number's
exact decimal value. Separators and number spelling may change ("0.5" may
come back as ".5"); the parsed numbers, and therefore the pixels, do not.

Token stream for one path (all integers are varints):
  command  uvarint: index into COMMANDS (shared with v3-decoder.js)
  count    uvarint: numbers that follow before the next command
  number   zigzag varint of (mantissa * 8 + decimals), where the value is
           mantissa / 10**decimals and decimals is 0..7. Arc flags are
           stored as numbers 0 or 1.
A path whose data cannot be tokenized exactly (an exponent, more than
7 decimals) is stored as raw text instead.
"""
import re

COMMANDS = "MmLlHhVvCcSsQqTtAaZz"
_NUM = re.compile(r"[+-]?(?:\d+\.?\d*|\.\d+)")
_WS = re.compile(r"[\s,]*")
ARC = "Aa"


class NotExact(ValueError):
    """Path data that the token codec cannot reproduce exactly."""


def _number(text):
    neg = text.startswith("-")
    t = text.lstrip("+-")
    whole, _, frac = t.partition(".")
    frac = frac.rstrip("0")
    if len(frac) > 7:
        raise NotExact(f"more than 7 decimals: {text}")
    mantissa = int((whole or "0") + frac) if (whole or frac) else 0
    return (-mantissa if neg else mantissa), len(frac)


def tokenize(d):
    """Path data -> [(command, [(mantissa, decimals), ...]), ...]."""
    if "e" in d or "E" in d:
        raise NotExact("exponent in path data")
    out = []
    i, n = 0, len(d)
    cmd = None
    while True:
        i = _WS.match(d, i).end()
        if i >= n:
            break
        ch = d[i]
        if ch in COMMANDS:
            cmd = ch
            out.append((ch, []))
            i += 1
            continue
        if cmd is None:
            raise NotExact("number before the first command")
        nums = out[-1][1]
        if cmd in ARC and len(nums) % 7 in (3, 4) and ch in "01":
            # Arc flags are single characters and may be unseparated.
            nums.append((int(ch), 0))
            i += 1
            continue
        m = _NUM.match(d, i)
        if not m:
            raise NotExact(f"unexpected character {ch!r} at {i}")
        nums.append(_number(m.group(0)))
        i = m.end()
    return out


def format_number(mantissa, decimals):
    """(mantissa, decimals) -> the shortest decimal text for that value."""
    neg = mantissa < 0
    digits = str(abs(mantissa)).rjust(decimals + 1, "0")
    whole, frac = (digits[:-decimals], digits[-decimals:]) if decimals \
        else (digits, "")
    text = whole.lstrip("0") if frac else whole
    if frac:
        text = (text or "0") + "." + frac
    return ("-" if neg else "") + text


def detokenize(tokens):
    """Tokens -> path data with the same command sequence and values."""
    parts = []
    for cmd, nums in tokens:
        parts.append(cmd + " ".join(format_number(m, k) for m, k in nums))
    return "".join(parts)


def encode_path(w, d):
    """Write one path's data with a v3 Writer. Returns 'tokens' or 'raw'."""
    try:
        tokens = tokenize(d)
    except NotExact:
        w.uvarint(0)
        w.string(d)
        return "raw"
    w.uvarint(len(tokens) + 1)
    for cmd, nums in tokens:
        w.uvarint(COMMANDS.index(cmd))
        w.uvarint(len(nums))
        for mantissa, decimals in nums:
            w.svarint(mantissa * 8 + decimals)
    return "tokens"


def decode_path(r):
    """Read one path's data with a v3 Reader -> path data text."""
    count = r.uvarint()
    if count == 0:
        return r.string()
    tokens = []
    for _ in range(count - 1):
        cmd = COMMANDS[r.uvarint()]
        nums = []
        for _ in range(r.uvarint()):
            v = r.svarint()
            decimals = v & 7
            nums.append(((v - decimals) // 8, decimals))
        tokens.append((cmd, nums))
    return detokenize(tokens)
