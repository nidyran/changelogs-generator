import email.message, io, json, os, sys, tempfile, unittest, urllib.error
from unittest import mock
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
import tracker

API = {"url": "https://tracker.test/task/{id}?x=1", "headers": {"Authorization": "${TRK_TEST_TOKEN}"},
       "name": "name", "desc": "text_content"}


def reply(obj):
    r = io.BytesIO(json.dumps(obj).encode()); r.__enter__ = lambda *a: r; r.__exit__ = lambda *a: None
    return r


def http_error(code, **headers):
    h = email.message.Message()
    for k, v in headers.items(): h[k] = v
    return urllib.error.HTTPError("u", code, "x", h, io.BytesIO(b"err"))


class TrackerTest(unittest.TestCase):
    """Ticket name and description from the tracker's REST API (tracker.api), cached in paths.trackerCache."""

    def setUp(self):
        self.d = tempfile.TemporaryDirectory()
        cfg = os.path.join(self.d.name, "config.json")
        json.dump({}, open(cfg, "w"))
        os.environ["CHANGELOG_CONFIG"] = cfg
        os.environ["TRK_TEST_TOKEN"] = "tok"
        self.cfg = {"paths": {}, "tracker": {"name": "Jira", "exemptPrefixes": ["OPS-"], "api": dict(API)}, "llm": {"retries": 2}}
        self.urls = []
        sleep = mock.patch.object(tracker.time, "sleep"); sleep.start(); self.addCleanup(sleep.stop)

    def tearDown(self):
        for k in ("CHANGELOG_CONFIG", "TRK_TEST_TOKEN"): os.environ.pop(k, None)
        self.d.cleanup()

    def serve(self, *answers):
        """urlopen answers in order: a dict is a JSON reply, an exception is raised."""
        answers = list(answers)
        def urlopen(req, timeout=None):
            self.urls.append((req.full_url, req.get_header("Authorization")))
            a = answers.pop(0)
            if isinstance(a, Exception): raise a
            return reply(a)
        p = mock.patch.object(tracker.urllib.request, "urlopen", urlopen); p.start(); self.addCleanup(p.stop)

    def cache_file(self):
        return json.load(open(os.path.join(self.d.name, "out", "tracker-data-cache.json"), encoding="utf-8"))

    def test_fetches_name_and_desc_and_caches(self):
        self.serve({"name": " Fix login ", "text_content": "Users could not log in.", "other": 1})
        t = tracker.Tracker(self.cfg)
        rec = t.get("ABC-1")
        self.assertEqual((rec["name"], rec["desc"]), ("Fix login", "Users could not log in."))
        self.assertEqual(self.urls, [("https://tracker.test/task/ABC-1?x=1", "tok")])
        self.assertEqual(self.cache_file()["ABC-1"]["name"], "Fix login")

    def test_cached_ticket_not_fetched_again_and_needs_no_token(self):
        self.serve({"name": "A", "text_content": ""})
        tracker.Tracker(self.cfg).get("ABC-1")
        os.environ.pop("TRK_TEST_TOKEN")
        self.assertEqual(tracker.Tracker(self.cfg).get("ABC-1")["name"], "A")  # from the file, no request
        self.assertEqual(len(self.urls), 1)

    def test_refresh_fetches_again(self):
        self.serve({"name": "A", "text_content": ""}, {"name": "B", "text_content": ""})
        tracker.Tracker(self.cfg).get("ABC-1")
        self.assertEqual(tracker.Tracker(self.cfg, refresh=True).get("ABC-1")["name"], "B")

    def test_dotted_paths(self):
        self.cfg["tracker"]["api"].update(name="fields.summary", desc="fields.description")
        self.serve({"fields": {"summary": "S", "description": "D"}})
        rec = tracker.Tracker(self.cfg).get("ABC-1")
        self.assertEqual((rec["name"], rec["desc"]), ("S", "D"))

    def test_not_found_cached_and_none(self):
        self.serve(http_error(404))
        self.assertIsNone(tracker.Tracker(self.cfg).get("ABC-9"))
        self.assertTrue(self.cache_file()["ABC-9"]["notFound"])
        self.assertIsNone(tracker.Tracker(self.cfg).get("ABC-9"))
        self.assertEqual(len(self.urls), 1)

    def test_rate_limit_waits_then_succeeds(self):
        self.serve(http_error(429, **{"Retry-After": "2"}), {"name": "A", "text_content": ""})
        self.assertEqual(tracker.Tracker(self.cfg).get("ABC-1")["name"], "A")
        tracker.time.sleep.assert_any_call(2)

    def test_retries_then_fails_without_caching(self):
        self.serve(http_error(500), http_error(500), http_error(500))
        with self.assertRaisesRegex(RuntimeError, "ABC-1: tracker request failed after 2 retries: HTTP 500"):
            tracker.Tracker(self.cfg).get("ABC-1")
        self.assertFalse(os.path.exists(os.path.join(self.d.name, "out", "tracker-data-cache.json")))

    def test_refused_token_stops(self):
        self.serve(http_error(401))
        with self.assertRaisesRegex(SystemExit, "check the token"):
            tracker.Tracker(self.cfg).get("ABC-1")

    def test_refused_for_a_read_prefix_stops(self):
        self.serve(http_error(401))
        t = tracker.Tracker(self.cfg); t.cache["ABC-2"] = {"name": "n", "desc": "", "at": "x"}
        with self.assertRaisesRegex(SystemExit, "check the token"):
            t.get("ABC-1")

    def test_refused_for_an_unread_prefix_cached_as_not_found(self):
        self.serve(http_error(401))
        t = tracker.Tracker(self.cfg); t.cache["ABC-2"] = {"name": "n", "desc": "", "at": "x"}
        self.assertIsNone(t.get("TYPO-1"))
        self.assertEqual({k: v for k, v in self.cache_file()["TYPO-1"].items() if k != "at"}, {"notFound": True, "refused": True})
        self.assertIsNone(t.get("TYPO-1"))  # not asked again
        self.assertEqual(len(self.urls), 1)

    def test_unset_token_stops(self):
        os.environ.pop("TRK_TEST_TOKEN")
        with self.assertRaisesRegex(SystemExit, r"\$\{TRK_TEST_TOKEN\}, which is not set"):
            tracker.Tracker(self.cfg).get("ABC-1")

    def test_not_fetched(self):
        """Exempt prefixes, ticketless changes and a config without tracker.api get no tracker data."""
        self.serve()
        t = tracker.Tracker(self.cfg)
        self.assertIsNone(t.get("OPS-1"))
        self.assertIsNone(t.get("commit:abc"))
        del self.cfg["tracker"]["api"]
        self.assertIsNone(tracker.Tracker(self.cfg).get("ABC-1"))
        self.assertEqual(self.urls, [])

    def test_cache_path(self):
        self.assertEqual(tracker.cache_path(self.cfg), os.path.join(self.d.name, "out/tracker-data-cache.json"))
        self.cfg["paths"]["trackerCache"] = "out/clickup-data-cache.json"
        self.assertEqual(tracker.cache_path(self.cfg), os.path.join(self.d.name, "out/clickup-data-cache.json"))

    def test_field_and_expand(self):
        self.assertEqual(tracker.field({"a": {"b": "x"}}, "a.b"), "x")
        self.assertEqual(tracker.field({"a": None}, "a.b"), "")
        self.assertEqual(tracker.expand("Bearer ${TRK_TEST_TOKEN}"), "Bearer tok")
        self.assertEqual(tracker.expand("${TRK_UNSET_X:-d}"), "d")


if __name__ == "__main__":
    unittest.main()
