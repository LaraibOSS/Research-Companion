"""How a paper reports its results: numbers, and signs of spread beside them.

Counted from the text by fixed patterns. No model, no network. It does not
judge the paper: it says how many result numbers were read and which signs
of spread (a ±, a standard deviation, a number of seeds) were found. A
spread shown only in a figure, or lost when the PDF was read, is not seen,
so "not found" here is never "absent".
"""
from __future__ import annotations

import re

#: Fewer result numbers than this and a missing spread is not worth a note.
MIN_NUMBERS = 5

_REFERENCES_RE = re.compile(r"^\s*(references|bibliography)\s*$", re.IGNORECASE | re.MULTILINE)
#: Identifiers that look like decimals: arXiv ids and DOIs are not results.
_IDENTIFIER_RE = re.compile(r"\b\d{4}\.\d{4,5}(?:v\d+)?\b|\b10\.\d{4,9}/\S+")
_PERCENT_RE = re.compile(r"\d+(?:\.\d+)?\s*%")
_DECIMAL_RE = re.compile(r"(?<![\w.])\d+\.\d{2,}(?![\w%]|\.\d|\s*%)")

_NUMBER_WORD = r"(?:\d+|two|three|four|five|six|seven|eight|nine|ten)"
#: What counts as a sign of spread, by the name shown to the researcher.
SIGNS: tuple[tuple[str, re.Pattern], ...] = (
    ("±", re.compile(r"±|\+/-|\\pm\b|(?<=\d)\s*\+-\s*(?=\d)")),
    ("standard deviation", re.compile(r"\bstandard deviations?\b|\bstd\.?\s*dev|\bs\.d\.|\bstd\b", re.IGNORECASE)),
    ("standard error", re.compile(r"\bstandard errors?\b|\bs\.e\.m?\.|\bstderr\b|\bSEM\b")),
    ("confidence interval", re.compile(r"\bconfidence intervals?\b|\b\d{2}\s*%\s*CI\b|\bCIs?\b")),
    ("error bars", re.compile(r"\berror bars?\b", re.IGNORECASE)),
    ("number of seeds or runs", re.compile(
        rf"\b{_NUMBER_WORD}\s+(?:random\s+|independent\s+|different\s+)?(?:seeds?|runs|trials|repetitions)\b",
        re.IGNORECASE)),
    ("significance test", re.compile(
        r"\bp\s*[<=>]\s*0?\.\d+|\bt-test\b|\bbootstrap|\bstatistically significant\b|\bwilcoxon\b|\bmann-whitney\b",
        re.IGNORECASE)),
)


def body(text: str) -> str:
    """The text before the reference list, when one can be found."""
    matches = list(_REFERENCES_RE.finditer(text or ""))
    return (text or "")[:matches[-1].start()] if matches else (text or "")


def reporting(text: str) -> dict:
    """Result numbers in the body of *text*, and the signs of spread found.

    ``signs`` lists every sign looked for with how often it was found, so a
    reader can see what "none found" covers.
    """
    main = _IDENTIFIER_RE.sub(" ", body(text))
    percentages = len(_PERCENT_RE.findall(main))
    decimals = len(_DECIMAL_RE.findall(main))
    signs = [{"sign": name, "found": len(pattern.findall(main))} for name, pattern in SIGNS]
    return {
        "result_numbers": percentages + decimals,
        "percentages": percentages,
        "decimals": decimals,
        "signs": signs,
        "signs_found": sum(1 for s in signs if s["found"]),
        "reference_list_left_out": bool(_REFERENCES_RE.search(text or "")),
    }


def note(found: dict) -> str:
    """One plain sentence on *found*, or "" when there is too little to say."""
    n = found.get("result_numbers", 0)
    if n < MIN_NUMBERS:
        return ""
    counted = (f"{n} result numbers were read ({found.get('percentages', 0)} percentages and "
               f"{found.get('decimals', 0)} numbers with two or more decimals)")
    present = [f"{s['sign']} ({s['found']})" for s in found.get("signs") or [] if s["found"]]
    if present:
        return (f"{counted}. Signs of spread found in the text: {', '.join(present)}. "
                "These are words found in the text; whether each belongs to a result is for you to read.")
    looked = ", ".join(s["sign"] for s in found.get("signs") or [])
    return (f"{counted}, and no sign of spread was found in the text. Looked for: {looked}. "
            "Only the text is read, so a spread shown only in a figure, or lost when the PDF "
            "was read, is not seen.")
