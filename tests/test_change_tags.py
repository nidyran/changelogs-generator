import os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
import enrich


class ParseTagsTest(unittest.TestCase):
    def setUp(self):
        self.orig = enrich.TAGS, enrich.MAX_TAGS
        enrich.TAGS = {k: "" for k in ("backend", "gateway", "message center", "flowable", "bankerise studio", "form.io",
                                       "customer service agent", "ebanking")}
        enrich.MAX_TAGS = 3

    def tearDown(self):
        enrich.TAGS, enrich.MAX_TAGS = self.orig

    def test_comma_list(self):
        self.assertEqual(enrich.parse_tags("backend, gateway"), ["backend", "gateway"])

    def test_reply_order_and_case(self):
        self.assertEqual(enrich.parse_tags("Gateway and Backend"), ["gateway", "backend"])

    def test_prefix_punctuation_and_multiword(self):
        self.assertEqual(enrich.parse_tags("Tags: Form.io; Customer Service Agent."), ["form.io", "customer service agent"])

    def test_unknown_words_ignored(self):
        self.assertEqual(enrich.parse_tags("admin console, backends, mobile"), [])
        self.assertEqual(enrich.parse_tags(""), [])
        self.assertEqual(enrich.parse_tags(None), [])

    def test_at_most_max_tags(self):
        self.assertEqual(enrich.parse_tags("backend, gateway, flowable, ebanking"), ["backend", "gateway", "flowable"])

    def test_each_tag_once(self):
        self.assertEqual(enrich.parse_tags("backend, backend, gateway"), ["backend", "gateway"])


class TagsConfigTest(unittest.TestCase):
    def test_config_lists_the_tags(self):
        self.assertEqual(list(enrich.TAGS), ["backend", "gateway", "message center", "flowable", "bankerise studio", "form.io",
                                             "customer service agent", "ebanking"])

    def test_prompt_lists_every_tag(self):
        for k in enrich.TAGS:
            self.assertIn(f"- {k}: ", enrich.TAGS_SYSTEM)
        self.assertNotIn("{tags}", enrich.TAGS_SYSTEM)
        self.assertNotIn("{max}", enrich.TAGS_SYSTEM)


class ChangeTagsTest(unittest.TestCase):
    def setUp(self):
        self.orig = enrich.complete

    def tearDown(self):
        enrich.complete = self.orig

    def run_with(self, replies):
        calls = []
        def fake(user, model, base, system):
            calls.append((user, system)); return replies[len(calls) - 1], "m"
        enrich.complete = fake
        inp = {"messages": "abc1234 2026-01-02 fix(gateway): forward the X-App header", "mrs": [{"title": "Gateway header"}]}
        return enrich.change_tags({"ti": "Fix Gateway: the app header is forwarded", "t": "fix"}, inp, "m", "b"), calls

    def test_one_call_when_tags_found(self):
        (tags, _), calls = self.run_with(["gateway, backend"])
        self.assertEqual((tags, len(calls)), (["gateway", "backend"], 1))
        user, system = calls[0]
        self.assertEqual(system, enrich.TAGS_SYSTEM)
        self.assertIn("Commit messages:\nabc1234", user)
        self.assertIn("Merge request title: Gateway header", user)
        self.assertIn("Title: Fix Gateway: the app header is forwarded", user)

    def test_asked_again_when_none_found(self):
        (tags, _), calls = self.run_with(["the API layer", "gateway"])
        self.assertEqual(tags, ["gateway"])
        self.assertIn("Your previous answer was: the API layer", calls[1][0])

    def test_empty_when_second_reply_names_none(self):
        (tags, _), calls = self.run_with(["the API layer", "still nothing"])
        self.assertEqual((tags, len(calls)), ([], 2))


if __name__ == "__main__":
    unittest.main()
