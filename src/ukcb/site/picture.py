"""The picture in the README: every caller, every version, drawn from the run itself.

It is plain SVG with no fonts or scripts, because that is all GitHub will show. There are two, for
readers with a light screen and a dark one.
"""

from __future__ import annotations

from html import escape

WIDTH, EDGE = 1100, 2
SIZE, GAP, BREAK = 18, 3.2, 14  # one square, the space after it, and the space between groups
ROW, TOP = 66, 96
COLOURS = {
    "light": {"ink": "#111111", "right": "#111111", "same": "#8f8f87"},
    "dark": {"ink": "#f2f2ee", "right": "#6f6f68", "same": "#c9c9c2"},
}
YELLOW = "#ffe600"
RIGHT, NOBODY, WRONG = 0, 1, 2


def square(x: float, y: float, ending: int, colour: dict) -> str:
    box = f'x="{x:.1f}" y="{y:.1f}" width="{SIZE}" height="{SIZE}"'
    if ending == RIGHT:
        return f'<rect {box} fill="{colour["right"]}"/>'
    if ending == NOBODY:
        inside = f'x="{x + 1:.1f}" y="{y + 1:.1f}" width="{SIZE - 2}" height="{SIZE - 2}"'
        return f'<rect {inside} fill="none" stroke="{colour["ink"]}" stroke-width="1.6"/>'
    if ending == WRONG:  # a cross as well as a colour, for anyone who cannot see the yellow
        cross = f"M{x + 5.5:.1f} {y + 5.5:.1f}l7 7m0 -7l-7 7"
        return (
            f'<rect {box} fill="{YELLOW}"/><path d="{cross}" stroke="#111111" stroke-width="2.2"/>'
        )
    return f'<rect {box} fill="{colour["same"]}"/>'


def callers(agent: dict, theme: str) -> str:
    colour = COLOURS[theme]
    parts: list[str] = []

    def write(x: float, y: float, words: str, size=17, weight=400, end=False) -> None:
        side = ' text-anchor="end"' if end else ""
        text = escape(words, quote=False)
        parts.append(
            f'<text x="{x:.1f}" y="{y}" font-size="{size}" font-weight="{weight}"{side}>{text}</text>'
        )

    for x, ending, words in (
        (EDGE, RIGHT, "Right booking"),
        (166, NOBODY, "Nobody booked"),
        (340, WRONG, "Wrong person booked"),
    ):
        parts.append(square(x, 6, ending, colour))
        write(x + SIZE + 9, 21, words)

    # The squares share out the width that is left once the gaps are taken off.
    groups = agent["data"]["groups"]
    step = (WIDTH - 2 * EDGE - BREAK * (len(groups) - 1) + GAP * len(groups)) / sum(groups)
    places, x = [], float(EDGE)
    for kind, count in zip(agent["kinds"], groups, strict=True):
        end = x + count * step - GAP
        parts.append(f'<path d="M{x:.1f} 50H{end:.1f}" stroke="{colour["ink"]}"/>')
        write(x, 70, kind["name"], size=15)
        places += [x + i * step for i in range(count)]
        x = end + BREAK

    for i, version in enumerate(agent["versions"]):
        y = TOP + i * ROW
        write(EDGE, y + 8, f"{version['number']}. {version['change']}", weight=700)
        count = (
            f"{version['right']} right, {version['failed']} nobody booked, {version['wrong']} wrong"
        )
        write(WIDTH - EDGE, y + 8, count, end=True)
        endings = agent["data"]["versions"][i]["outcomes"]
        parts += [square(at, y + 18, e, colour) for at, e in zip(places, endings, strict=True)]

    height = TOP + len(agent["versions"]) * ROW - 18
    title = escape(agent["headline"])
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {WIDTH} {height}" role="img" '
        f'aria-label="{title}" fill="{colour["ink"]}" '
        "font-family=\"'Helvetica Neue', Helvetica, Arial, sans-serif\">"
        f"<title>{title}</title>\n" + "\n".join(parts) + "\n</svg>\n"
    )
