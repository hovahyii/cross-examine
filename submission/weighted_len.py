#!/usr/bin/env python3
"""X (Twitter) weighted-length counter.

X counts a post by code-point *weight*, not by raw characters
(https://developer.x.com/en/docs/counting-characters):

  * every URL (http:// or https://...) counts as 23 characters, whatever its
    real length, because X shortens links to t.co;
  * most scripts (Latin, Cyrillic, Arabic, ...) weigh 100 per code point;
  * CJK / Hangul / Kana / full-width forms weigh 200;
  * a few invisible code points weigh 0.

Weighted length = sum(weights) / scale with scale = 100, so the 280 limit
means 280 Latin-equivalent characters.

The range table below covers the scripts X distinguishes; it is exact for
this post, which is pure ASCII: every character is one weight-100 unit and
the single URL counts as 23.

Usage:
    python3 weighted_len.py <file> [--limit 280]
"""

import re
import sys

URL = re.compile(r"https?://\S+")

DEFAULT_WEIGHT = 100
SCALE = 100
URL_WEIGHT = 23

# (first, last, weight) ranges with a non-default weight.
# 200: scripts X counts double; 0: invisible code points X does not count.
WEIGHTED_RANGES = [
    (0x1100, 0x115F, 200),    # Hangul Jamo
    (0x2E80, 0x303E, 200),    # CJK radicals, Kangxi, CJK symbols
    (0x3041, 0x33FF, 200),    # Hiragana .. CJK compatibility
    (0x3400, 0x4DBF, 200),    # CJK unified ideographs extension A
    (0x4E00, 0x9FFF, 200),    # CJK unified ideographs
    (0xA000, 0xA4CF, 200),    # Yi
    (0xA960, 0xA97F, 200),    # Hangul Jamo extension A
    (0xAC00, 0xD7A3, 200),    # Hangul syllables
    (0xF900, 0xFAFF, 200),    # CJK compatibility ideographs
    (0xFE10, 0xFE19, 200),    # vertical forms
    (0xFE30, 0xFE6F, 200),    # CJK compatibility forms
    (0xFF00, 0xFF60, 200),    # full-width forms
    (0xFFE0, 0xFFE6, 200),    # full-width signs
    (0x1F200, 0x1F2FF, 200),  # enclosed ideographic supplement
    (0x20000, 0x3FFFD, 200),  # CJK extensions B and beyond
    (0x200B, 0x200D, 0),      # zero-width space / joiners
    (0xFEFF, 0xFEFF, 0),      # BOM / zero-width no-break space
]


def code_point_weight(ch):
    cp = ord(ch)
    for first, last, weight in WEIGHTED_RANGES:
        if first <= cp <= last:
            return weight
    return DEFAULT_WEIGHT


def segment_weight(text):
    return sum(code_point_weight(ch) for ch in text)


def weighted_length(text):
    total = 0
    position = 0
    for match in URL.finditer(text):
        total += segment_weight(text[position:match.start()])
        total += URL_WEIGHT * SCALE
        position = match.end()
    total += segment_weight(text[position:])
    return total // SCALE


def main(argv):
    if len(argv) < 2:
        print("usage: weighted_len.py <file> [--limit N]", file=sys.stderr)
        return 2
    path = argv[1]
    limit = int(argv[argv.index("--limit") + 1]) if "--limit" in argv else 280
    with open(path, encoding="utf-8") as handle:
        text = handle.read()

    urls = URL.findall(text)
    raw = weighted_length(text)
    counted = weighted_length(text.rstrip())

    print(f"file: {path}")
    print(f"weighted length (file as written, trailing whitespace included): {raw}")
    print(f"weighted length (trailing whitespace stripped, as pasted):        {counted}")
    print(f"limit: {limit}")
    print(f"margin: {limit - counted}")
    print(f"urls: {len(urls)} (each counted as {URL_WEIGHT})")
    for url in urls:
        print(f"  - {url} (raw {len(url)}, counted {URL_WEIGHT})")
    print("result: " + ("PASS" if counted <= limit else "FAIL"))
    return 0 if counted <= limit else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
