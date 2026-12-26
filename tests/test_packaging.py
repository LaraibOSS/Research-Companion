"""tests/test_packaging.py — Static assertions that pyproject.toml package-data
globs cover every file that currently exists under research_companion/lab/static.

This test does NOT build a wheel; it purely verifies the glob patterns declared
in [tool.setuptools.package-data] are sufficient to match all static assets
that live in the tree today.  It guards against future additions slipping
through without a corresponding glob update.
"""
from __future__ import annotations

import fnmatch
from pathlib import Path

import pytest

# ---------------------------------------------------------------------------
# Repo / package root
# ---------------------------------------------------------------------------

REPO_ROOT = Path(__file__).parent.parent
PYPROJECT = REPO_ROOT / "pyproject.toml"
PACKAGE_ROOT = REPO_ROOT / "research_companion"
STATIC_DIR = PACKAGE_ROOT / "lab" / "static"


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _load_pyproject() -> dict:
    """Load pyproject.toml using tomllib (Python 3.11+) or tomli fallback."""
    try:
        import tomllib as _tl
    except ImportError:
        try:
            import tomli as _tl  # type: ignore[no-redef]
        except ImportError:
            pytest.skip("tomllib/tomli not available — skip packaging test")
            return {}  # unreachable but keeps type checker happy
    with open(PYPROJECT, "rb") as f:
        return _tl.load(f)


def _get_package_data_globs() -> list[str]:
    """Return the glob patterns declared for research_companion in pyproject.toml."""
    data = _load_pyproject()
    pkg_data = data.get("tool", {}).get("setuptools", {}).get("package-data", {})
    return pkg_data.get("research_companion", [])


def _walk_static_files() -> list[str]:
    """Return all non-hidden files under lab/static as paths relative to PACKAGE_ROOT."""
    result = []
    for p in STATIC_DIR.rglob("*"):
        if p.is_file() and not p.name.startswith("."):
            rel = p.relative_to(PACKAGE_ROOT).as_posix()
            result.append(rel)
    return result


def _any_glob_matches(path: str, globs: list[str]) -> bool:
    """Return True if *any* glob in `globs` matches `path` (fnmatch semantics)."""
    for pat in globs:
        # Support both flat and nested patterns
        if fnmatch.fnmatch(path, pat):
            return True
        # fnmatch doesn't handle ** — expand: treat ** as matching any sub-path
        # by converting "lab/static/js/**/*.js" -> multiple checks
        if "**" in pat:
            # Normalise: split on **
            parts = pat.split("**")
            # Build a regex-like check: prefix must match start, suffix must match end
            prefix = parts[0]
            suffix = parts[-1].lstrip("/")
            if path.startswith(prefix):
                remainder = path[len(prefix):]
                if not suffix or remainder.endswith(suffix) or fnmatch.fnmatch(remainder, f"*{suffix}"):
                    return True
    return False


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

def test_pyproject_has_server_extra():
    """pyproject.toml must declare a 'server' extra with fastapi + uvicorn."""
    data = _load_pyproject()
    extras = data.get("project", {}).get("optional-dependencies", {})
    assert "server" in extras, "Missing [server] extra in pyproject.toml"
    server_deps = extras["server"]
    assert any("fastapi" in d for d in server_deps), "server extra must include fastapi"
    assert any("uvicorn" in d for d in server_deps), "server extra must include uvicorn"


def test_pyproject_version_is_the_one_being_released():
    """pyproject.toml version must be 0.9.0. Changed on purpose with each
    release; the old name of this test still said 0.7.1."""
    data = _load_pyproject()
    assert data["project"]["version"] == "0.9.0", (
        f"Expected version 0.9.0, got {data['project']['version']!r}"
    )


def test_gitignore_covers_private_local_content():
    """docs/Medical and all .env variants (except .env.example) must be ignored."""
    gi = (REPO_ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()
    for pattern in ("docs/Medical/", ".env.*", "!.env.example"):
        assert pattern in gi, f".gitignore missing {pattern!r}"


def test_dunder_version_matches_pyproject():
    """`research-companion --version` reads research_companion.__version__ — it must
    never drift from pyproject (release bug: 0.3.0 wheel reported 0.1.0)."""
    import research_companion

    data = _load_pyproject()
    assert research_companion.__version__ == data["project"]["version"]


def test_pyproject_has_required_classifiers():
    """pyproject.toml must contain the required classifiers for 0.2 Beta release."""
    data = _load_pyproject()
    classifiers = data.get("project", {}).get("classifiers", [])
    required = [
        "Development Status :: 4 - Beta",
        "License :: OSI Approved :: MIT License",
        "Topic :: Scientific/Engineering",
        "Intended Audience :: Science/Research",
    ]
    for req in required:
        assert req in classifiers, f"Missing classifier: {req!r}"
    # Must cover 3.10-3.13
    for minor in ("3.10", "3.11", "3.12", "3.13"):
        needle = f"Programming Language :: Python :: {minor}"
        assert needle in classifiers, f"Missing classifier: {needle!r}"


def test_static_assets_covered_by_package_data_globs():
    """Every file under lab/static must be matched by at least one package-data glob.

    This is a forward-looking guard: if a new static file is added without a
    matching glob, this test will fail before it can silently be omitted from
    the wheel.
    """
    globs = _get_package_data_globs()
    assert globs, "No package-data globs found for research_companion"

    static_files = _walk_static_files()
    assert static_files, f"No files found under {STATIC_DIR}"

    uncovered = [f for f in static_files if not _any_glob_matches(f, globs)]

    if uncovered:
        msg = (
            f"{len(uncovered)} file(s) under lab/static are NOT covered by "
            f"[tool.setuptools.package-data] globs in pyproject.toml:\n"
            + "\n".join(f"  {f}" for f in sorted(uncovered))
            + "\n\nAdd the missing pattern(s) to pyproject.toml."
        )
        pytest.fail(msg)


def test_index_html_covered():
    """lab/static/index.html must specifically be covered by a package-data glob."""
    globs = _get_package_data_globs()
    assert _any_glob_matches("lab/static/index.html", globs), (
        "lab/static/index.html is not covered by any package-data glob"
    )


def test_vendor_js_covered():
    """lab/static/vendor/vis-network.min.js must be covered by a package-data glob."""
    globs = _get_package_data_globs()
    assert _any_glob_matches("lab/static/vendor/vis-network.min.js", globs), (
        "lab/static/vendor/vis-network.min.js is not covered by any package-data glob"
    )


def test_pdfjs_viewer_covered():
    """The vendored PDF.js viewer must be covered by a package-data glob."""
    globs = _get_package_data_globs()
    assert _any_glob_matches("lab/static/vendor/pdfjs/web/viewer.html", globs), (
        "lab/static/vendor/pdfjs/web/viewer.html is not covered by any package-data glob"
    )
    assert _any_glob_matches("lab/static/vendor/pdfjs/build/pdf.worker.mjs", globs), (
        "pdf.worker.mjs is not covered by any package-data glob"
    )


# ---------------------------------------------------------------------------
# GitHub Actions workflow assertions
# ---------------------------------------------------------------------------

def test_publish_workflow_exists():
    """publish.yml must exist in .github/workflows/."""
    publish_yml = REPO_ROOT / ".github" / "workflows" / "publish.yml"
    assert publish_yml.exists(), "Missing .github/workflows/publish.yml"


def test_publish_workflow_has_tag_trigger():
    """publish.yml must trigger on push tags matching 'v*'."""
    publish_yml = REPO_ROOT / ".github" / "workflows" / "publish.yml"
    content = publish_yml.read_text(encoding="utf-8")
    assert "v*" in content, "publish.yml must have tag trigger pattern 'v*'"
    assert "push" in content, "publish.yml must trigger on push"


def test_publish_workflow_has_pytest_step():
    """publish.yml must run pytest -q."""
    publish_yml = REPO_ROOT / ".github" / "workflows" / "publish.yml"
    content = publish_yml.read_text(encoding="utf-8")
    assert "python -m pytest -q" in content, "publish.yml must run pytest -q"


def test_publish_workflow_has_build_step():
    """publish.yml must run python -m build."""
    publish_yml = REPO_ROOT / ".github" / "workflows" / "publish.yml"
    content = publish_yml.read_text(encoding="utf-8")
    assert "python -m build" in content, "publish.yml must run python -m build"


def test_publish_workflow_has_twine_check_step():
    """publish.yml must run twine check dist/*."""
    publish_yml = REPO_ROOT / ".github" / "workflows" / "publish.yml"
    content = publish_yml.read_text(encoding="utf-8")
    assert "twine check" in content, "publish.yml must run twine check"


def test_publish_workflow_uses_trusted_publishing_build_once():
    """publish.yml must use OIDC Trusted Publishing, build-once/publish-exact."""
    content = (REPO_ROOT / ".github" / "workflows" / "publish.yml").read_text(encoding="utf-8")
    assert "id-token: write" in content, "publish must request OIDC id-token"
    assert "pypa/gh-action-pypi-publish@release/v1" in content
    assert "environment:" in content and "pypi" in content
    assert "PYPI_API_TOKEN" not in content, "long-lived token must be gone"
    assert "upload-artifact@v7" in content and "download-artifact@v8" in content, \
        "publish must build once and publish the exact tested artifact"
    assert "fetch-depth: 0" in content, "reachability check needs full git history"
    assert "git rev-list -n 1" in content, "resolve annotated tags to a commit before ancestry check"


def test_publish_workflow_has_upload_guard():
    """publish.yml upload step must have 'if: github.repository == ...' guard."""
    publish_yml = REPO_ROOT / ".github" / "workflows" / "publish.yml"
    content = publish_yml.read_text(encoding="utf-8")
    assert "github.repository" in content, "publish.yml must guard upload with github.repository check"
    assert "LaraibOSS/Research-Companion" in content, \
        "publish.yml must check for correct repository"


def test_ci_workflow_exists():
    """ci.yml must exist in .github/workflows/."""
    ci_yml = REPO_ROOT / ".github" / "workflows" / "ci.yml"
    assert ci_yml.exists(), "Missing .github/workflows/ci.yml"


def test_ci_workflow_triggers_on_main():
    """ci.yml must trigger on push to main and pull_request."""
    ci_yml = REPO_ROOT / ".github" / "workflows" / "ci.yml"
    content = ci_yml.read_text(encoding="utf-8")
    assert "main" in content, "ci.yml must trigger on main branch"
    assert "pull_request" in content, "ci.yml must trigger on pull_request"


def test_ci_workflow_has_pytest_step():
    """ci.yml must run pytest -q."""
    ci_yml = REPO_ROOT / ".github" / "workflows" / "ci.yml"
    content = ci_yml.read_text(encoding="utf-8")
    assert "python -m pytest -q" in content, "ci.yml must run pytest -q"


def test_ci_workflow_has_ruff_check():
    """ci.yml must run ruff check on research_companion, tests, and examples."""
    ci_yml = REPO_ROOT / ".github" / "workflows" / "ci.yml"
    content = ci_yml.read_text(encoding="utf-8")
    assert "ruff check" in content, "ci.yml must run ruff check"
    assert "research_companion" in content, "ci.yml must check research_companion"


def test_ci_workflow_runs_all_js_tests_via_glob():
    content = (REPO_ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    assert "node --test tests/js/*.test.mjs" in content
    assert "reducer.test.mjs" not in content, "ci.yml must not hardcode JS filenames"


def test_ci_workflow_scopes_permissions():
    content = (REPO_ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    assert "permissions:" in content and "contents: read" in content


def test_ci_workflow_has_python_matrix_and_windows():
    content = (REPO_ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    for needle in ("'3.10'", "'3.11'", "'3.12'", "'3.13'", "windows-latest"):
        assert needle in content, f"ci.yml matrix missing {needle}"


def test_ci_workflow_audits_packages_and_gates():
    content = (REPO_ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    assert "pip-audit --strict ." in content, "ci.yml must audit the project with --strict"
    assert "python -m build" in content and "twine check" in content, "ci.yml must build+check dists"
    assert "dist/*.whl" in content and "dist/*.tar.gz" in content, "package job must install BOTH wheel and sdist"
    assert "lab/static/index.html" in content, "package job must assert packaged static assets"
    assert "dependency-review-action@v5" in content, "ci.yml must run dependency review (v5) on PRs"
    assert "ci-ok" in content, "ci.yml must expose the ci-ok gate (required check)"


def test_ci_workflow_uses_current_action_majors():
    content = (REPO_ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    for good in ("actions/checkout@v7", "actions/setup-python@v6", "actions/setup-node@v7"):
        assert good in content, f"ci.yml must use {good}"
    for stale in ("actions/checkout@v4", "actions/setup-python@v5", "actions/setup-node@v4"):
        assert stale not in content, f"ci.yml still pins stale {stale}"


def test_codeql_workflow_exists_and_gates():
    codeql = REPO_ROOT / ".github" / "workflows" / "codeql.yml"
    assert codeql.exists(), "Missing .github/workflows/codeql.yml"
    content = codeql.read_text(encoding="utf-8")
    assert "security-events: write" in content
    assert "python" in content and "javascript" in content
    assert "codeql-action/init@v4" in content and "codeql-action/analyze@v4" in content
    assert "codeql-ok" in content, "codeql.yml must expose a stable codeql-ok gate"


def test_no_personal_dev_paths_in_tracked_docs():
    """Fixed-string scan of tracked docs for personal absolute-path prefixes."""
    import subprocess
    patterns = [r"C:\Users", "C:/Users/", "/home/LARAIB", "/Users/LARAIB"]
    args = ["git", "grep", "-lI", "-F"]
    for p in patterns:
        args += ["-e", p]
    args += ["--", "*.md", "*.txt", "*.rst", "*.cff"]
    out = subprocess.run(args, capture_output=True, text=True, cwd=REPO_ROOT)
    assert out.stdout.strip() == "", f"personal dev paths leaked in:\n{out.stdout}"


def test_pyproject_has_homepage_and_changelog_urls():
    urls = _load_pyproject()["project"]["urls"]
    for key in ("Homepage", "Documentation", "Changelog"):
        assert key in urls, f"[project.urls] missing {key}"


def test_readme_clone_cd_and_import_are_valid():
    text = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
    assert "cd research-companion" not in text, "cd must match cloned dir Research-Companion"
    assert "import research-companion" not in text, "hyphenated import is invalid Python"
    assert "research-companion." not in text, "no hyphenated module attribute access in examples"


def test_version_is_declared_identically_everywhere():
    """Three files declare the version and two more state it in prose. A release
    tag is verified against pyproject alone, so a stale CITATION.cff or
    __init__ ships a package that misreports itself."""
    import re

    version = _load_pyproject()["project"]["version"]
    cff = (REPO_ROOT / "CITATION.cff").read_text(encoding="utf-8")
    init = (REPO_ROOT / "research_companion" / "__init__.py").read_text(encoding="utf-8")

    assert re.search(rf"^version: {re.escape(version)}$", cff, re.M), "CITATION.cff drifted"
    assert f'__version__ = "{version}"' in init, "__init__ drifted"

    for name in ("README.md", "SECURITY.md"):
        text = (REPO_ROOT / name).read_text(encoding="utf-8")
        assert version in text, f"{name} does not state the current version"


def test_the_changelog_url_points_at_notes_that_exist():
    """pyproject advertises a Changelog URL; a bump that forgets the notes
    publishes a dead link on the PyPI listing."""
    url = _load_pyproject()["project"]["urls"]["Changelog"]
    rel = url.split("/blob/main/", 1)[1]
    assert (REPO_ROOT / rel).is_file(), f"Changelog URL points at missing {rel}"


def test_packaging_and_citation_authorship_differ_deliberately():
    """These two lists are intentionally NOT the same, so neither should be
    "corrected" to match the other.

    pyproject `authors` is the package maintainer shown on the PyPI listing --
    one name. CITATION.cff is academic credit for the software, which carries
    both contributors. Collapsing the second is a credit change, not tidying.
    """
    import re

    authors = _load_pyproject()["project"]["authors"]
    assert len(authors) == 1, f"pyproject should name one maintainer, got {authors}"
    assert authors[0]["name"] == "Laraib Hasan"

    cff = (REPO_ROOT / "CITATION.cff").read_text(encoding="utf-8")
    surnames = re.findall(r"^\s+- family-names:\s*(\S+)", cff, re.M)
    assert surnames == ["Hasan", "Rahman"], (
        f"CITATION.cff authorship changed: {surnames}. This is academic credit "
        "-- change it only on purpose."
    )


def test_the_help_panel_shows_the_packaged_version():
    """The Help panel printed v0.7.1 for a whole release after the package
    moved to 0.8.0: nothing tied the two together."""
    from pathlib import Path

    panel = (Path(__file__).resolve().parents[1] / "research_companion" / "lab" / "static"
             / "js" / "components" / "helpPanel.js").read_text(encoding="utf-8")
    version = _load_pyproject()["project"]["version"]
    assert f"const VERSION = 'v{version}';" in panel
