"""The Lab's look: the logo, the stage colours, the agent drawings, and the
four page faults fixed with them. These read the shipped files, so a rule
that is removed or a colour that stops being readable fails here."""

import re
from pathlib import Path

from research_companion.agents.catalog import CARDS

STATIC = Path(__file__).resolve().parent.parent / "research_companion" / "lab" / "static"


def _read(rel: str) -> str:
    return (STATIC / rel).read_text(encoding="utf-8")


def _luminance(hex_colour: str) -> float:
    parts = [int(hex_colour.lstrip("#")[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    lin = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in parts]
    return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]


def _contrast(a: str, b: str) -> float:
    hi, lo = sorted((_luminance(a), _luminance(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def _variables(block: str) -> dict[str, str]:
    return dict(re.findall(r"(--[\w-]+):\s*(#[0-9a-fA-F]{6})\s*;", block))


def _dark() -> dict[str, str]:
    css = _read("css/lab.css")
    root = css[css.index(":root {"):]
    return _variables(root[:root.index("\n}")])


def _light() -> dict[str, str]:
    css = _read("css/lab.css")
    found: dict[str, str] = {}
    for block in re.findall(r'^(?:html)?\[data-theme="light"\] \{(.*?)^\}', css, re.S | re.M):
        found.update(_variables(block))
    return found


STAGES = ("--stage-collect", "--stage-understand", "--stage-write", "--stage-check")


def test_the_logo_is_in_the_sidebar_and_links_home():
    html = _read("index.html")
    rail = html[html.index('class="nav-rail"'):html.index('class="nav-spacer"')]
    assert '<a class="nav-brand" href="#/home" aria-label="Research Companion, home">' in rail
    assert 'class="brand-mark"' in rail and 'aria-hidden="true"' in rail
    assert '<span class="nav-brand-word">Research Companion</span>' in rail
    # The browser tab shows the same mark.
    assert '<link rel="icon" type="image/svg+xml" href="data:image/svg+xml,' in html


def test_every_sidebar_page_says_which_stage_it_belongs_to():
    html = _read("index.html")
    rail = html[html.index('class="nav-rail"'):html.index("</nav>")]
    buttons = re.findall(r'<button class="nav-btn"([^>]*)>', rail)
    assert len(buttons) == 17
    stages = [re.search(r'data-stage="(\w+)"', b) for b in buttons]
    assert all(stages), "a sidebar button has no stage"
    assert {m.group(1) for m in stages} == {"home", "collect", "understand", "write", "check"}
    # A page's stage is the heading it sits under.
    parts = re.split(r'<div class="nav-group">([^<]+)</div>', rail)
    for heading, part in zip(parts[1::2], parts[2::2], strict=True):
        part = part.split('class="nav-spacer"')[0]
        found = set(re.findall(r'data-stage="(\w+)"', part))
        assert found == {heading.lower()}, (heading, found)


def test_each_stage_has_its_own_colour_in_both_themes():
    dark, light = _dark(), _light()
    for theme in (dark, light):
        values = [theme[name] for name in STAGES]
        assert len(set(values)) == 4
        # A stage colour never doubles as a result colour.
        for status in ("--color-ok", "--color-warn", "--color-fail"):
            assert theme[status] not in values


def test_stage_colours_can_be_read_on_the_page_and_the_panel():
    """They colour small marks and icons in the dark theme (3:1 is the bar
    for those) and are dark enough to be text in the light one (4.5:1)."""
    dark, light = _dark(), _light()
    for name in STAGES:
        for surface in (dark["--color-bg"], dark["--color-panel"], dark["--color-raised"]):
            assert _contrast(dark[name], surface) >= 3, (name, surface)
        for surface in (light["--color-bg"], light["--color-panel"]):
            assert _contrast(light[name], surface) >= 4.5, (name, surface)


def test_body_and_muted_text_read_at_4_5_to_1_on_every_dark_surface():
    dark = _dark()
    for name in ("--color-fg", "--color-fg-strong", "--color-muted", "--color-fg-dim"):
        for surface in ("--color-bg", "--color-panel", "--color-raised"):
            ratio = _contrast(dark[name], dark[surface])
            assert ratio >= 4.5, f"{name} on {surface} is {ratio:.2f}:1"


def test_the_next_step_card_can_be_read_in_both_themes():
    """The card is the page's inverse: light on the dark page, dark on the
    light one. Its own text and its cost badges are checked against it."""
    css = _read("css/lab.css")
    dark, light = _dark(), _light()
    rule = css[css.index("\n.home-next {\n  --next-ok"):]
    on_dark_page = _variables(rule[:rule.index("}")])
    rule = css[css.index('html[data-theme="light"] .home-next {'):]
    on_light_page = _variables(rule[:rule.index("}")])
    assert set(on_dark_page) == set(on_light_page) == {"--next-ok", "--next-info", "--next-warn"}
    for theme, badges in ((dark, on_dark_page), (light, on_light_page)):
        card = theme["--paper"]
        for colour in (theme["--paper-ink"], theme["--paper-ink-dim"], *badges.values()):
            assert _contrast(colour, card) >= 4.5, (colour, card)


def test_every_agent_in_the_catalogue_has_its_own_drawing():
    src = _read("js/agentIcons.js")
    body = src[src.index("const ICONS = {"):src.index("\n};")]
    drawn = re.findall(r"^  (\w+): '", body, re.M)
    names = [card.name for card in CARDS]
    assert sorted(drawn) == sorted(names)
    drawings = re.findall(r"^  \w+: '([^']+)',", body, re.M)
    assert len(set(drawings)) == len(names), "two agents share one drawing"
    # Fixed strings only: nothing from a paper or the server is placed in one.
    assert "${" not in body
    assert "hasOwnProperty.call(ICONS, name) ? ICONS[name] : FALLBACK" in src


def test_the_agents_page_shows_the_drawing_and_how_many_agents_a_stage_has():
    view = _read("js/views/agents.js")
    assert "import { agentIcon } from '../agentIcons.js';" in view
    assert '<span class="agent-icon" aria-hidden="true">${agentIcon(a.name)}</span>' in view
    assert "return n === 1 ? '1 agent' : n + ' agents';" in view
    assert '<span class="agents-group-count">${escapeHtml(_countLabel(group.agents.length))}</span>' in view




def test_the_page_is_not_blank_while_the_lab_starts():
    html = _read("index.html")
    assert '<main id="view"><p class="view-opening" role="status">Opening the Lab…</p></main>' in html
    # The router empties the page before it shows one, so the line goes away.
    assert "if (_viewEl) _viewEl.innerHTML = '';" in _read("js/router.js")


def test_the_paper_page_says_what_a_project_does_before_one_exists():
    view = _read("js/views/paper.js")
    steps = view[view.index("const EMPTY_STEPS = ["):]
    steps = steps[:steps.index("];")]
    assert re.findall(r"name: '([^']+)'", steps) == [
        "Idea", "Tables and figures", "Outline", "Write", "Check", "Paper"]
    assert "drawn by code, not by a model" in steps
    assert "No paper project yet. Type a working title above and choose New paper." in view
    assert "${e(s.name)}" in view and "${e(s.what)}" in view


def test_the_sidebar_still_fits_and_collapses_with_the_logo_in_it():
    css = _read("css/lab.css")
    identity = css[css.index("Identity (0.9.2)"):]
    # Lower buttons make room for the logo row; stage names give way on a short window.
    assert ".nav-btn { --stage: var(--stage-home); height: 32px;" in identity
    assert "@media (max-height: 800px) {\n  .nav-btn { height: 30px; }\n}" in identity.replace("\r\n", "\n")
    assert "@media (max-height: 720px) {\n  .nav-group {\n    display: block;" in identity.replace("\r\n", "\n")
    # One narrow-window block for the whole file; the logo loses its name there.
    assert css.count("@media (max-width: 640px)") == 1
    mobile = css[css.index("@media (max-width: 640px)"):]
    assert ".nav-rail .nav-brand-word { display: none; }" in mobile
    assert ".nav-rail > .nav-group::before," in mobile
