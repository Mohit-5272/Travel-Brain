"""Exact passport aliases shared with the trip builder. Never infer from origin."""

import json
from pathlib import Path
import re
import unicodedata

# ISO alpha-3 -> display country, alpha-2, additional names and demonyms.
PASSPORTS = json.loads(
    (Path(__file__).resolve().parents[2] / "client/src/utils/passports.json").read_text(encoding="utf8")
)
ASK_PASSPORT = (
    'Which passport will you travel on? Reply with one country or nationality, '
    'for example **Nationality: "Indian"**. For different passports, check each separately.'
)
ASK_DESTINATION = "Where are you travelling? Reply with the destination, for example **Visa for Japan**."


def _key(value: str) -> str:
    value = unicodedata.normalize("NFKD", value).lower()
    value = "".join(c for c in value if not unicodedata.combining(c))
    return " ".join(re.sub(r"[-’',]", " ", value.replace(".", "")).split())


_ALIASES = {_key(name): code for code, names in PASSPORTS.items() for name in [code, *names]}


def passport_code(value: str) -> str:
    """Unknown, ambiguous and combined values deliberately have no match."""
    return _ALIASES.get(_key(value), "") if isinstance(value, str) else ""


# Consume the whole declaration, so a valid prefix cannot hide another passport.
_FIELD = re.compile(
    r"\b(?:my\s+|our\s+)?(?:(?:passport\s+)?nationalit(?:y|ies)|citizenship|passport(?: country)?)"
    r"[ \t]*(?::|=|\bis\b|\bare\b|\bfrom\b|\bissued by\b)[ \t]*"
    r"|\b(?:citizen(?:s)? of|national of)\s+", re.I,
)
_END = re.compile(
    r'[!?\n;]|(?<!\b[A-Za-z])\.(?=\s|$)|\s+(?=(?:travell?ing|visiting|going|flying|to|from|for|with)\s)'
    r'|,\s*(?=(?:I|we|do|what|can|plan|visa|destination|from|to|passport|nationality)\b)', re.I,
)
_DOCUMENT = re.compile(
    r"\b([\w.’'-]+(?:\s+[\w.’'-]+){0,6})\s+(?:passports?|citizens?|nationals?)\b"
    r"(?!\s+(?:of|from|issued|country|nationality)\b)(?:\s+holders?)?", re.I,
)
_SELF = re.compile(r"\b(?:I am|I['’]m|we are|we['’]re)\s+(?:an?\s+)?([^.,;!?\n]+)", re.I)


def read_passport(query: str) -> tuple[str | None, str]:
    """Return None when omitted, empty string for invalid/conflicting declarations."""
    codes = set()
    pieces = []
    start = 0
    for match in _FIELD.finditer(query):
        if match.start() < start:
            continue
        pieces.append(query[start:match.start()])
        tail = query[match.end():]
        end = _END.search(tail)
        value = tail[:end.start()] if end else tail
        codes.add(passport_code(value.strip().strip('"“”').strip("'")))
        start = match.end() + len(value)
    pieces.append(query[start:])
    remaining = " ".join(pieces).strip(" \t\r\n.,;!?")

    def document(match):
        words = match[1].split()
        for i in range(len(words)):
            phrase = " ".join(words[i:])
            if phrase.lower() in {"my", "our", "in", "is", "it", "no", "to", "a", "an"} and not phrase.isupper():
                continue
            code = passport_code(phrase)
            if code:
                prefix = " ".join(words[:i])
                if re.search(r"(?:\b(?:and|or|not)|/|&)\s*$", prefix or remaining[:match.start()], re.I):
                    codes.add("")
                codes.add(code)
                return prefix
        if re.search(r"\bpassports?\b", match[0], re.I) and words[-1].lower() not in {"my", "our", "a", "the", "your"}:
            codes.add("")
        return match[0]

    remaining = _DOCUMENT.sub(document, remaining).strip(" \t\r\n.,;!?")
    for match in _SELF.finditer(remaining):
        value = re.split(r"\s+(?:travell?ing|visiting|going|flying|from|with|and\s+(?:I|we|need))\b", match[1], flags=re.I)[0]
        if re.search(r"\s+(?:and|or)\s+|[/&]", value, re.I) and passport_code(re.split(r"\s+|[/&]", value)[0]):
            codes.add("")
        code = passport_code(value)
        if code and len(value) > 3:
            codes.add(code)
            if match[0] == remaining:
                remaining = ""
    if not codes:
        return None, remaining
    return (codes.pop() if len(codes) == 1 else ""), remaining
