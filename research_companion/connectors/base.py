"""Connector protocol + shared helpers for domain connectors.

A connector resolves references, searches for prior art, and fetches OA full
text against one scholarly source. Network lives in injectable `_*` functions
on each concrete connector; this module holds only shared, pure-ish helpers.
"""
from __future__ import annotations

import time as _time
from collections.abc import Callable
from typing import Protocol, runtime_checkable

from research_companion.discover import DiscoveredPaper
from research_companion.refcheck.validate import Reference

USER_AGENT = "research-companion/0.1 (https://github.com/LaraibOSS/Research-Companion)"

# A record dict: {title, authors, year, doi, arxiv_id, pmid, pmcid}.
Record = dict


@runtime_checkable
class Connector(Protocol):
    name: str
    def resolve(self, ref: Reference) -> Record | None: ...
    def search(self, query: str, *, limit: int) -> list[DiscoveredPaper]: ...
    def fetch_fulltext(self, ident: str) -> str | None: ...


def record_failure(connector: str, exc: BaseException) -> None:
    """Tell the reference lookup that this connector could not be consulted.

    A connector returns an empty result when the network fails, so a caller
    that only wants papers is never broken by an outage. The reference
    checker needs the difference: "nothing found" from a catalogue that was
    never reached is not a finding. Outside a lookup this does nothing.
    """
    from research_companion.refcheck.retrieval import _record_transport_failure

    _record_transport_failure(connector, exc)


class RateLimiter:
    """Minimal in-process spacing so we respect NCBI's 3 req/s etiquette.

    clock/sleep are injectable so tests never actually sleep.
    """

    def __init__(self, min_interval_s: float, *,
                 clock: Callable[[], float] = _time.monotonic,
                 sleep: Callable[[float], None] = _time.sleep) -> None:
        self._min = min_interval_s
        self._clock = clock
        self._sleep = sleep
        self._last: float | None = None

    def wait(self) -> None:
        now = self._clock()
        if self._last is not None:
            delta = now - self._last
            if delta < self._min:
                self._sleep(self._min - delta)
        self._last = self._clock()
