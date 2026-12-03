"""Recognise the conference a citation or a catalogue record names.

The same conference is written many ways: "NeurIPS", "NIPS", "Advances in
Neural Information Processing Systems 35". Comparing venue strings directly
would report most correct citations as wrong, so only conferences in the
table below are recognised, each by its abbreviation and its full name. A
venue the table does not know is not judged at all.

Journals and preprint servers are left out on purpose. A paper is honestly
both a preprint and a conference paper, or a conference paper and its journal
version, so a difference there establishes nothing.
"""
from __future__ import annotations

import re

#: name -> (abbreviations, full-name patterns, DBLP key prefix).
#: An abbreviation is matched in capitals and as a whole word; a full name is
#: matched in any case.
_CONFERENCES: dict[str, tuple[tuple[str, ...], tuple[str, ...], str]] = {
    "NeurIPS": (("NeurIPS", "NIPS"), (r"neural information processing systems",), "conf/nips"),
    "ICML": (("ICML",), (r"international conference on machine learning",), "conf/icml"),
    "ICLR": (("ICLR",), (r"international conference on learning representations",),
             "conf/iclr"),
    "AAAI": (("AAAI",), (r"aaai conference on artificial intelligence",), "conf/aaai"),
    "IJCAI": (("IJCAI",), (r"international joint conference on artificial intelligence",),
              "conf/ijcai"),
    "CVPR": (("CVPR",), (r"conference on computer vision and pattern recognition",),
             "conf/cvpr"),
    "ICCV": (("ICCV",), (r"international conference on computer vision",), "conf/iccv"),
    "ECCV": (("ECCV",), (r"european conference on computer vision",), "conf/eccv"),
    "ACL": (("ACL",), (r"annual meeting of the association for computational linguistics",),
            "conf/acl"),
    "EMNLP": (("EMNLP",), (r"empirical methods in natural language processing",),
              "conf/emnlp"),
    "NAACL": (("NAACL",),
              (r"north american chapter of the association for computational linguistics",),
              "conf/naacl"),
    "KDD": (("KDD",), (r"knowledge discovery (?:and|&) data mining",), "conf/kdd"),
    "WWW": (("WWW",), (r"world wide web conference", r"the web conference"), "conf/www"),
    "SIGIR": (("SIGIR",), (r"research and development in information retrieval",),
              "conf/sigir"),
    "UAI": (("UAI",), (r"uncertainty in artificial intelligence",), "conf/uai"),
    "AISTATS": (("AISTATS",), (r"artificial intelligence and statistics",), "conf/aistats"),
    "COLT": (("COLT",), (r"conference on learning theory",), "conf/colt"),
}

#: "AAAI Press" and "ACL Anthology" name who published or hosts a paper, not
#: where it appeared: IJCAI proceedings are printed by AAAI Press.
_NOT_A_PUBLISHER = r"(?!\s+(?:Press|Anthology))"

_PATTERNS: dict[str, re.Pattern[str]] = {
    name: re.compile(
        "|".join([*(rf"(?<![A-Za-z]){re.escape(a)}(?![A-Za-z]){_NOT_A_PUBLISHER}"
                    for a in abbreviations),
                  *(rf"(?i:{p})" for p in full_names)]))
    for name, (abbreviations, full_names, _key) in _CONFERENCES.items()
}
_BY_DBLP_KEY = {key: name for name, (_a, _f, key) in _CONFERENCES.items()}


def conferences_named(text: str) -> set[str]:
    """The known conferences a piece of text names; empty when none."""
    text = text or ""
    return {name for name, pattern in _PATTERNS.items() if pattern.search(text)}


def record_conferences(record: dict) -> set[str]:
    """The known conferences a catalogue record was published at.

    Read from the record's venue names and, for a Semantic Scholar record,
    from its DBLP key ("conf/icml/..."). Empty when the record names no
    conference the table knows, which includes every preprint and journal.
    """
    found: set[str] = set()
    for venue in record.get("venues") or []:
        found |= conferences_named(str(venue))
    key = "/".join(str(record.get("dblp_key") or "").split("/")[:2])
    if key in _BY_DBLP_KEY:
        found.add(_BY_DBLP_KEY[key])
    return found
