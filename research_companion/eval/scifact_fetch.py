"""Fetch SciFact and write its dev split as claim-audit benchmark cases.

SciFact (Wadden et al., 2020) pairs expert-written scientific claims with
the abstracts they cite. This turns the labelled development split into the
JSONL the claim-audit benchmark reads, one case per claim and cited abstract:

* evidence labelled SUPPORT    -> ``supported``     (type ``support``)
* evidence labelled CONTRADICT -> ``not_supported`` (type ``contradict``)
* a cited abstract with no evidence -> ``not_supported`` (type ``noinfo``):
  a passage that says nothing about a claim does not support it.

The passage is the whole abstract for every type. Only SUPPORT and
CONTRADICT cases have rationale sentences, so using them would let the
length of the passage give the label away.

The archive is trusted only if its sha256 matches the value pinned here. The
test split has no public labels and is not converted.

    python -m research_companion.eval.scifact_fetch [--dest eval/cases/scifact]
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import sys
import tarfile
import urllib.request
from collections.abc import Callable
from pathlib import Path

from research_companion.store import atomic_write_text

URL = "https://scifact.s3-us-west-2.amazonaws.com/release/latest/data.tar.gz"
#: The archive as served on 2026-12-04. The address says "latest", so a new
#: release would differ and be refused until this value is updated on purpose.
SHA256 = "11c621288d41ac144d29b13b0f8503b3820b7d6e8b1f6ff24dff335c196d76be"
CLAIMS_MEMBER = "data/claims_dev.jsonl"
CORPUS_MEMBER = "data/corpus.jsonl"
LICENCE = ("Claims and evidence annotations: CC BY 4.0. Abstracts: Semantic Scholar "
           "S2ORC, ODC-By 1.0. Source: github.com/allenai/scifact")

_TIMEOUT_SECONDS = 120
_USER_AGENT = "research-companion-eval"
_TYPES = {"SUPPORT": ("supported", "support"), "CONTRADICT": ("not_supported", "contradict")}


class ChecksumMismatch(ValueError):
    """The downloaded bytes are not the pinned archive."""


def _default_download(url: str) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": _USER_AGENT})
    with urllib.request.urlopen(request, timeout=_TIMEOUT_SECONDS) as response:  # noqa: S310
        return response.read()


def _read_jsonl(archive: tarfile.TarFile, member: str) -> list[dict]:
    try:
        handle = archive.extractfile(member)
    except KeyError:
        handle = None
    if handle is None:
        raise ValueError(f"the archive has no {member}")
    return [json.loads(line) for line in handle.read().decode("utf-8").splitlines()
            if line.strip()]


def convert(claims: list[dict], corpus: list[dict]) -> tuple[list[dict], dict]:
    """Claim-audit cases from SciFact claims, and the counts that go with them.

    A cited abstract annotated both SUPPORT and CONTRADICT, or missing from
    the corpus, is skipped and counted: it is never guessed at.
    """
    abstracts = {int(d["doc_id"]): " ".join(d.get("abstract") or []).strip() for d in corpus}
    cases: list[dict] = []
    counts = {"claims": len(claims), "cases": 0, "support": 0, "contradict": 0, "noinfo": 0,
              "skipped_mixed_labels": 0, "skipped_missing_abstract": 0}
    for claim in claims:
        evidence = claim.get("evidence") or {}
        for doc_id in claim.get("cited_doc_ids") or []:
            labels = {e.get("label") for e in evidence.get(str(doc_id), [])}
            if len(labels) > 1:
                counts["skipped_mixed_labels"] += 1
                continue
            passage = abstracts.get(int(doc_id), "")
            if not passage:
                counts["skipped_missing_abstract"] += 1
                continue
            label, kind = _TYPES[labels.pop()] if labels else ("not_supported", "noinfo")
            counts[kind] += 1
            cases.append({"claim": claim["claim"], "passage": passage, "label": label,
                          "type": kind, "scifact_claim_id": claim["id"], "doc_id": int(doc_id)})
    counts["cases"] = len(cases)
    return cases, counts


def fetch(dest_dir: Path, *, download: Callable[[str], bytes] | None = None) -> dict:
    """Download the archive, verify it, and write the dev cases with their
    source record. Nothing is written unless every step succeeds."""
    data = (download or _default_download)(URL)
    got = hashlib.sha256(data).hexdigest()
    if got != SHA256:
        raise ChecksumMismatch(f"expected sha256 {SHA256}, got {got} ({len(data)} bytes); "
                               "nothing was written")
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as archive:
        cases, counts = convert(_read_jsonl(archive, CLAIMS_MEMBER),
                                _read_jsonl(archive, CORPUS_MEMBER))
    record = {"url": URL, "sha256": got, "bytes": len(data), "split": "dev",
              "member": CLAIMS_MEMBER, "counts": counts, "licence": LICENCE}
    target = Path(dest_dir) / "claims_dev.jsonl"
    target.parent.mkdir(parents=True, exist_ok=True)
    atomic_write_text(target, "".join(json.dumps(c, ensure_ascii=False) + "\n" for c in cases))
    atomic_write_text(target.with_name(target.name + ".source.json"),
                      json.dumps(record, indent=2) + "\n")
    return record


def main(argv: list[str] | None = None, *, download: Callable[[str], bytes] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="scifact_fetch", description=__doc__.splitlines()[0])
    parser.add_argument("--dest", default="eval/cases/scifact")
    args = parser.parse_args(argv)
    try:
        record = fetch(Path(args.dest), download=download)
    except (ValueError, OSError, tarfile.TarError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    c = record["counts"]
    print(f"wrote {Path(args.dest) / 'claims_dev.jsonl'}: {c['cases']} cases from "
          f"{c['claims']} claims ({c['support']} support, {c['contradict']} contradict, "
          f"{c['noinfo']} noinfo; skipped {c['skipped_mixed_labels']} annotated both ways, "
          f"{c['skipped_missing_abstract']} with no abstract)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
