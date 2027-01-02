"""Side panels and the page behind them: a panel opened on one page does
not stay over the next, and the Citations address shows a page."""

from pathlib import Path

STATIC = Path(__file__).resolve().parent.parent / "research_companion" / "lab" / "static"


def _read(rel: str) -> str:
    return (STATIC / rel).read_text(encoding="utf-8")


def test_a_side_panel_closes_when_the_page_changes():
    """The citation panel and an agent's results stayed over the next page
    when it was reached by the address bar or the Back button."""
    panel = _read("js/components/placementPanel.js")
    assert "window.addEventListener('hashchange', () => { if (_open) _close(); });" in panel
    drawer = _read("js/components/drawer.js")
    assert "window.addEventListener('hashchange', () => { if (isOpen()) close(); });" in drawer
    # Added once, however many times the drawer is opened.
    assert drawer.count("addEventListener('hashchange'") == 1
    assert "if (!_closesOnPageChange) {" in drawer

def test_the_citations_address_shows_draft_with_the_panel_open():
    """#/citations fell through to Home: the sidebar item only opened a panel."""
    router = _read("js/router.js")
    block = router[router.index("if (route === '/citations'"):]
    block = block[:block.index("\n  }") + 4]
    assert "route = '/draft';" in block
    assert "replaceState(null, '', '#/draft')" in block
    # After the page-change listeners, which close an open panel.
    assert "setTimeout(() => window.dispatchEvent(new CustomEvent('rc:open-placement')), 0);" in block
    panel = _read("js/components/placementPanel.js")
    assert "window.addEventListener('rc:open-placement', () => { if (!_open) _openPanel(); });" in panel
