"""PORTAL_PROXY: an optional (Indian) proxy for reading the tender portals, and only for them."""
import requests

from tender_digest import access, gem, portalproxy
from tender_digest.gepnic import GepnicClient, PortalError, classify_page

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


# ---- the portal's "more than one IP address during the session" answer ---------------------------------------------------------------

SESSION_PAGE = ("<html><body><table><tr><td>Error</td></tr><tr><td>Your session in the client area has expired. A session will time out after 20 minutes of inactivity."
                " You may have more than one Network and the network returns more than one IP address during the session. Please check your IP address.</td></tr></table></body></html>")
GOOD_PAGE = "<html><body>" + "<p>department list</p>" * 400 + "</body></html>"


class _Cookies:
    def __init__(self):
        self.cleared = 0

    def clear(self):
        self.cleared += 1


class _Reply:
    def __init__(self, text):
        self.status_code, self.text, self.headers, self.url, self.history = 200, text, {}, "https://mahatenders.gov.in/nicgep/app", []


class _Scripted:
    """A portal that answers from a list, one page per request."""

    def __init__(self, pages):
        self.pages, self.headers, self.cookies = list(pages), {}, _Cookies()

    def get(self, url, **kw):
        return _Reply(self.pages.pop(0))


def test_the_portal_saying_the_address_changed_is_named_plainly(monkeypatch):
    monkeypatch.setattr("time.sleep", lambda s: None)
    client = GepnicClient("https://mahatenders.gov.in/nicgep", delay=0, session=_Scripted([SESSION_PAGE] * 3 + [GOOD_PAGE]))   # the old-style home page: a real address problem
    try:
        client.organisations()
        raise AssertionError("should have raised")
    except PortalError as e:
        assert e.kind == "session_ip" and "more than one" in str(e) and "PORTAL_PROXY" in str(e)
    assert client.http.cookies.cleared == 3            # every retry began a fresh visit


def test_a_visit_that_recovers_on_retry_is_read(monkeypatch):
    monkeypatch.setattr("time.sleep", lambda s: None)
    client = GepnicClient("https://mahatenders.gov.in/nicgep", delay=0, session=_Scripted([SESSION_PAGE, GOOD_PAGE]))
    assert client._get("app?page=x") == GOOD_PAGE


def test_the_page_kind_is_recognised():
    assert classify_page(SESSION_PAGE) == "session_ip"
    assert access.describe("session_ip")["manual"] and "fixed" in access.describe("session_ip")["advice"]


def test_portal_connections_use_ipv4_only():
    s = portalproxy.apply(requests.Session(), {})
    adapter = s.get_adapter("https://mahatenders.gov.in")
    assert adapter.poolmanager.connection_pool_kw.get("source_address") == ("0.0.0.0", 0)


NEW_SITE_HOME = "<html><body><script>var warName = \"nggepnic_home_service/\";</script>" + "<p>User login</p>" * 400 + "</body></html>"


def test_the_new_mahatenders_site_is_reported_as_a_captcha_not_an_address_problem(monkeypatch):
    monkeypatch.setattr("time.sleep", lambda s: None)
    client = GepnicClient("https://mahatenders.gov.in/nicgep", delay=0, session=_Scripted([SESSION_PAGE] * 3 + [NEW_SITE_HOME]))
    try:
        client.organisations()
        raise AssertionError("should have raised")
    except PortalError as e:
        assert e.kind == "captcha" and "new site" in str(e) and "Add a tender" in str(e)
    assert classify_page(NEW_SITE_HOME) == "captcha"


class _Cutting(_Scripted):
    """A portal firewall that drops the connection while it is being made."""

    def get(self, url, **kw):
        item = self.pages.pop(0)
        if isinstance(item, Exception):
            raise item
        return _Reply(item)


def _cut():
    return requests.ConnectionError("('Connection aborted.', ConnectionResetError(104, 'Connection reset by peer'))")


def test_a_portal_that_cuts_every_connection_is_reported_as_refusing_this_server(monkeypatch):
    monkeypatch.setattr("time.sleep", lambda s: None)
    client = GepnicClient("https://govtprocurement.delhi.gov.in/nicgep", delay=0, session=_Cutting([_cut(), _cut(), _cut()]))
    try:
        client.organisations()
        raise AssertionError("should have raised")
    except PortalError as e:
        assert e.kind == "blocked" and "PORTAL_PROXY" in str(e) and "before answering" in str(e)


def test_one_cut_connection_followed_by_an_answer_is_still_read(monkeypatch):
    monkeypatch.setattr("time.sleep", lambda s: None)
    client = GepnicClient("https://govtprocurement.delhi.gov.in/nicgep", delay=0, session=_Cutting([_cut(), GOOD_PAGE]))
    assert client._get("app?page=x") == GOOD_PAGE


def test_a_timeout_is_not_taken_for_a_firewall(monkeypatch):
    monkeypatch.setattr("time.sleep", lambda s: None)
    client = GepnicClient("https://govtprocurement.delhi.gov.in/nicgep", delay=0, session=_Cutting([requests.ConnectTimeout("slow")] * 3))
    try:
        client.organisations()
        raise AssertionError("should have raised")
    except PortalError as e:
        assert e.kind == "unreachable"
