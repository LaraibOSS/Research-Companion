# Security Policy

## Supported versions

| Version | Status |
| --- | --- |
| `main` (source) | Actively maintained; security reports accepted |
| PyPI `0.9.0` | Current release; security reports accepted |
| Releases older than `0.9.0` | Unsupported |

`0.9.0` is the latest release on PyPI. **Security fixes are applied to `main`
first**, so `main` is not equivalent to the PyPI release: until the next release
is published, a fix may be available only by installing from source.

## Reporting a vulnerability

**Please do not open a public issue for security problems.** Report privately
through GitHub Security Advisories:

1. Go to the repository's **Security** tab.
2. Click **Report a vulnerability** ("Private vulnerability reporting").
3. Describe the issue, affected version, and steps to reproduce.

We aim to acknowledge a report within **7 days** and will coordinate a fix and
disclosure timeline with you.

## Scope and threat model

Research Companion is a **local-first, single-user** tool:

- The **Research Lab** web server binds to `127.0.0.1` only and is not intended to
  be exposed to a network. Do not run it on a public interface.
- API keys live only in a local `.env` file (never committed, never logged in
  plaintext). Rotate them if you suspect exposure.
- User-supplied download URLs (arXiv/DOI/coverage) pass through an application
  egress guard that rejects non-`http(s)` schemes, embedded credentials, and
  hosts resolving to non-global IPs. This is **best-effort** and not a substitute
  for network-level egress controls.

Findings that assume a multi-tenant hosted deployment are out of scope; findings
that affect the local user (path traversal, code execution, credential exposure,
XSS in the Lab from ingested content) are in scope and appreciated.
