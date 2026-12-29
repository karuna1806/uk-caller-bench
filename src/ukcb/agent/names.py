"""Do two names sound alike? Used to search the diary, never to score a speech model.

Spelling is a poor guide to British names: Reid and Reed are one sound, Leyton and Luton are
two. So each name is first rewritten as a rough string of sounds, then two strings are compared.
Changing a vowel is cheap, because accents move vowels. Swapping "s" for "f" is cheap too,
because a phone line removes the high sounds that tell them apart. Swapping "k" for "m" is not.

This is deliberately generous. A search may return a wrong neighbour, because a second detail
settles it. Scoring may not, which is why scoring uses a short list checked by hand instead.
"""

from __future__ import annotations

import re
from functools import cache

from ..score import words

CLOSE = 0.80  # at or above this, two names are worth a second look

# Names whose spelling hides their sound. Rules cannot guess these.
IRREGULAR = {
    "sean": "shorn", "shaun": "shorn", "shawn": "shorn", "sian": "sharn", "cian": "keean",
    "kian": "keean", "niamh": "neev", "siobhan": "shivorn", "aoife": "eefa", "eilidh": "aylee",
    "isla": "eyela", "rhys": "rees", "reece": "rees", "geoff": "jef", "geoffrey": "jefry",
    "jeffrey": "jefry", "stephen": "steevn", "steven": "steevn", "stephens": "steevns",
    "stevens": "steevns", "stephenson": "steevnson", "hugh": "hew", "hughes": "hews",
    "leigh": "lee", "thomas": "tomas", "thompson": "tomson", "thomson": "tomson",
    "theresa": "tereesa", "graham": "graym", "graeme": "graym", "chloe": "klowee",
    "zoe": "zowee", "phoebe": "feebee", "joe": "jow", "davies": "dayvis", "davis": "dayvis",
    "cholmondeley": "chumlee", "featherstonehaugh": "fanshaw", "menzies": "mingis",
    "dalziel": "deeel", "beauchamp": "beecham", "marjoribanks": "marchbanks",
    "shepherd": "sheperd", "sheppard": "sheperd", "shephard": "sheperd",
    "amy": "aimee", "khan": "karn",
}  # fmt: skip

# Spelling to sound, first match wins at each position. Capitals stand for single sounds:
# S = sh, C = ch, T = th, N = ng.
RULES = [
    (r"^kn|^gn|^pn", "n"), (r"^wr", "r"), (r"^ps", "s"), (r"^mac(?=[^aeiouhk])|^mc", "mak"),
    (r"^x", "s"), (r"^wh", "w"), (r"tch", "C"), (r"tth", "T"), (r"sch|sh", "S"),
    (r"(?<=[aeiou])(?:ci|ti|si)(?=a|ou)", "S"),
    (r"ch(?=[lrn]|$)|(?<=i)ch(?=[ao])", "k"), (r"ch", "C"),
    (r"ph", "f"), (r"th", "T"), (r"dg(?=[eiy])", "j"), (r"(?<=[aeiou])gh(?=t|$|[aeiou])", ""),
    (r"gh", "g"), (r"ng", "N"), (r"ck|cq|que$", "k"), (r"qu", "kw"), (r"c(?=[eiy])", "s"), (r"c", "k"),
    (r"(?<!^)g(?=e$|es$)|^g(?=e)", "j"), (r"x", "ks"), (r"z", "s"), (r"mb$", "m"),
    (r"(?<=m)p(?=[st])", ""), (r"(?<=[aeiou])h(?=[^aeiou]|$)", ""),
    # vowels, down to the handful that matter
    (r"aire?$|are$", "er"), (r"a(?=[^aeiouy]es?$)", "e"),
    (r"ies$", "is"), (r"eigh|aigh|ay|ai|ey(?=.)|ei(?=g)", "e"),
    (r"ea|ee|ei|ie(?!$)|ey$|ie$|y$", "i"), (r"oo|ou|ue|ew|eu|ui", "u"),
    (r"au|aw|oa|ow|ough", "o"), (r"y", "i"), (r"(?<=[^aeiou])e(?=s?$)", ""),
]  # fmt: skip
COMPILED = [(re.compile(pattern), sound) for pattern, sound in RULES]

VOWELS = set("aeiou")
NEAR_VOWELS = [set("ie"), set("ae"), set("ou")]
# Sounds that a phone line, or a quick speaker, easily turns into one another.
MUDDLED = [set("sfTSC"), set("mnN"), set("ptk"), set("bdg"), set("bpv"), set("vf"), set("td"),
           set("kg"), set("jCS"), set("lr"), set("wr")]  # fmt: skip


@cache
def sound(name: str) -> str:
    """A rough string of sounds: Catherine and Kathryn both become "kaTrin"."""
    out = []
    for word in words(name):
        word = IRREGULAR.get(word, word)
        i = 0
        while i < len(word):
            for pattern, replacement in COMPILED:
                m = pattern.match(word, i)
                if m and m.end() > i:
                    out.append(replacement)
                    i = m.end()
                    break
            else:
                out.append(word[i])
                i += 1
    text = re.sub(r"(.)\1+", r"\1", "".join(out))
    # After the first vowel, one squeezed before r, l or n is barely spoken: Catherine, Kathryn.
    first = next((i for i, c in enumerate(text) if c in VOWELS), len(text)) + 1
    return text[:first] + re.sub(r"(?<=[^aeiou])[aeiou](?=[rln][aeiou])", "", text[first:])


def _swap(a: str, b: str) -> float:
    if a == b:
        return 0.0
    if a in VOWELS and b in VOWELS:
        return 0.35 if any(a in group and b in group for group in NEAR_VOWELS) else 0.7
    if any(a in group and b in group for group in MUDDLED):
        return 0.5
    return 1.0


def _skip(a: str) -> float:
    return 0.5 if a in VOWELS or a == "h" else 0.8


@cache
def alike(a: str, b: str) -> float:
    """1.0 for the same sound, 0.0 for nothing in common."""
    x, y = sound(a), sound(b)
    if x == y:
        return 1.0
    row = [0.0]
    for c in y:
        row.append(row[-1] + _skip(c))
    for c in x:
        before, row = row, [row[0] + _skip(c)]
        for j, d in enumerate(y, 1):
            row.append(min(before[j - 1] + _swap(c, d), before[j] + _skip(c), row[-1] + _skip(d)))
    return max(0.0, 1.0 - row[-1] / max(len(x), len(y), 1))


def same_spelling(a: str, b: str) -> bool:
    return "".join(words(a)) == "".join(words(b))
