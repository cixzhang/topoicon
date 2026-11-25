"""Delta-coded exact masters (GR1 experiment): store a master's path as
residuals against a prediction instead of in full.

Every number of a master is an integer in 1/1000 u. A master is written in
its own spelling (command letters). Each number is stored as the
difference from a predicted number:

  - segments that align with the anchor master's structure (same segment
    kinds, aligned with difflib) are predicted from the anchor's points,
    or from anchor + (pole - anchor) * t when a pole master exists
    (variable-font style interpolation; integer rounding, so encoder and
    decoder agree exactly);
  - other segments are predicted as "no movement" (relative 0).

Decoding = prediction + residual, so the result equals the source path
exactly (same commands, same values). The prediction depends only on the
stored anchor and pole masters, not on the generator, so a generator
change cannot invalidate stored deltas.
"""
import difflib

import exact_path as X

LETTERS = "MmLlHhVvCcSsQqTtAaZz"
KIND = {"M": "M", "L": "L", "H": "L", "V": "L", "C": "C", "S": "S",
        "Q": "Q", "T": "T", "A": "A", "Z": "Z"}
SEG_VALUES = {"M": 2, "L": 2, "C": 6, "S": 4, "Q": 4, "T": 2, "A": 7, "Z": 0}
ARITY = {"M": 2, "L": 2, "H": 1, "V": 1, "C": 6, "S": 4, "Q": 4, "T": 2,
         "A": 7, "Z": 0}


def _int(token):
    mantissa, decimals = token
    if decimals > 3:
        raise ValueError("more than 3 decimals")
    return mantissa * 10 ** (3 - decimals)


def _token(value):
    decimals = 3
    while decimals > 0 and value % 10 == 0:
        value //= 10
        decimals -= 1
    return (value, decimals)


def _spelled(letter, pts, cx, cy):
    upper = letter.upper()
    rel = letter != upper
    if upper == "Z":
        return []
    if upper == "H":
        return [pts[0] - (cx if rel else 0)]
    if upper == "V":
        return [pts[1] - (cy if rel else 0)]
    if upper == "A":
        return pts[:5] + [pts[5] - (cx if rel else 0), pts[6] - (cy if rel else 0)]
    return [pts[j] - ((cx if j % 2 == 0 else cy) if rel else 0) for j in range(len(pts))]


def _absolute(letter, nums, cx, cy):
    upper = letter.upper()
    rel = letter != upper
    if upper == "H":
        return [nums[0] + (cx if rel else 0), cy]
    if upper == "V":
        return [cx, nums[0] + (cy if rel else 0)]
    if upper == "A":
        return nums[:5] + [nums[5] + (cx if rel else 0), nums[6] + (cy if rel else 0)]
    return [nums[j] + ((cx if j % 2 == 0 else cy) if rel else 0) for j in range(len(nums))]


def normalize(d):
    """Path text -> (kinds, segments of absolute ints, spelling letters)."""
    kinds, segs, spell = [], [], []
    cx = cy = sx = sy = 0
    for cmd, nums in X.tokenize(d):
        if isinstance(nums, str):
            raise ValueError("path uses exponents (raw fallback)")
        upper = cmd.upper()
        if upper == "Z":
            kinds.append("Z"); segs.append([]); spell.append(cmd)
            cx, cy = sx, sy
            continue
        values = [_int(t) for t in nums]
        n = ARITY[upper]
        if len(values) % n:
            raise ValueError("argument count")
        for j in range(0, len(values), n):
            letter = cmd if j == 0 or upper != "M" else ("l" if cmd == "m" else "L")
            pts = _absolute(letter, values[j:j + n], cx, cy)
            kinds.append(KIND[letter.upper()]); segs.append(pts); spell.append(letter)
            cx, cy = pts[-2], pts[-1]
            if letter.upper() == "M":
                sx, sy = cx, cy
    return kinds, segs, spell


def to_path(kinds, segs, spell):
    """Inverse of normalize: rebuild path text with the same values."""
    tokens, cx, cy, sx, sy = [], 0, 0, 0, 0
    for kind, pts, letter in zip(kinds, segs, spell):
        if kind == "Z":
            tokens.append((letter, [])); cx, cy = sx, sy
            continue
        tokens.append((letter, [_token(v) for v in _spelled(letter, pts, cx, cy)]))
        cx, cy = pts[-2], pts[-1]
        if kind == "M":
            sx, sy = cx, cy
    return X.detokenize(tokens)


def alignment(kinds_a, kinds_b):
    """{segment index in b: segment index in a} for segments of equal kind."""
    out = {}
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(
            None, kinds_a, kinds_b, autojunk=False).get_opcodes():
        if tag == "equal":
            for a, b in zip(range(i1, i2), range(j1, j2)):
                out[b] = a
    return out


def predict(anchor, pole=None, t_num=0, t_den=1):
    """Predicted segments on the anchor's structure."""
    kinds, segs, _ = anchor
    if pole is None or t_num == 0:
        return [list(s) for s in segs]
    match = {a: b for b, a in alignment(kinds, pole[0]).items()}   # anchor -> pole
    out = []
    for i, seg in enumerate(segs):
        target = pole[1][match[i]] if i in match else seg
        out.append([x + (2 * (y - x) * t_num + t_den) // (2 * t_den) for x, y in zip(seg, target)])
    return out


def _no_move(kind, letter, cx, cy):
    if letter != letter.upper():
        return [0] * ARITY[letter.upper()]
    if kind == "A":
        return _spelled(letter, [0, 0, 0, 0, 0, cx, cy], cx, cy)
    return _spelled(letter, [cx, cy] * (SEG_VALUES[kind] // 2), cx, cy)


def encode(w, anchor, predicted, master):
    kinds_a = anchor[0]
    kinds, segs, spell = master
    match = alignment(kinds_a, kinds)
    w.uvarint(len(spell))
    for letter in spell:
        w.u8(LETTERS.index(letter))
    runs = []
    for b, a in sorted(match.items()):
        if runs and runs[-1][0] + runs[-1][2] == b and runs[-1][1] + runs[-1][2] == a:
            runs[-1][2] += 1
        else:
            runs.append([b, a, 1])
    w.uvarint(len(runs))
    pb = pa = 0
    for b, a, n in runs:
        w.uvarint(b - pb); w.svarint(a - pa); w.uvarint(n)
        pb, pa = b + n, a + n
    cx = cy = sx = sy = 0
    residuals = []
    for i, (kind, letter) in enumerate(zip(kinds, spell)):
        if kind == "Z":
            cx, cy = sx, sy
            continue
        actual = _spelled(letter, segs[i], cx, cy)
        guess = (_spelled(letter, predicted[match[i]], cx, cy) if i in match
                 else _no_move(kind, letter, cx, cy))
        for x, y in zip(actual, guess):
            w.svarint(x - y)
            residuals.append(x - y)
        cx, cy = segs[i][-2], segs[i][-1]
        if kind == "M":
            sx, sy = cx, cy
    return residuals


def decode(r, predicted):
    spell = [LETTERS[r.u8()] for _ in range(r.uvarint())]
    kinds = [KIND[s.upper()] for s in spell]
    match, pb, pa = {}, 0, 0
    for _ in range(r.uvarint()):
        b = pb + r.uvarint(); a = pa + r.svarint(); n = r.uvarint()
        for k in range(n):
            match[b + k] = a + k
        pb, pa = b + n, a + n
    segs, cx, cy, sx, sy = [], 0, 0, 0, 0
    for i, (kind, letter) in enumerate(zip(kinds, spell)):
        if kind == "Z":
            segs.append([]); cx, cy = sx, sy
            continue
        guess = (_spelled(letter, predicted[match[i]], cx, cy) if i in match
                 else _no_move(kind, letter, cx, cy))
        pts = _absolute(letter, [g + r.svarint() for g in guess], cx, cy)
        segs.append(pts)
        cx, cy = pts[-2], pts[-1]
        if kind == "M":
            sx, sy = cx, cy
    return kinds, segs, spell
