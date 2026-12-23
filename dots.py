"""Draws one dot for each time YouTube showed the video, with the clicks lit up. Returns an image address for an <img>."""
import math
from urllib.parse import quote

GOLDEN = 0.6180339887


def per_dot(shown):
    """1 while it fits, then 2, 5, 10, 20... so there are never more than 2,000 dots."""
    step, power = 1, 1
    while shown / step > 2000:
        step = next((m * power for m in (1, 2, 5) if m * power > step), None) or 10 * power
        power = 10 ** int(math.log10(step))
    return step


def places(count, total):
    """Spreads the clicked dots evenly but not in rows. Always the same for the same numbers."""
    chosen, i = [], 1
    while len(chosen) < min(count, total):
        spot = int((i * GOLDEN % 1) * total)
        while spot in chosen:
            spot = (spot + 1) % total
        chosen.append(spot)
        i += 1
    return chosen


def field(shown, clicked, columns=75):
    step = per_dot(shown)
    total = max(1, round(shown / step))
    lit = set(places(round(clicked / step), total))
    rows = math.ceil(total / columns)
    at = lambda i: (i % columns * 10 + 5, i // columns * 10 + 5)
    quiet = "".join("M%d %dh0" % at(i) for i in range(total) if i not in lit)
    bright = "".join('<circle cx="%d" cy="%d" r="6"/>' % at(i) for i in sorted(lit))
    return "data:image/svg+xml," + quote(
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="-3 -3 {columns * 10 + 6} {rows * 10 + 6}">'
        f'<path d="{quiet}" fill="none" stroke="#7488b0" stroke-width="4.4" stroke-linecap="round"/><g fill="#f2b632">{bright}</g></svg>')
