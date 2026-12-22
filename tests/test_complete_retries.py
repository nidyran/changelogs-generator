import contextlib, email.utils, http.client as http_client, io, json, os, sys, time, unittest, urllib.error
from unittest import mock
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
import enrich


def ok(text, model="m"):
    return io.BytesIO(json.dumps({"choices": [{"message": {"content": text}}], "model": model}).encode())


def http(code, **headers):
    return urllib.error.HTTPError("u", code, "err", {k.replace("_", "-"): v for k, v in headers.items()}, io.BytesIO(b"boom"))


class CompleteRetryTest(unittest.TestCase):
    def call(self, outcomes, stopped=False):
        def urlopen(req, timeout):
            o = outcomes.pop(0)
            if isinstance(o, BaseException): raise o
            return o
        self.waits = []
        with mock.patch("urllib.request.urlopen", side_effect=urlopen) as u, contextlib.redirect_stdout(io.StringIO()), \
                mock.patch.object(enrich.STOP, "wait", side_effect=lambda s: self.waits.append(s) or stopped):
            try:
                return enrich.complete("u", "m", "localhost:1/v1"), u.call_count
            except SystemExit as e:
                return e, u.call_count

    def test_first_try(self):
        self.assertEqual(self.call([ok("Done")]), (("Done", "m"), 1))

    def test_each_failure_kind_retried(self):
        r, n = self.call([http(400), urllib.error.URLError("down"), ok('{"User Safety": "safe"}'), ok("Done")])
        self.assertEqual((r, n), (("Done", "m"), 4))

    def test_requests_counted(self):
        """Every request sent is counted for the change's record (calls), and each failed one (retries)."""
        enrich.CALLS.sent = enrich.CALLS.failed = 0
        self.call([http(500), urllib.error.URLError("down"), ok("Done")])
        self.call([ok("Again")])
        self.assertEqual((enrich.CALLS.sent, enrich.CALLS.failed), (4, 2))

    def test_bad_reply_shape_retried(self):
        r, n = self.call([io.BytesIO(b"not json"), io.BytesIO(b'{"choices": []}'), ok("Done")])
        self.assertEqual((r, n), (("Done", "m"), 3))

    def test_retried_until_success(self):
        """No limit; the wait grows by 5 s up to MAX_WAIT."""
        r, n = self.call([http(429) for _ in range(50)] + [ok("Done")])
        self.assertEqual((r, n), (("Done", "m"), 51))
        self.assertEqual(self.waits[:3] + self.waits[-1:], [5, 10, 15, enrich.MAX_WAIT])

    def test_reply_cut_off_is_retried(self):
        r, n = self.call([http_client.IncompleteRead(b"{"), ok("Done")])
        self.assertEqual((r, n), (("Done", "m"), 2))

    def test_retry_after(self):
        """Seconds or a date; a past date or an unreadable value gives the usual wait, a very long one is cut."""
        date = email.utils.formatdate(time.time() + 100, usegmt=True)
        r, _ = self.call([http(429, Retry_After=v) for v in ("30", date, "Wed, 21 Oct 2015 07:28:00 GMT", "soon", "999999999999")] + [ok("Done")])
        self.assertEqual(r, ("Done", "m"))
        self.assertTrue(95 <= self.waits[1] <= 101, self.waits)
        self.assertEqual(self.waits[:1] + self.waits[2:], [30, 15, 20, enrich.MAX_RETRY_AFTER])

    def test_stop_ends_the_retries(self):
        r, n = self.call([http(429), ok("Done")], stopped=True)
        self.assertIsInstance(r, SystemExit)
        self.assertEqual(n, 1)


class LlmSettingsTest(unittest.TestCase):
    def test_defaults_when_missing_or_null(self):
        for v in (None,):
            self.assertEqual(enrich.setting(v, "temperature", float, 0, 2, 0.2), 0.2)
            self.assertEqual(enrich.setting(v, "maxTokens", int, 1, 10, 7), 7)

    def test_values_are_used(self):
        self.assertEqual(enrich.setting(0, "temperature", float, 0, 2, 0.2), 0.0)  # 0 is a value, not "missing"
        self.assertEqual(enrich.setting("0.7", "temperature", float, 0, 2, 0.2), 0.7)
        self.assertEqual(enrich.setting(512, "maxTokens", int, 1, 1000, 7), 512)

    def test_invalid_values_stop_the_run(self):
        for args in ((3, "temperature", float, 0, 2, 0.2), ("hot", "temperature", float, 0, 2, 0.2), (True, "temperature", float, 0, 2, 0.2),
                     (0, "maxTokens", int, 1, 1000, 7), (12.5, "maxTokens", int, 1, 1000, 7), (-5, "maxTokens", int, 1, 1000, 7)):
            with self.assertRaises(SystemExit, msg=args) as e:
                enrich.setting(*args)
            self.assertIn(f"llm.{args[1]}", str(e.exception))

    def test_request_carries_temperature_and_max_tokens(self):
        sent = []
        def urlopen(req, timeout):
            sent.append(json.loads(req.data))
            return ok("Done")
        with mock.patch("urllib.request.urlopen", side_effect=urlopen),              mock.patch.object(enrich, "TEMPERATURE", 0.55), mock.patch.object(enrich, "MAX_TOKENS", 321):
            enrich.complete("u", "m", "localhost:1/v1")
        self.assertEqual((sent[0]["temperature"], sent[0]["max_tokens"]), (0.55, 321))

    def test_request_carries_reasoning_effort_only_when_set(self):
        sent = []
        def urlopen(req, timeout):
            sent.append(json.loads(req.data))
            return ok("Done")
        with mock.patch("urllib.request.urlopen", side_effect=urlopen):
            with mock.patch.object(enrich, "REASONING_EFFORT", "none"):
                enrich.complete("u", "m", "localhost:1/v1")
            with mock.patch.object(enrich, "REASONING_EFFORT", None):
                enrich.complete("u", "m", "localhost:1/v1")
        self.assertEqual(sent[0]["reasoning_effort"], "none")
        self.assertNotIn("reasoning_effort", sent[1])

    def test_reasoning_effort_values(self):
        self.assertIsNone(enrich.reasoning_effort(None))
        for v in enrich.REASONING_EFFORTS:
            self.assertEqual(enrich.reasoning_effort(v), v)
        for v in ("off", "max", "", 0, True):
            with self.assertRaises(SystemExit, msg=v) as e:
                enrich.reasoning_effort(v)
            self.assertIn("llm.reasoningEffort", str(e.exception))

    def test_shipped_config_turns_reasoning_off(self):
        with open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "config.json"), encoding="utf-8") as f:
            self.assertEqual(json.load(f)["llm"]["reasoningEffort"], "none")

    def test_shipped_config_uses_defaults_when_keys_are_absent(self):
        self.assertEqual((enrich.DEFAULT_TEMPERATURE, enrich.DEFAULT_MAX_TOKENS), (0.4, 2048))


if __name__ == "__main__":
    unittest.main()
