"""PORTAL_PROXY: an optional (Indian) proxy for reading the tender portals, and only for them."""
import requests

from tender_digest import gem, portalproxy
from tender_digest.gepnic import GepnicClient

PROXY = "http://user1:s3cret@in-proxy.example.com:8080"


def test_no_setting_means_no_proxy():
    assert portalproxy.proxy_url({}) == "" and portalproxy.describe({}) == ""
    s = portalproxy.apply(requests.Session(), {})
    assert s.proxies == {} and s.trust_env is True


def test_the_proxy_is_applied_and_environment_proxies_are_not_used():
    s = portalproxy.apply(requests.Session(), {"PORTAL_PROXY": PROXY})
    assert s.proxies == {"http": PROXY, "https": PROXY} and s.trust_env is False


def test_an_unusable_value_is_ignored():
    for bad in ("in-proxy.example.com:8080", "ftp://x.example.com", "http://", "   "):
        assert portalproxy.proxy_url({"PORTAL_PROXY": bad}) == ""


def test_socks_addresses_are_accepted():
    assert portalproxy.proxy_url({"PORTAL_PROXY": "socks5h://u:p@h.example.com:1080"})


def test_what_is_shown_never_has_the_password():
    env = {"PORTAL_PROXY": PROXY}
    assert portalproxy.describe(env) == "http://in-proxy.example.com:8080"
    assert "s3cret" not in portalproxy.describe(env) and "user1" not in portalproxy.describe(env)
    msg = f"HTTPSConnectionPool: Cannot connect to proxy {PROXY} (s3cret)"
    cleaned = portalproxy.redact(msg, env)
    assert "s3cret" not in cleaned and "user1:" not in cleaned


def test_portal_clients_use_it_but_other_sessions_do_not(monkeypatch):
    monkeypatch.setenv("PORTAL_PROXY", PROXY)
    assert GepnicClient("https://mahatenders.gov.in/nicgep").http.proxies["https"] == PROXY
    assert gem.GemClient("https://bidplus.gem.gov.in").http.proxies["https"] == PROXY
    assert requests.Session().proxies == {}                       # email, AI, backups, webhooks are not routed through it
    monkeypatch.delenv("PORTAL_PROXY")
    assert GepnicClient("https://mahatenders.gov.in/nicgep").http.proxies == {}


def test_a_session_handed_in_is_left_alone(monkeypatch):
    monkeypatch.setenv("PORTAL_PROXY", PROXY)
    s = requests.Session()
    assert GepnicClient("https://mahatenders.gov.in/nicgep", session=s).http is s and s.proxies == {}


def test_requests_really_go_to_the_proxy(monkeypatch):
    """With a real local HTTP proxy, the request for a portal page arrives there (absolute-form target), not at the portal."""
    import socket
    import threading

    server = socket.socket()
    server.bind(("127.0.0.1", 0))
    server.listen(1)
    seen: list[str] = []

    def serve():
        conn, _ = server.accept()
        seen.append(conn.recv(4096).decode("latin1").split("\r\n")[0])
        conn.sendall(b"HTTP/1.1 502 Bad Gateway\r\nContent-Length: 0\r\n\r\n")
        conn.close()

    t = threading.Thread(target=serve, daemon=True)
    t.start()
    port = server.getsockname()[1]
    s = portalproxy.apply(requests.Session(), {"PORTAL_PROXY": f"http://127.0.0.1:{port}"})
    try:
        s.get("https://mahatenders.gov.in/nicgep/app", timeout=5)
    except requests.RequestException:
        pass
    t.join(5)
    server.close()
    assert seen and seen[0].startswith("CONNECT mahatenders.gov.in:443")
