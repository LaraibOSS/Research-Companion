"""Turn bibliography text into Reference objects.

Deterministic, best-effort parsing: pull out DOI / arXiv id / year with regexes
and treat the remaining text as the title. No LLM, no network.
"""
from __future__ import annotations

import re

from research_companion.refcheck.validate import Reference

_DOI_RE = re.compile(r"10\.\d{4,9}/[^\s,;]+", re.IGNORECASE)
_ARXIV_RE = re.compile(r"\b(\d{4}\.\d{4,5})(?:v\d+)?\b")
_YEAR_RE = re.compile(r"\b(19\d{2}|20\d{2})\b")
_PMID_RE = re.compile(r"\bPMID:?\s*(\d{4,9})\b", re.IGNORECASE)
_PMCID_RE = re.compile(r"\b(PMC\d{4,9})\b", re.IGNORECASE)

# Tokens to strip out before treating what remains as the title.
_ARXIV_TOKEN_RE = re.compile(r"arxiv:\s*\d{4}\.\d{4,5}(?:v\d+)?", re.IGNORECASE)
_DOI_TOKEN_RE = re.compile(r"(?:doi:\s*)?10\.\d{4,9}/[^\s,;]+", re.IGNORECASE)
_YEAR_TOKEN_RE = re.compile(r"\(?\b(?:19\d{2}|20\d{2})\b\)?")
_PMID_TOKEN_RE = re.compile(r"\bPMID:?\s*\d{4,9}\b", re.IGNORECASE)
_PMCID_TOKEN_RE = re.compile(r"\bPMC\d{4,9}\b", re.IGNORECASE)


def extract_doi(raw: str) -> str | None:
    m = _DOI_RE.search(raw)
    return m.group(0).rstrip(".") if m else None


def extract_arxiv_id(raw: str) -> str | None:
    m = _ARXIV_RE.search(raw)
    return m.group(1) if m else None


def extract_year(raw: str) -> int | None:
    m = _YEAR_RE.search(raw)
    return int(m.group(1)) if m else None


def extract_pmid(raw: str) -> str | None:
    m = _PMID_RE.search(raw)
    return m.group(1) if m else None


def extract_pmcid(raw: str) -> str | None:
    m = _PMCID_RE.search(raw)
    return m.group(1).upper() if m else None


def _title_from(raw: str) -> str:
    """Best-effort title: the text left after removing identifiers and the year."""
    text = _ARXIV_TOKEN_RE.sub("", raw)
    text = _DOI_TOKEN_RE.sub("", text)
    text = _YEAR_TOKEN_RE.sub("", text)
    text = _PMID_TOKEN_RE.sub("", text)
    text = _PMCID_TOKEN_RE.sub("", text)
    # Collapse leftover punctuation/whitespace runs and trim stray separators.
    text = re.sub(r"\s+", " ", text)
    return text.strip(" .,;-").strip()


#: A plain capitalised word — the shape of a surname in an author list.
_NAMEY_RE = re.compile(r"^[A-Z][a-z]+$")

#: Where one part of an entry ends and the next begins: a full stop after a
#: lowercase letter, digit or bracket; after a word ending in two capitals
#: ("XAI.", "3D."), which an initial ("J.") is not. A "?" does not end a
#: part: it is as often in the middle of a title as at its end.
_SEGMENT_END_RE = re.compile(r"(?<=[a-z0-9\)])\.+\s+|(?<=[A-Z0-9][A-Z])\.+\s+")

#: Words that join the names in an author list.
_NAME_JOINERS = frozenset({"and", "et", "al", "al."})

#: Volume/page/year debris that marks a segment as a venue line, not a title.
_VENUE_DEBRIS_RE = re.compile(r"\d{4}|\d+\(\d+\)|:\d+")

#: What only an author list has: "et al", or a bare initial ("P.", "R.-J.").
_AUTHOR_MARK_RE = re.compile(r"\bet\s+al\b|(?:^|\s)[A-Z]\.(?:-[A-Z]\.)?(?=\s|$)")


#: One author written surname first: "Alon, U.", "Van Durme, B.", "Ba, J. L.",
#: "Sohn, J.-Y.".
_SURNAME_FIRST = (r"(?:[^\W\d_][\w'’\-]*\s+){0,2}[^\W\d_][\w'’\-]*,\s+"
                  r"[^\W\d_]\.(?:[ \-]?[^\W\d_]\.){0,3}")

#: A whole author list written that way, at the start of an entry. It ends in
#: an initial, and an initial's full stop does not end a part of an entry, so
#: the title that follows stays glued to the names.
_SURNAME_FIRST_RUN_RE = re.compile(
    rf"^\s*{_SURNAME_FIRST}(?:(?:,\s+(?:(?:and|&)\s+)?|\s+(?:and|&)\s+){_SURNAME_FIRST})*"
    r"(?:,?\s+et\s+al\.?)?\s+(?=\S)")


#: A part of an entry that is a link or a preprint line, never a title.
_LINK_PART_RE = re.compile(r"^(?:url\b|doi\b|arxiv\s+preprint\b)|https?:\s?//|\bwww\.", re.IGNORECASE)

#: A year left on the end of a title by "Title, 2014. URL ...".
_YEAR_TAIL_RE = re.compile(r",\s*(?:19|20)\d{2}[a-z]?$")


def probable_title(raw: str) -> str:
    """The title inside a freeform bibliography entry, for catalogue lookup.

    Entries read from a paper's own bibliography are "Authors. Title. Venue,
    Year." Searching a catalogue with the whole line finds nothing -- on a real
    40-reference paper this alone accounted for 18 well-known papers (ResNet,
    LSTM, ...) coming back "not found".

    Segments are scored, not positioned: a title is mostly lowercase words
    after the first, while an author list is capitalised name-shaped tokens and
    a venue line carries volume/page/year debris. Falls back to the whole
    string when there is nothing to split, so a bare title still works.
    """
    raw = (raw or "").strip()
    # "Alon, U. and Yahav, E. On the bottleneck of ... implications. arXiv
    # preprint ..., 2020." The names end in an initial, so names and title
    # were one part; it scored as an author list and the venue was picked.
    # On 16 real papers this left 96 of 858 entries with a venue for a title.
    authors = _SURNAME_FIRST_RUN_RE.match(raw)
    rest = raw[authors.end():] if authors else raw
    # A list that is cut short, or is all there is, leaves no title to find.
    if authors and (len(rest.strip()) < 10 or re.match(r"(?:and|&|et\s+al)\b", rest)):
        authors, rest = None, raw
    segments = [s.strip() for s in _SEGMENT_END_RE.split(rest)
                if len(s.strip()) >= 10]
    if len(segments) < 2:
        if not authors:
            return raw
        # What is left is the title, with or without a short year or venue.
        return (segments[0] if segments else rest).strip().rstrip(".").strip()

    def score(index: int, segment: str) -> float:
        words = segment.split()
        if len(words) < 2:
            return -99.0
        tail = words[1:]
        # "and" joins names as often as it joins title words, so it says
        # nothing about which of the two a segment is.
        lower_ratio = sum(1 for w in tail if w[:1].islower()
                          and w.strip(",;") not in _NAME_JOINERS) / len(tail)
        namey_ratio = sum(1 for w in words if _NAMEY_RE.match(w.strip(",;"))) / len(words)
        debris = 1.0 if _VENUE_DEBRIS_RE.search(segment) else 0.0
        # A title in title case is all capitalised words, exactly like a list
        # of names. What a list of names has and a title does not is a comma
        # after every second or third word.
        listy = min(1.0, 2.0 * segment.count(",") / len(words))
        # With nothing else to go on, names come first: when the opening
        # segment has no lowercase word it is the authors, not the title.
        # Not when the names were already found and taken off the front.
        opening_names = 0.5 if index == 0 and lower_ratio == 0 and not authors else 0.0
        # "P. Clark et al" has one name-shaped word in four, so it scored the
        # same as a title in title case and, being first, won the tie.
        author_marks = 1.0 if _AUTHOR_MARK_RE.search(segment) else 0.0
        # "Title, 2014. URL https://..." The year counted against the title
        # as venue debris, and the link, being all lowercase, was picked.
        link = 2.0 if _LINK_PART_RE.search(segment) else 0.0
        return (lower_ratio - namey_ratio - debris - listy - opening_names
                - author_marks - link)

    scored = [(score(i, s), -i, s) for i, s in enumerate(segments)]
    return _YEAR_TAIL_RE.sub("", _without_venue_tail(max(scored)[2]))


#: A title that ends in "?" and is followed, in the same segment, by a short
#: venue-and-year tail ("... Your Sentence? ACL , 2019.").
_QUESTION_TAIL_RE = re.compile(r"^(.+\?)\s+(\S.*)$", re.DOTALL)


def _without_venue_tail(segment: str) -> str:
    """Drop a venue line that a "?" left attached to the title.

    A "?" cannot end a segment, because it is as often mid-title ("... Question
    Answering? Try ARC"). So only a short tail carrying a year or page debris
    is cut; a tail of plain words is part of the title and stays.
    """
    m = _QUESTION_TAIL_RE.match(segment)
    if not m:
        return segment
    tail = m.group(2)
    if len(tail.split()) <= 6 and _VENUE_DEBRIS_RE.search(tail):
        return m.group(1)
    return segment


def cited_title(ref: Reference) -> str:
    """The title to search a catalogue with and to compare a record against.

    A reference read from a bibliography line has no title of its own: its
    ``title`` is the line with the identifiers removed, and the title inside
    it has to be guessed (``probable_title``). A reference built from separate
    fields (BibTeX, an API call) already has its title, and guessing again
    from the line can throw it away: a title in title case scores like a list
    of names, and the search then goes out with the authors.

    So the guess is made only when ``title`` is the line itself, or what
    parsing the line would have produced. Any other title was supplied, and
    is used as it is.
    """
    title = (ref.title or "").strip()
    raw = (ref.raw or "").strip()
    if title and (not raw or title not in (raw, _title_from(raw))):
        return title
    return probable_title(raw or title)


def parse_reference_string(raw: str) -> Reference:
    """Parse one freeform bibliography entry into a Reference (best-effort)."""
    return Reference(
        title=_title_from(raw),
        year=extract_year(raw),
        doi=extract_doi(raw),
        arxiv_id=extract_arxiv_id(raw),
        pmid=extract_pmid(raw),
        pmcid=extract_pmcid(raw),
        raw=raw,
    )


#: Leading decoration a heading may carry. The default parser emits MARKDOWN,
#: so a real paper's bibliography heading arrives as "## References", not
#: "References" — matching only the bare word finds no bibliography at all on
#: the most common input this code will ever see.
_HEADING_DECOR = r"(?:[#]{1,6}\s*)?(?:[*_]{1,2}\s*)?(?:\d+\.?\s*)?"

#: Headings that start a bibliography. Matched on a line of their own so a
#: sentence mentioning "references" mid-paragraph never triggers a split.
_BIB_HEADING_RE = re.compile(
    r"^\s*" + _HEADING_DECOR +
    r"(references|bibliography|works\s+cited|literature\s+cited)"
    r"\s*[*_]{0,2}\s*:?\s*$",
    re.IGNORECASE,
)

#: Headings that END the bibliography. Appendices routinely follow it, but so
#: does anything else ("## Attention Visualizations" in a real paper), so in
#: Markdown output ANY subsequent heading closes the section. Plain-text output
#: has no heading markers, hence the word list as well.
_POST_BIB_HEADING_RE = re.compile(
    r"^\s*(?:"
    r"[#]{1,6}\s+\S"                       # any Markdown heading
    r"|" + _HEADING_DECOR + r"(?:[A-Z]\.?\s*)?"
    r"(?:appendix|appendices|supplementary|supplemental)\b"
    r").*$",
    re.IGNORECASE,
)

#: A table or figure caption, or a Markdown table row. A bibliography never
#: holds one, so the first one after it is where the appendix starts even
#: when the appendix has no heading of its own.
_FLOAT_START_RE = re.compile(
    r"^\s*(?:(?:table|figure|fig\.?)\s+\d+\s*[:.]|\|.*\|\s*$)", re.IGNORECASE)

#: After this many text lines in a row with no publication year, the
#: bibliography is over. An entry's author list can wrap over many lines, so
#: the bound is generous; real appendices run for hundreds.
_MAX_LINES_WITHOUT_YEAR = 30

#: A line seen this often in one bibliography is a running header (the
#: paper's own title at the top of each page), not part of any entry.
_RUNNING_HEADER_REPEATS = 3

#: A line that ends "<authors>. 2024." -- the opening of a year-first entry.
_YEAR_FIRST_OPENING_RE = re.compile(r"\.\s+(?:19|20)\d{2}[a-z]?\.$")

#: A numbered entry marker: "[12]", "(12)" or "12." at the start of a line,
#: optionally behind a Markdown list bullet ("- [1] ..." from the parser).
_ENTRY_MARKER_RE = re.compile(
    r"^\s*(?:[-*•]\s+)?(?:\[\d{1,3}\]|\(\d{1,3}\)|\d{1,3}\.)\s+")

#: A labelled entry marker: "[Vas17]", "[VSP+17]", "[Devlin2019]" (alpha and
#: author-year BibTeX styles). Must contain a letter, so "[12]" stays numeric.
_LABEL_MARKER_RE = re.compile(
    r"^\s*(?:[-*•]\s+)?\[(?=[^\]]*[A-Za-z])[A-Za-z0-9+\-.:]{2,20}\]\s+")

#: A bare list bullet. Only treated as an entry marker when several lines carry
#: one, since a single dash is as likely to be a wrapped hyphenation.
_BULLET_MARKER_RE = re.compile(r"^\s*[-*•]\s+(?=\S)")

_ENTRY_YEAR_RE = re.compile(r"(?<!\d)(?:19|20)\d{2}[a-z]?(?!\d)")

#: How an author-year entry opens: "Vaswani, A.", "A. Vaswani", "Vaswani A."
#: or "Vaswani et al". Used only to tell a new entry from a wrapped tail.
_AUTHOR_START_RE = re.compile(
    r"^\s*(?:[A-ZÀ-Þ][\w'’\-]+,\s"              # Surname, ...
    r"|(?:[A-Z]\.\s?){1,3}[A-ZÀ-Þ][\w'’\-]+"     # A. B. Surname
    r"|[A-ZÀ-Þ][\w'’\-]+\s+(?:[A-Z]\.|et\s+al)"  # Surname A. / Surname et al
    r")")

#: A page number or running-header artifact left in the extracted text: a line
#: that is nothing but digits (optionally "Page 7" / "- 7 -").
_PAGE_ARTIFACT_RE = re.compile(r"^\s*(?:page\s+)?[-–—\s]*\d{1,4}[-–—\s]*\s*$",
                               re.IGNORECASE)

#: Below this an "entry" is a stray fragment (a page number, a running header)
#: rather than a bibliography line worth looking up.
MIN_ENTRY_CHARS = 25


def bibliography_section(text: str) -> str:
    """The bibliography portion of a paper's plain text, or "" if not found.

    Takes the LAST matching heading: papers cite the word "References" in prose
    and some include a per-section reference list, and the real bibliography is
    the final one. Stops at an appendix heading so appendix prose is not parsed
    as citations.
    """
    lines = (text or "").splitlines()
    start = None
    for i, line in enumerate(lines):
        if _BIB_HEADING_RE.match(line):
            start = i + 1
    if start is None:
        return ""
    end = len(lines)
    for j in range(start, len(lines)):
        if _POST_BIB_HEADING_RE.match(lines[j]) or _FLOAT_START_RE.match(lines[j]):
            end = j
            break
    body = _without_running_headers(lines[start:end])
    return "\n".join(_without_unheaded_appendix(body)).strip()


def _without_running_headers(lines: list[str]) -> list[str]:
    """Drop a line that repeats down the bibliography: a page's running header."""
    seen: dict[str, int] = {}
    for ln in lines:
        key = ln.strip()
        if len(key) >= 15:
            seen[key] = seen.get(key, 0) + 1
    headers = {k for k, n in seen.items() if n >= _RUNNING_HEADER_REPEATS}
    return [ln for ln in lines if ln.strip() not in headers] if headers else lines


def _without_unheaded_appendix(lines: list[str]) -> list[str]:
    """Cut what follows the bibliography when no heading marks where it ends.

    Text read from a PDF often has no headings at all, so an appendix runs on
    after the last reference and every line of it was parsed as a citation:
    one real paper with about 60 references produced 812 "references". Every
    entry carries a year, so a long run of lines with none is where the
    bibliography stopped. The cut is made after the last entry that had one.
    Nothing is cut until a few years have been seen, so a list with no years
    at all is left whole.
    """
    years_seen, last_year_at, since = 0, -1, 0
    for i, ln in enumerate(lines):
        if not ln.strip() or _PAGE_ARTIFACT_RE.match(ln):
            continue
        if _ENTRY_YEAR_RE.search(ln):
            years_seen, last_year_at, since = years_seen + 1, i, 0
            continue
        since += 1
        if years_seen >= 3 and since > _MAX_LINES_WITHOUT_YEAR:
            break
    else:
        return lines
    # Keep the rest of the entry the last year sits in: up to the line that
    # closes it, looking only a few lines ahead.
    end = last_year_at + 1
    last = lines[last_year_at].rstrip()
    # "Authors. 2024." is how a year-first entry opens: its title is still to come.
    if not last.endswith((".", ")", "]")) or _YEAR_FIRST_OPENING_RE.search(last):
        ahead = [k for k in range(last_year_at + 1, len(lines)) if lines[k].strip()][:4]
        for k in ahead:
            end = k + 1
            if lines[k].rstrip().endswith((".", ")", "]")):
                break
        else:
            end = last_year_at + 1
    return lines[:end]


def _is_double_spaced(section: str) -> bool:
    """True when a blank line follows nearly every line of the bibliography.

    Some PDF readers put a blank line after each physical line. Read as "one
    entry per paragraph", that makes every wrapped line its own reference.
    """
    paragraphs = [p for p in re.split(r"\n\s*\n", section) if p.strip()]
    if len(paragraphs) < 6:
        return False
    single = sum(1 for p in paragraphs if len([ln for ln in p.splitlines() if ln.strip()]) == 1)
    return single / len(paragraphs) >= 0.8


def _split_on_marker(lines: list[str], marker: re.Pattern) -> list[str]:
    """Entries delimited by *marker*; unmarked lines continue the entry above."""
    blocks, current = [], []
    for ln in lines:
        if marker.match(ln):
            if current:
                blocks.append(" ".join(current))
            current = [marker.sub("", ln).strip()]
        elif _PAGE_ARTIFACT_RE.match(ln):
            blocks.append(ln.strip())          # short: lands in `unparsed`
        elif current:
            current.append(ln.strip())
        else:
            blocks.append(ln.strip())
    if current:
        blocks.append(" ".join(current))
    return blocks


#: Words that sit inside a surname in lower case: "Leandro von Werra".
_NAME_PARTICLE = r"(?:de|del|der|den|di|da|dos|van|von|la|le|bin|ibn|al|el|ter|ten)"

#: One author written in full, given name first: "Joshua Ainslie",
#: "Nicholas D Lane", "Michiel de Jong", "Se-Young Yun".
_FULL_NAME = (rf"[A-ZÀ-Þ][\w'’\-]*\.?"
              rf"(?:\s+(?:{_NAME_PARTICLE}\s+)*[A-ZÀ-Þ][\w'’\-]*\.?){{1,3}}")

#: A line that opens with two such authors: "Sangmin Bae, Jongwoo Ko, ...".
_FULL_NAME_LIST_RE = re.compile(
    rf"^\s*{_FULL_NAME}(?:,\s+(?:and\s+)?|\s+and\s+){_FULL_NAME}(?=[,.\s]|$)")

#: A line that opens with one such author and then a title: "Tri Dao. Flash...".
#: Trusted only in a list already seen to write its authors this way, because
#: "Morgan Kaufmann. San Francisco" has the same shape.
_FULL_NAME_SOLO_RE = re.compile(rf"^\s*{_FULL_NAME}\.\s+[A-ZÀ-Þ0-9]")

#: This many lines opening with two full names mark a list as written that way.
MIN_FULL_NAME_LINES = 3

#: A line that starts in lower case and is not a surname particle
#: ("van der Maaten, L."): "emnlp-main.362. URL https://...". No entry opens
#: so; it is the rest of the entry above, whatever year it carries.
_LOWER_TAIL_RE = re.compile(rf"^\s*(?!(?:{_NAME_PARTICLE}\s+)+[A-ZÀ-Þ])[a-zß-ÿ]")


def _split_unnumbered_block(block: str) -> list[str]:
    """Split one blank-line-delimited block that has no numeric markers.

    A bibliography with no "[1]" markers and no blank lines between entries
    (APA one-per-line, bulleted lists, "[Vas17]" labels) used to come back as
    ONE reference with nothing unparsed: a single lookup, reported as full
    coverage of a list that was never split. That is the worst failure this
    module can have, so each layout is recognised here.

    Order: labelled markers, then bullets, then a year-anchored pass. The last
    one treats a line as the end of an entry once the entry so far contains a
    publication year and the line ends a sentence. Pieces with no year in them
    are merged back into the entry above, so a wrapped tail such as
    "In NeurIPS, pp. 5998-6008." never becomes a reference of its own.
    """
    lines = [ln for ln in block.splitlines() if ln.strip()]
    if len(lines) <= 1:
        return [" ".join(block.split())]

    if sum(1 for ln in lines if _LABEL_MARKER_RE.match(ln)) >= 2:
        return _split_on_marker(lines, _LABEL_MARKER_RE)
    if sum(1 for ln in lines if _BULLET_MARKER_RE.match(ln)) >= 2:
        return _split_on_marker(lines, _BULLET_MARKER_RE)

    # Authors written in full ("Joshua Ainslie, James Lee-Thorp, ...") open an
    # entry too. Without this, such a line after a closed entry read as that
    # entry's wrapped tail, and 89 of 106 entries of one real list came out
    # as two references glued together.
    full_names = sum(1 for ln in lines if _FULL_NAME_LIST_RE.match(ln)) >= MIN_FULL_NAME_LINES

    def opens_entry(ln: str) -> bool:
        return bool(_AUTHOR_START_RE.match(ln) or (full_names and (
            _FULL_NAME_LIST_RE.match(ln) or _FULL_NAME_SOLO_RE.match(ln))))

    pieces, current = [], []
    for ln in lines:
        if _PAGE_ARTIFACT_RE.match(ln):
            pieces.append(ln.strip())
            continue
        if (not current and pieces and not _PAGE_ARTIFACT_RE.match(pieces[-1])
                and (_LOWER_TAIL_RE.match(ln)
                     or (not _ENTRY_YEAR_RE.search(ln) and not opens_entry(ln)))):
            # The entry above already closed, and this line neither carries a
            # year nor opens with an author: it is that entry's wrapped tail
            # ("In Advances in ..., pp. 5998-6008."), not the start of the next.
            # A line that starts in lower case is a tail even with a year in
            # it: a DOI or a link broken across the line carries one.
            pieces[-1] = f"{pieces[-1]} {ln.strip()}"
            continue
        current.append(ln.strip())
        joined = " ".join(current)
        if _ENTRY_YEAR_RE.search(joined) and joined.rstrip().endswith((".", ")", "]")):
            pieces.append(joined)
            current = []
    if current:
        pieces.append(" ".join(current))

    merged: list[str] = []
    for piece in pieces:
        if (merged and not _PAGE_ARTIFACT_RE.match(piece)
                and not _ENTRY_YEAR_RE.search(piece)
                and not _PAGE_ARTIFACT_RE.match(merged[-1])):
            merged[-1] = f"{merged[-1]} {piece}"
        else:
            merged.append(piece)
    return merged


#: The mark a PDF leaves where a word was hyphenated across a line
#: ("mod\ufffeels", or "mod\ufffe els" once the lines are joined). The word
#: is one word, so the mark and the gap go, rather than becoming a space.
_BROKEN_WORD_RE = re.compile("(?<=\\w)[\u00ad\ufffe\uffff]\\s*(?=\\w)")
_BREAK_MARK_RE = re.compile("[\u00ad\ufffe\uffff]")


#: This many bare numbers in a row, each one more than the last, are the
#: line numbers a review copy prints in its margin.
MIN_LINE_NUMBER_RUN = 3


def _without_line_numbers(lines: list[str]) -> list[str]:
    """Drop the margin line numbers of a review copy ("843", "844", "845", ...).

    A lone number between entries may be a page number that swallowed part of
    an entry, so it stays and is counted as not read. A run that counts up by
    one is the margin of a line-numbered submission and holds no reference:
    on a real draft 55 such lines were reported as 55 entries not read, next
    to 34 that were.
    """
    numbered = [(i, int(ln)) for i, ln in enumerate(lines) if re.fullmatch(r"\s*\d{1,5}\s*", ln)]
    drop: set[int] = set()
    run: list[int] = []
    for k, (i, n) in enumerate(numbered):
        between = lines[numbered[k - 1][0] + 1:i] if k else []
        if run and n == numbered[k - 1][1] + 1 and not any(b.strip() for b in between):
            run.append(i)
        else:
            if len(run) >= MIN_LINE_NUMBER_RUN:
                drop.update(run)
            run = [i]
    if len(run) >= MIN_LINE_NUMBER_RUN:
        drop.update(run)
    return [ln for i, ln in enumerate(lines) if i not in drop]


#: A list is numbered when its first entry is, or when at least this many
#: lines carry a number.
_MIN_NUMBERED_LINES = 3


def _is_numbered(lines: list[str]) -> bool:
    """Whether the entries of this list are numbered ("[1] ...", "1. ...").

    One numbered line is not a numbered list. Text read from a PDF can leave
    a stray "2." in front of one entry of an unnumbered list; taken as the
    layout, it made that entry the first and everything above it vanished:
    one real list of 28 entries was read as 1, with nothing reported unread.
    """
    marked = [bool(_ENTRY_MARKER_RE.match(ln)) for ln in lines
              if ln.strip() and not _PAGE_ARTIFACT_RE.match(ln)]
    return bool(marked) and (marked[0] or sum(marked) >= _MIN_NUMBERED_LINES)


def split_reference_entries(section: str) -> tuple[list[str], list[str]]:
    """Split a bibliography into entries.

    Returns ``(entries, unparsed)``. Anything too short or too fragmentary to
    be a reference is returned in ``unparsed`` rather than dropped -- a checker
    that silently discards half a bibliography reports a clean result over
    references it never looked at.

    Two layouts are handled: numbered entries ("[1] ...", "1. ..."), and
    blank-line-separated blocks. Numbered wins when present, because wrapped
    lines within one entry must not become separate references.
    """
    section = (section or "").strip()
    if not section:
        return [], []

    lines = _without_line_numbers(section.splitlines())
    section = "\n".join(lines)
    if _is_numbered(lines):
        blocks, current, strays, before = [], [], [], []
        for ln in lines:
            if _ENTRY_MARKER_RE.match(ln):
                if current:
                    blocks.append(" ".join(current))
                current = [_ENTRY_MARKER_RE.sub("", ln).strip()]
            elif _PAGE_ARTIFACT_RE.match(ln):
                # A bare page number between entries is not a continuation.
                # Gluing it onto the previous citation corrupts that title AND
                # hides it from the unparsed count, so coverage looks complete.
                strays.append(ln.strip())
            elif current:
                current.append(ln.strip())
            else:
                # Before the first number. Dropped, these lines were entries
                # that no count ever mentioned.
                before.append(ln)
        if current:
            blocks.append(" ".join(current))
        blocks.extend(strays)
        for para in re.split(r"\n\s*\n", "\n".join(before)):
            blocks.extend(_split_unnumbered_block(para))
    elif _is_double_spaced(section):
        # Blank lines here separate physical lines, not entries.
        blocks = _split_unnumbered_block(
            "\n".join(ln for ln in lines if ln.strip()))
    else:
        blocks = []
        for para in re.split(r"\n\s*\n", section):
            blocks.extend(_split_unnumbered_block(para))

    entries, unparsed = [], []
    for b in blocks:
        b = " ".join(b.split())
        # Left in, the title goes to the catalogues as "Deep equilibrium
        # mod\ufffeels" and a real paper comes back not found: 225 of 858
        # entries in 16 real papers carried one.
        b = _BREAK_MARK_RE.sub("", _BROKEN_WORD_RE.sub("", b))
        if not b:
            continue
        (entries if len(b) >= MIN_ENTRY_CHARS else unparsed).append(b)
    return entries, unparsed


def references_from_text(text: str) -> tuple[list[Reference], list[str]]:
    """References parsed straight from a paper's text, with no model call.

    ``references_from_extraction`` needs an LLM build first. This path is
    deterministic and free, so a bibliography can be verified without paying to
    extract the whole paper.

    Returns ``(references, unparsed)``. Report the ``unparsed`` count -- it is
    the honest measure of how much of the bibliography was actually covered.
    """
    entries, unparsed = split_reference_entries(bibliography_section(text))
    return [parse_reference_string(e) for e in entries], unparsed


#: Fewer entries than this under a "References" heading is more likely a
#: stray match than a bibliography.
MIN_BIBLIOGRAPHY_ENTRIES = 3


def references_for_paper(text: str | None,
                         extraction: dict | None) -> tuple[list[Reference], list[str], str]:
    """The references to check for a paper, and where they came from.

    Returns ``(references, unparsed, source)``. ``source`` is "bibliography"
    when they were read from the paper's own reference list, "summary" when
    that list could not be read and the works named in the model's summary of
    the paper were used instead, and "none" when there is neither.

    The bibliography comes first. The summary names the handful of works the
    paper discusses most ("Geiping et al. 2025"), not its reference list: on a
    real draft with 19 references it held 9, none with a title, and 6 of them
    were then reported as not found in any catalogue.
    """
    refs, unparsed = references_from_text(text or "")
    if len(refs) >= MIN_BIBLIOGRAPHY_ENTRIES:
        return refs, unparsed, "bibliography"
    from_summary = references_from_extraction(extraction or {})
    if from_summary:
        return from_summary, [], "summary"
    if refs:
        return refs, unparsed, "bibliography"
    return [], unparsed, "none"


def references_from_extraction(extraction: dict) -> list[Reference]:
    """Build References from a research-companion extraction's `related_work` strings."""
    return [
        parse_reference_string(entry)
        for entry in extraction.get("related_work", [])
        if entry and entry.strip()
    ]
