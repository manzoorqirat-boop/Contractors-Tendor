from tender_digest import gem
from tender_digest.gepnic import GepnicClient


def test_proxy_applied_only_when_set(monkeypatch):
    monkeypatch.delenv("PORTAL_PROXY", raising=False)
    assert not GepnicClient("https://x.gov.in/nicgep").http.proxies
    monkeypatch.setenv("PORTAL_PROXY", "http://user:pw@proxy.example:8000")
    for c in (GepnicClient("https://x.gov.in/nicgep"), gem.GemClient("https://gem.gov.in")):
        assert c.http.proxies["https"] == "http://user:pw@proxy.example:8000"
