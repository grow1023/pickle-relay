"""Tests for pickle-relay against a loopback fake of the protocol in skills/pickle-relay/references/protocol.md.

No request leaves this machine: urlopen is wrapped and refuses any host that is not 127.0.0.1.
The fake follows the documented protocol. It is not the real Pickle service.
D1-D4 are the four defects found in fivetaku/oheasy at c87ef6c. Each test failed on that code.
"""
import importlib.machinery, importlib.util, json, os, socket, stat, subprocess, sys, tempfile, threading, time
import unittest, urllib.parse, urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

BIN = os.environ.get("RELAY_BIN") or os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "bin")
_real_urlopen = urllib.request.urlopen


def _guarded(req, *a, **kw):
    url = req.full_url if hasattr(req, "full_url") else str(req)
    if urllib.parse.urlsplit(url).hostname != "127.0.0.1":
        raise RuntimeError("blocked non-loopback request: %s" % url)
    return _real_urlopen(req, *a, **kw)


urllib.request.urlopen = _guarded


class Fake:
    def __init__(self):
        self.msgs, self.card_states, self.on_send, self.posts = [], [], [], []
        self.seq = 5000
        self.lock = threading.Lock()

    def push(self, **m):
        with self.lock:
            self.seq += 1
            m["seq"] = self.seq
            m.setdefault("at", time.time())
            m.setdefault("id", "ask:test:%d" % self.seq)
            self.msgs.append(m)


def serve(fake):
    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _json(self, obj, code=200):
            b = json.dumps(obj).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(b)))
            self.end_headers()
            self.wfile.write(b)

        def do_GET(self):
            u = urllib.parse.urlsplit(self.path)
            q = urllib.parse.parse_qs(u.query)
            if u.path == "/api/sync":
                return self._json({"rooms": [{"kind": "character", "room_id": "room1"}]})
            if u.path.endswith("/history/delta"):
                after = int(q.get("after_seq", ["0"])[0])
                with fake.lock:
                    if q.get("limit") == ["1"] and after == 0:
                        return self._json({"items": [], "head_seq": fake.seq})
                    items = [m for m in fake.msgs if m["seq"] > after]
                    return self._json({"items": items, "head_seq": fake.seq,
                                       "next_after": items[-1]["seq"] if items else after,
                                       "card_states": list(fake.card_states)})
            self._json({"detail": "not found"}, 404)

        def do_POST(self):
            n = int(self.headers.get("Content-Length") or 0)
            body = json.loads(self.rfile.read(n) or b"{}")
            if self.path.endswith("/messages"):
                fake.posts.append(body.get("text"))
                fake.push(role="user", text=body.get("text"))
                queued, fake.on_send = fake.on_send, []
                for m in queued:
                    fake.push(**m)
                return self._json({"status": "ok", "seq": None})
            self._json({"detail": "not found"}, 404)

    srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, "http://127.0.0.1:%d" % srv.server_address[1]


def load(home, base_url):
    os.environ["HOME"] = home
    for m in ("pickle_api", "relay_core"):
        sys.modules.pop(m, None)
    if BIN not in sys.path:
        sys.path.insert(0, BIN)
    import pickle_api as P
    P.BASE = base_url
    assert P.HOME.startswith(home), P.HOME
    import relay_core as C
    C.MAX_WAIT, C.SLICE = 8, 4
    P.save({"token": "fake-token", "jwt": "fake-jwt", "jwt_exp": time.time() + 3600, "user_id": "u"})
    return P, C


def run_cli(home, base, *args, stdin=None):
    """Run bin/pickle-relay in a child process with HOME and the base URL of the fake."""
    code = ("import sys, urllib.request, urllib.parse\n"
            "real = urllib.request.urlopen\n"
            "def g(r, *a, **k):\n"
            "    u = r.full_url if hasattr(r, 'full_url') else str(r)\n"
            "    assert urllib.parse.urlsplit(u).hostname == '127.0.0.1', u\n"
            "    return real(r, *a, **k)\n"
            "urllib.request.urlopen = g\n"
            "sys.path.insert(0, sys.argv[1])\n"
            "import pickle_api as P\n"
            "P.BASE = sys.argv[2]\n"
            "import importlib.machinery, importlib.util\n"
            "l = importlib.machinery.SourceFileLoader('relay_cli', sys.argv[1] + '/pickle-relay')\n"
            "s = importlib.util.spec_from_loader('relay_cli', l)\n"
            "m = importlib.util.module_from_spec(s)\n"
            "l.exec_module(m)\n"
            "sys.argv = ['pickle-relay'] + sys.argv[3:]\n"
            "(getattr(m, 'run', None) or m.main)(sys.argv[1:])\n")
    env = dict(os.environ, HOME=home)
    p = subprocess.run([sys.executable, "-I", "-c", code, BIN, base, *args], capture_output=True,
                       env=env, timeout=60, stdin=stdin if stdin is not None else subprocess.DEVNULL,
                       start_new_session=True)  # no controlling terminal, as in an agent shell
    return p.returncode, p.stdout.decode("utf-8", "replace"), p.stderr.decode("utf-8", "replace")


REPLY = "<bubble>토요일 19시에 2명 자리가 있고 예약금은 없다고 확인했어. 출처는 매장 예약 페이지야.</bubble>"


class Relay(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.mkdtemp(prefix="relay-test-")
        self.fake = Fake()
        self.srv, self.url = serve(self.fake)
        self.addCleanup(self.srv.shutdown)

    def test_d1_a_long_ledger_still_finds_the_reply(self):
        P, C = load(self.home, self.url)
        C.append([{"kind": "reply", "role": "assistant", "text": "old %d" % i, "seq": i, "at": 0} for i in range(1, 401)])
        self.fake.on_send = [dict(role="assistant", text=REPLY)]
        self.assertTrue(C.send("[pickle-relay] 토요일 저녁 2명 예약 가능한지 알아봐 줘", "claude")["sent"])
        w = C.wait(8, quiet=1)
        self.assertEqual(w["status"], "completed", w)
        self.assertTrue(any("19시" in e.get("text", "") for e in w["replies"]))

    def test_d1_a_late_reply_after_a_long_ledger_is_reported(self):
        P, C = load(self.home, self.url)
        C.append([{"kind": "reply", "role": "assistant", "text": "old %d" % i, "seq": i, "at": 0} for i in range(1, 401)])
        C.send("[pickle-relay] 알아봐 줘", "claude")
        self.assertEqual(C.wait(1, quiet=1)["status"], "timeout")
        self.fake.push(role="assistant", text=REPLY)
        C.poll()
        self.assertTrue(any("19시" in e.get("text", "") for e in C.late_replies()))

    def test_d2_an_answered_card_is_not_open(self):
        P, C = load(self.home, self.url)
        self.fake.on_send = [dict(role="agent_request", state="pending",
                                  request={"kind": "choice", "question": "몇 시로 예약할까?",
                                           "options": [{"label": "1. 18시"}, {"label": "2. 19시"}]})]
        C.send("[pickle-relay] 토요일 저녁 예약해 줘. 확정 전에 물어봐.", "claude")
        self.assertEqual(C.wait(8, quiet=1)["status"], "input_required")
        card = self.fake.msgs[-1]
        # The user answers the card in the phone app. Observed 2026-12-07: a card state names the card by id,
        # and its seq is the seq of the answer message, not of the card.
        self.fake.card_states.append({"seq": card["seq"] + 1, "id": card["id"], "state": "answered", "option_id": "2"})
        self.fake.push(role="assistant", text="<bubble>19시로 예약을 확정했어. 확인 번호는 A-1234야.</bubble>")
        w = C.wait(8, quiet=1)
        self.assertEqual(w["status"], "completed", w)
        self.assertEqual(C.open_cards(), [])

    def test_d3_a_network_error_prints_one_json_line(self):
        s = socket.socket()
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
        s.close()
        load(self.home, "http://127.0.0.1:%d" % port)
        for args in (["poll"], ["status"], ["send", "hello"]):
            rc, out, err = run_cli(self.home, "http://127.0.0.1:%d" % port, *args)
            lines = out.strip().splitlines()
            self.assertEqual(len(lines), 1, (args, out, err))
            self.assertIn("error", json.loads(lines[0]), args) if args[0] != "status" else json.loads(lines[0])
            self.assertNotIn("Traceback", err, args)

    def test_d3_an_expired_session_prints_one_json_line(self):
        P, C = load(self.home, "http://127.0.0.1:1")
        P.save({"token": "t", "jwt": "j", "jwt_exp": 0})
        rc, out, err = run_cli(self.home, self.url, "poll")
        self.assertNotEqual(rc, 0)
        self.assertIn("error", json.loads(out.strip()))

    def test_an_approval_card_is_not_answered_by_the_agent(self):
        P, C = load(self.home, self.url)
        self.fake.on_send = [dict(role="agent_request", state="pending",
                                  request={"kind": "card", "question": "38,000원을 결제할까?"})]
        C.send("[pickle-relay] 예약하고 결제 전에 물어봐", "claude")
        self.assertEqual(C.wait(8, quiet=1)["status"], "input_required")
        for args in (["answer", "승인"], ["send", "승인"], ["ask", "승인", "--wait", "1"]):
            rc, out, err = run_cli(self.home, self.url, *args)
            self.assertEqual(json.loads(out)["error"], "needs_human", (args, out, err))
        self.assertNotIn("승인", self.fake.posts)
        rc, out, err = run_cli(self.home, self.url, "send", "승인", "--from", "pane")
        self.assertTrue(json.loads(out)["sent"], out)
        self.assertIn("승인", self.fake.posts)
        # The person answered in chat, so the agent may send again.
        rc, out, err = run_cli(self.home, self.url, "send", "다음 일")
        self.assertTrue(json.loads(out)["sent"], out)

    def test_an_approval_card_that_arrived_after_the_last_poll_still_blocks(self):
        P, C = load(self.home, self.url)
        C.send("[pickle-relay] 예약해 줘", "claude")
        self.fake.push(role="agent_request", state="pending", request={"kind": "card", "question": "결제할까?"})
        rc, out, err = run_cli(self.home, self.url, "answer", "승인")
        self.assertEqual(json.loads(out)["error"], "needs_human", out)

    def test_a_person_at_a_terminal_can_approve(self):
        import pty, re, select
        P, C = load(self.home, self.url)
        C.send("[pickle-relay] 예약해 줘", "claude")
        self.fake.push(role="agent_request", state="pending", request={"kind": "card", "question": "결제할까?"})
        code = ("import sys, urllib.request\nsys.path.insert(0, sys.argv[1])\nimport pickle_api as P\nP.BASE = sys.argv[2]\n"
                "import importlib.machinery, importlib.util\n"
                "l = importlib.machinery.SourceFileLoader('relay_cli', sys.argv[1] + '/pickle-relay')\n"
                "s = importlib.util.spec_from_loader('relay_cli', l)\nm = importlib.util.module_from_spec(s)\nl.exec_module(m)\n"
                "m.run(sys.argv[3:])\n")
        env = dict(os.environ, HOME=self.home)
        for typed, expect_sent in ((b"0000x", False), (None, True)):
            pid, fd = pty.fork()
            if pid == 0:
                os.execve(sys.executable, [sys.executable, "-I", "-c", code, BIN, self.url, "answer", "승인"], env)
            buf, end = b"", time.time() + 20
            while time.time() < end and not re.search(rb"(\d{4}) ", buf):
                if select.select([fd], [], [], 0.2)[0]:
                    buf += os.read(fd, 4096)
            m = re.search(rb"(\d{4}) ", buf)
            self.assertTrue(m, buf)
            os.write(fd, (typed or m.group(1)) + b"\n")
            while time.time() < end:
                if select.select([fd], [], [], 0.2)[0]:
                    try:
                        chunk = os.read(fd, 4096)
                    except OSError:
                        break
                    if not chunk:
                        break
                    buf += chunk
            os.waitpid(pid, 0)
            os.close(fd)
            self.assertEqual("승인" in self.fake.posts, expect_sent, buf)

    def test_an_unknown_command_prints_one_json_line(self):
        load(self.home, self.url)
        rc, out, err = run_cli(self.home, self.url, "nonsense")
        self.assertEqual(len(out.strip().splitlines()), 1, out)
        self.assertIn("error", json.loads(out))

    def test_a_choice_card_is_answered_by_the_agent(self):
        P, C = load(self.home, self.url)
        self.fake.on_send = [dict(role="agent_request", state="pending",
                                  request={"kind": "choice", "question": "몇 시?", "options": [{"label": "1. 18시"}]})]
        C.send("[pickle-relay] 예약해 줘", "claude")
        C.wait(8, quiet=1)
        C.append([{"kind": "sent", "role": "user", "text": "1", "seq": None, "ok": False}])
        self.assertEqual(len(C.open_cards()), 1, "a failed send does not answer the card")
        rc, out, err = run_cli(self.home, self.url, "answer", "1")
        self.assertTrue(json.loads(out)["sent"], out)
        # Observed 2026-12-07: the server keeps a card answered in chat at pending and sends no card state.
        rc, out, err = run_cli(self.home, self.url, "status")
        self.assertEqual(json.loads(out)["open_cards"], 0, out)

    def test_an_announcement_is_still_working(self):
        P, C = load(self.home, self.url)
        for t in ("표로 만들어 둘게요.", "바로 전해 둘게요!", "정리해 올게", "확인해 보겠습니다.", "알려 드릴게요 ~"):
            self.assertTrue(C.still_working([{"kind": "reply", "text": t}]), t)
        for t in ("19시에 자리가 있어요.", "어느 쪽으로 정리해 둘까요?", "알겠습니다.", "모르겠습니다."):
            self.assertFalse(C.still_working([{"kind": "reply", "text": t}]), t)

    def test_a_failed_first_delta_does_not_set_a_cursor_of_zero(self):
        P, C = load(self.home, "http://127.0.0.1:1")
        C.write_json(C.CURSOR, {"room": "room1"})
        self.assertIn("error", C.poll())
        self.assertNotIn("seq", C.read_json(C.CURSOR, {}))

    def test_offline_status_is_not_logged_out(self):
        P, C = load(self.home, "http://127.0.0.1:1")
        P.save({"token": "t", "jwt": "j", "jwt_exp": 0})
        rc, out, err = run_cli(self.home, "http://127.0.0.1:1", "status")
        o = json.loads(out)
        self.assertIsNone(o["logged_in"], o)
        self.assertEqual(o["error"], "network")

    def test_d4_state_is_private_with_an_open_umask(self):
        old = os.umask(0o022)
        try:
            P, C = load(self.home, self.url)
            self.fake.on_send = [dict(role="assistant", text=REPLY)]
            C.send("[pickle-relay] 알아봐 줘", "claude")
            C.wait(8, quiet=1)
        finally:
            os.umask(old)
        d = P.HOME
        self.assertEqual(stat.S_IMODE(os.stat(d).st_mode), 0o700)
        for n in os.listdir(d):
            self.assertEqual(stat.S_IMODE(os.stat(os.path.join(d, n)).st_mode), 0o600, n)


if __name__ == "__main__":
    unittest.main()
