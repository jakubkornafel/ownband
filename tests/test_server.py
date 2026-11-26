"""HTTP guard: Host allowlist (DNS rebinding), Origin check (CSRF), JSON-only chat, no CORS headers."""
import http.client
import json
import threading
import unittest
from unittest import mock

from ownband import config, server
from ownband.coach import server as coach


def cfg_with(hosts=()):
    return config.get().__class__(**{**config.get().__dict__, "allowed_hosts": tuple(hosts)})


class TestHostRules(unittest.TestCase):
    def test_localhost_any_port(self):
        for h in ("127.0.0.1:8799", "localhost:1234", "localhost", "[::1]:8799"):
            self.assertTrue(server.host_allowed(h, cfg_with()), h)

    def test_foreign_host_rejected(self):
        for h in (None, "", "evil.example", "evil.example:8799", "127.0.0.1.evil.example"):
            self.assertFalse(server.host_allowed(h, cfg_with()), h)

    def test_configured_hosts(self):
        c = cfg_with(["box.tailnet.ts.net", "ownband.example.org:8443"])
        self.assertTrue(server.host_allowed("box.tailnet.ts.net:8450", c))
        self.assertTrue(server.host_allowed("BOX.tailnet.ts.net", c))
        self.assertTrue(server.host_allowed("ownband.example.org:8443", c))
        self.assertFalse(server.host_allowed("ownband.example.org:9999", c))

    def test_origin(self):
        c = cfg_with(["box.tailnet.ts.net"])
        self.assertTrue(server.origin_allowed(None, c))
        self.assertTrue(server.origin_allowed("https://box.tailnet.ts.net:8450", c))
        self.assertTrue(server.origin_allowed("http://127.0.0.1:8799", c))
        self.assertFalse(server.origin_allowed("https://evil.example", c))
        self.assertFalse(server.origin_allowed("null", c))
        self.assertFalse(server.origin_allowed("file://", c))


class TestHTTP(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = server.make_server("127.0.0.1", 0)
        cls.port = cls.srv.server_address[1]
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()

    def req(self, method, path, headers=None, body=None):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        c.putrequest(method, path, skip_host=True)
        for k, v in (headers or {}).items():
            c.putheader(k, v)
        if body is not None:
            c.putheader("Content-Length", str(len(body)))
        c.endheaders(body)
        r = c.getresponse()
        data = r.read()
        c.close()
        return r, data

    def host(self):
        return {"Host": f"127.0.0.1:{self.port}"}

    def test_status_ok_and_no_cors(self):
        r, data = self.req("GET", "/api/status", {**self.host(), "Origin": f"http://127.0.0.1:{self.port}"})
        self.assertEqual(r.status, 200)
        self.assertIn("provider", json.loads(data))
        self.assertFalse([h for h in r.getheaders() if h[0].lower().startswith("access-control-")])

    def test_rebinding_host_rejected(self):
        for path in ("/api/status", "/data/nights.json", "/"):
            r, _ = self.req("GET", path, {"Host": f"attacker.example:{self.port}"})
            self.assertEqual(r.status, 403, path)

    def test_missing_host_rejected(self):
        r, _ = self.req("GET", "/api/status", {})
        self.assertEqual(r.status, 403)

    def test_cross_origin_post_rejected(self):
        body = json.dumps({"messages": [{"role": "user", "content": "hi"}]}).encode()
        r, _ = self.req("POST", "/api/chat", {**self.host(), "Origin": "https://evil.example",
                                              "Content-Type": "application/json"}, body)
        self.assertEqual(r.status, 403)

    def test_chat_requires_json(self):
        body = b"messages=hi"
        for ctype in ("text/plain", "application/x-www-form-urlencoded", "multipart/form-data; boundary=x"):
            r, _ = self.req("POST", "/api/chat", {**self.host(), "Content-Type": ctype}, body)
            self.assertEqual(r.status, 415, ctype)

    def test_same_origin_chat_reaches_coach(self):
        body = json.dumps({"messages": [{"role": "user", "content": "hi"}]}).encode()
        with mock.patch.object(coach, "active_provider", return_value=None):
            r, _ = self.req("POST", "/api/chat", {**self.host(), "Origin": f"http://127.0.0.1:{self.port}",
                                                  "Content-Type": "application/json; charset=utf-8"}, body)
        self.assertEqual(r.status, 503)   # passed the guard; no provider configured in the test


if __name__ == "__main__":
    unittest.main()
