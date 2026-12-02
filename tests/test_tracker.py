import contextlib, email.message, io, json, os, sys, tempfile, unittest, urllib.error
from unittest import mock
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
import tracker

API = {"url": "https://tracker.test/task/{id}?x=1", "headers": {"Authorization": "${TRK_TEST_TOKEN}"}, "name": "name"}


def reply(obj):
    r = io.BytesIO(json.dumps(obj).encode()); r.__enter__ = lambda *a: r; r.__exit__ = lambda *a: None
    return r


def http_error(code, **headers):
    h = email.message.Message()
    for k, v in headers.items(): h[k] = v
    return urllib.error.HTTPError("u", code, "x", h, io.BytesIO(b"err"))


class TrackerTest(unittest.TestCase):
    """Ticket titles from the tracker's REST API (tracker.api), cached in paths.trackerCache as {ID: title}."""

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

    def write_cache(self, obj):
        os.makedirs(os.path.join(self.d.name, "out"), exist_ok=True)
        json.dump(obj, open(os.path.join(self.d.name, "out", "tracker-data-cache.json"), "w", encoding="utf-8"))

    def test_fetches_title_and_caches_only_it(self):
        self.serve({"name": " Fix login ", "text_content": "Users could not log in.", "other": 1})
        self.assertEqual(tracker.Tracker(self.cfg).get("ABC-1"), "Fix login")
        self.assertEqual(self.urls, [("https://tracker.test/task/ABC-1?x=1", "tok")])
        self.assertEqual(self.cache_file(), {"ABC-1": "Fix login"})

    def test_cached_ticket_not_fetched_again_and_needs_no_token(self):
        self.serve({"name": "A"})
        tracker.Tracker(self.cfg).get("ABC-1")
        os.environ.pop("TRK_TEST_TOKEN")
        self.assertEqual(tracker.Tracker(self.cfg).get("ABC-1"), "A")  # from the file, no request
        self.assertEqual(len(self.urls), 1)

    def test_dotted_path(self):
        self.cfg["tracker"]["api"]["name"] = "fields.summary"
        self.serve({"fields": {"summary": "S", "description": "D"}})
        self.assertEqual(tracker.Tracker(self.cfg).get("ABC-1"), "S")

    def test_not_found_or_empty_title_cached_as_null(self):
        self.serve(http_error(404), {"name": "  "})
        t = tracker.Tracker(self.cfg)
        self.assertIsNone(t.get("ABC-9"))
        self.assertIsNone(t.get("ABC-8"))
        self.assertEqual(self.cache_file(), {"ABC-9": None, "ABC-8": None})
        self.assertIsNone(tracker.Tracker(self.cfg).get("ABC-9"))
        self.assertEqual(len(self.urls), 2)

    def test_legacy_entries_read_as_their_title(self):
        """A cache written before (name, desc, at / notFound) still gives the titles, without a request."""
        self.write_cache({"ABC-1": {"name": "Old name", "desc": "d", "at": "x"}, "ABC-2": {"notFound": True, "at": "x"},
                          "ABC-3": {"name": "", "desc": "d"}, "ABC-4": "New"})
        self.serve()
        self.assertEqual(tracker.load_titles(self.cfg), {"ABC-1": "Old name", "ABC-2": None, "ABC-3": None, "ABC-4": "New"})
        self.assertEqual(tracker.Tracker(self.cfg).get("ABC-1"), "Old name")
        self.assertEqual(self.urls, [])

    def test_saving_rewrites_legacy_entries_as_titles(self):
        self.write_cache({"ABC-1": {"name": "Old", "desc": "d", "at": "x"}})
        self.serve({"name": "B"})
        tracker.Tracker(self.cfg).get("ABC-2")
        self.assertEqual(self.cache_file(), {"ABC-1": "Old", "ABC-2": "B"})

    def test_rate_limit_waits_then_succeeds(self):
        self.serve(http_error(429, **{"Retry-After": "2"}), {"name": "A"})
        self.assertEqual(tracker.Tracker(self.cfg).get("ABC-1"), "A")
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
        t = tracker.Tracker(self.cfg); t.cache["ABC-2"] = "n"
        with self.assertRaisesRegex(SystemExit, "check the token"):
            t.get("ABC-1")

    def test_refused_for_an_unread_prefix_cached_as_null(self):
        self.serve(http_error(401))
        t = tracker.Tracker(self.cfg); t.cache["ABC-2"] = "n"
        self.assertIsNone(t.get("TYPO-1"))
        self.assertIsNone(self.cache_file()["TYPO-1"])
        self.assertIsNone(t.get("TYPO-1"))  # not asked again
        self.assertEqual(len(self.urls), 1)

    def test_unset_token_stops(self):
        os.environ.pop("TRK_TEST_TOKEN")
        with self.assertRaisesRegex(SystemExit, r"\$\{TRK_TEST_TOKEN\}, which is not set"):
            tracker.Tracker(self.cfg).get("ABC-1")

    def test_not_fetched(self):
        """Exempt prefixes, ticketless changes and a config without tracker.api get no title."""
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


class FetchTitlesTest(TrackerTest):
    """fetch_titles: what fetch.py calls with the ticket IDs of the commits."""

    def run_fetch(self, ids):
        with contextlib.redirect_stdout(io.StringIO()) as out:
            done = tracker.fetch_titles(self.cfg, ids)
        return done, out.getvalue()

    def test_loads_only_uncached_wanted_ids_once(self):
        self.write_cache({"ABC-1": "cached"})
        self.serve({"name": "Two"}, http_error(404))
        done, _ = self.run_fetch(["ABC-1", "ABC-2", "ABC-2", "OPS-3", "ABC-4"])
        self.assertEqual(done, dict(loaded=1, notFound=1, failed=0, stopped=None))
        self.assertEqual(sorted(u for u, _ in self.urls), ["https://tracker.test/task/ABC-2?x=1", "https://tracker.test/task/ABC-4?x=1"])
        self.assertEqual(self.cache_file(), {"ABC-1": "cached", "ABC-2": "Two", "ABC-4": None})

    def test_failed_request_reported_and_run_goes_on(self):
        self.cfg["llm"]["retries"] = 0
        self.serve(http_error(500))
        done, out = self.run_fetch(["ABC-1"])
        self.assertEqual(done, dict(loaded=0, notFound=0, failed=1, stopped=None))
        self.assertIn("ABC-1: tracker request failed", out)

    def test_unset_or_refused_token_stops_the_loading_not_the_run(self):
        """Titles only add to the prompts: fetch goes on without them."""
        os.environ.pop("TRK_TEST_TOKEN")
        self.serve()
        done, out = self.run_fetch(["ABC-1", "ABC-2"])
        self.assertRegex(done.pop("stopped"), r"\$\{TRK_TEST_TOKEN\}, which is not set")
        self.assertEqual(done, dict(loaded=0, notFound=0, failed=0))
        self.assertIn("going on without the titles", out)
        os.environ["TRK_TEST_TOKEN"] = "bad"
        self.cfg["tracker"]["api"]["workers"] = 1
        self.serve(http_error(401))
        done, out = self.run_fetch(["ABC-1", "ABC-2"])
        self.assertIn("check the token", done["stopped"])
        self.assertEqual(len(self.urls), 1)  # the second ticket is not asked

    def test_no_api_no_request(self):
        del self.cfg["tracker"]["api"]
        self.serve()
        done, out = self.run_fetch(["ABC-1"])
        self.assertEqual(done, dict(loaded=0, notFound=0, failed=0, stopped=None))
        self.assertIn("no tracker.api", out)
        self.assertEqual(self.urls, [])


if __name__ == "__main__":
    unittest.main()
