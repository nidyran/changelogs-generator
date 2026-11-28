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


if __name__ == "__main__":
    unittest.main()
