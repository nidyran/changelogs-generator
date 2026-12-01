import io, json, os, sys, unittest, urllib.error
from unittest import mock
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
import enrich


def ok(text, model="m"):
    return io.BytesIO(json.dumps({"choices": [{"message": {"content": text}}], "model": model}).encode())


def http(code):
    return urllib.error.HTTPError("u", code, "err", {}, io.BytesIO(b"boom"))


class CompleteRetryTest(unittest.TestCase):
    def call(self, outcomes):
        def urlopen(req, timeout):
            o = outcomes.pop(0)
            if isinstance(o, BaseException): raise o
            return o
        with mock.patch("urllib.request.urlopen", side_effect=urlopen) as u, mock.patch("time.sleep"):
            try:
                return enrich.complete("u", "m", "localhost:1/v1"), u.call_count
            except SystemExit as e:
                return e, u.call_count

    def test_first_try(self):
        self.assertEqual(self.call([ok("Done")]), (("Done", "m"), 1))

    def test_each_failure_kind_retried(self):
        r, n = self.call([http(400), urllib.error.URLError("down"), ok('{"User Safety": "safe"}'), ok("Done")])
        self.assertEqual((r, n), (("Done", "m"), 4))

    def test_bad_reply_shape_retried(self):
        r, n = self.call([io.BytesIO(b"not json"), io.BytesIO(b'{"choices": []}'), ok("Done")])
        self.assertEqual((r, n), (("Done", "m"), 3))

    def test_gives_up_after_three_retries(self):
        r, n = self.call([http(500)] * 4)
        self.assertIsInstance(r, SystemExit)
        self.assertEqual(n, 1 + enrich.RETRIES)
        self.assertIn("after 3 retries", str(r))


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

    def test_shipped_config_uses_defaults_when_keys_are_absent(self):
        self.assertEqual((enrich.DEFAULT_TEMPERATURE, enrich.DEFAULT_MAX_TOKENS), (0.2, 2048))


if __name__ == "__main__":
    unittest.main()
