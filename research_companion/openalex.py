"""The optional OpenAlex API key, in one place.

OpenAlex gives requests without a key a small daily allowance shared by
everyone on the same network address, and about ten times as much to a free
key. Searching by title spends it; looking a work up by DOI does not. When it
is spent OpenAlex answers 429 until midnight UTC.

The key is sent as a bearer token, never as a query parameter, so it does not
end up in a URL that gets logged or cached. Only requests to OpenAlex carry it.
"""
from __future__ import annotations

import os

ENV_VAR = "OPENALEX_API_KEY"


def _key() -> str:
    return os.environ.get(ENV_VAR, "").strip()


def has_key() -> bool:
    """Whether the user has set an OpenAlex key."""
    return bool(_key())


def auth_headers() -> dict[str, str]:
    """The header that authenticates a request to OpenAlex, or ``{}`` when no
    key is set. Never raises."""
    key = _key()
    return {"Authorization": f"Bearer {key}"} if key else {}
