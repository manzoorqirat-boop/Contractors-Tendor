"""An optional proxy for reading the tender portals.

Some government portals only answer addresses in India. When the service runs outside India, set PORTAL_PROXY to an Indian proxy
(http://user:pass@host:port, https://..., or socks5h://user:pass@host:port) and the portal readers go through it. Nothing else does:
email, AI, backups and webhooks keep their own direct connections, and HTTP(S)_PROXY from the environment is not used for portals.
"""
from __future__ import annotations

import logging
import os
from collections.abc import Mapping
from urllib.parse import urlparse

import requests
from requests.adapters import HTTPAdapter

log = logging.getLogger(__name__)

SCHEMES = ("http", "https", "socks5", "socks5h")


def proxy_url(environ: Mapping[str, str] | None = None) -> str:
    """The proxy address from PORTAL_PROXY, or "" when there is none or it is not usable (a warning is logged once per call)."""
    raw = (os.environ if environ is None else environ).get("PORTAL_PROXY", "").strip()
    if not raw:
        return ""
    parts = urlparse(raw)
    if parts.scheme.lower() not in SCHEMES or not parts.hostname:
        log.warning("PORTAL_PROXY is ignored: it must look like http://user:pass@host:port (or https, socks5, socks5h)")
        return ""
    return raw


def describe(environ: Mapping[str, str] | None = None) -> str:
    """Where portal requests go, safe to show: the scheme, host and port only, never the user name or password."""
    raw = proxy_url(environ)
    if not raw:
        return ""
    p = urlparse(raw)
    return f"{p.scheme}://{p.hostname}" + (f":{p.port}" if p.port else "")


def redact(text: str, environ: Mapping[str, str] | None = None) -> str:
    """Removes the proxy's address and credentials from an error message before it is stored or shown."""
    raw = proxy_url(environ)
    if not raw:
        return text
    p = urlparse(raw)
    for secret in (raw, p.password or "", p.username or ""):
        if secret:
            text = text.replace(secret, "***")
    return text


class _IPv4Adapter(HTTPAdapter):
    """Connects over IPv4 only. A portal that ties a visit to one address would see IPv6 on one connection and IPv4 on the next as two different visitors."""

    def init_poolmanager(self, connections: int, maxsize: int, block: bool = False, **kwargs: object) -> None:
        super().init_poolmanager(connections, maxsize, block, source_address=("0.0.0.0", 0), **kwargs)


def apply(session: requests.Session, environ: Mapping[str, str] | None = None) -> requests.Session:
    """Portal sessions connect over IPv4 only and, when PORTAL_PROXY is set, go through that proxy."""
    session.mount("https://", _IPv4Adapter())
    raw = proxy_url(environ)
    if raw:
        session.trust_env = False   # HTTP(S)_PROXY from the environment must not override the portal proxy
        session.proxies = {"http": raw, "https": raw}
    return session
