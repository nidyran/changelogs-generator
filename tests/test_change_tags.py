import os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
import enrich
from common import config

# the tag list is config (llm.changeTags); these tests use a fixed one so they hold for any config
TAGS = {k: "" for k in ("backend", "api", "message center", "node.js", "customer portal", "frontend")}


class FixedTags(unittest.TestCase):
    def setUp(self):
        self.orig = enrich.TAGS, enrich.MAX_TAGS
        enrich.TAGS, enrich.MAX_TAGS = TAGS, 3

    def tearDown(self):
        enrich.TAGS, enrich.MAX_TAGS = self.orig


class ParseTagsTest(FixedTags):
    def test_comma_list(self):
        self.assertEqual(enrich.parse_tags("backend, api"), ["backend", "api"])

    def test_reply_order_and_case(self):
        self.assertEqual(enrich.parse_tags("API and Backend"), ["api", "backend"])

    def test_prefix_punctuation_and_multiword(self):
        self.assertEqual(enrich.parse_tags("Tags: Node.js; Customer Portal."), ["node.js", "customer portal"])

    def test_unknown_words_ignored(self):
        self.assertEqual(enrich.parse_tags("admin console, backends, mobile"), [])
        self.assertEqual(enrich.parse_tags(""), [])
        self.assertEqual(enrich.parse_tags(None), [])

    def test_at_most_max_tags(self):
        self.assertEqual(enrich.parse_tags("backend, api, frontend, message center"), ["backend", "api", "frontend"])

    def test_each_tag_once(self):
        self.assertEqual(enrich.parse_tags("backend, backend, api"), ["backend", "api"])


class TagsConfigTest(unittest.TestCase):
    def test_tags_come_from_the_config(self):
        self.assertEqual(enrich.TAGS, config()["llm"].get("changeTags") or {})
        self.assertTrue(enrich.TAGS)

    def test_prompt_lists_every_tag(self):
        for k in enrich.TAGS:
            self.assertIn(f"- {k}: ", enrich.TAGS_SYSTEM)
        self.assertNotIn("{tags}", enrich.TAGS_SYSTEM)
        self.assertNotIn("{max}", enrich.TAGS_SYSTEM)


class ChangeTagsTest(FixedTags):
    def setUp(self):
        super().setUp()
        self.complete = enrich.complete

    def tearDown(self):
        enrich.complete = self.complete
        super().tearDown()

    def run_with(self, replies):
        calls = []
        def fake(user, model, base, system):
            calls.append((user, system)); return replies[len(calls) - 1], "m"
        enrich.complete = fake
        inp = {"messages": "abc1234 2026-01-02 fix(api): forward the X-App header", "mrs": [{"title": "API header"}]}
        return enrich.change_tags({"ti": "Fix API: the app header is forwarded", "t": "fix"}, inp, "m", "b"), calls

    def test_one_call_when_tags_found(self):
        (tags, _), calls = self.run_with(["api, backend"])
        self.assertEqual((tags, len(calls)), (["api", "backend"], 1))
        user, system = calls[0]
        self.assertEqual(system, enrich.TAGS_SYSTEM)
        self.assertIn("Commit messages:\nabc1234", user)
        self.assertIn("Merge request title: API header", user)
        self.assertIn("Title: Fix API: the app header is forwarded", user)

    def test_asked_again_when_none_found(self):
        (tags, _), calls = self.run_with(["the HTTP layer", "api"])
        self.assertEqual(tags, ["api"])
        self.assertIn("Your previous answer was: the HTTP layer", calls[1][0])

    def test_empty_when_second_reply_names_none(self):
        (tags, _), calls = self.run_with(["the HTTP layer", "still nothing"])
        self.assertEqual((tags, len(calls)), ([], 2))


class SwitchesTest(unittest.TestCase):
    def test_tags_on_by_default(self):
        self.assertEqual(enrich.configured_tags({"changeTags": TAGS}), TAGS)

    def test_tags_off(self):
        self.assertEqual(enrich.configured_tags({"changeTags": TAGS, "tags": False}), {})

    def test_no_change_tags(self):
        self.assertEqual(enrich.configured_tags({}), {})


if __name__ == "__main__":
    unittest.main()
