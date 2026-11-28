import json, os, sys, tempfile, unittest
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
import common


class UpdateDocTest(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.TemporaryDirectory()
        cfg = os.path.join(self.d.name, "config.json")
        json.dump({"paths": {"data": "out/changelog.json"}}, open(cfg, "w"))
        os.environ["CHANGELOG_CONFIG"] = cfg
        self.cfg = common.config()
        self.file = os.path.join(self.d.name, "out", "changelog.json")

    def tearDown(self):
        os.environ.pop("CHANGELOG_CONFIG", None)
        self.d.cleanup()

    def test_missing_file_is_empty(self):
        self.assertEqual(common.load_doc(self.cfg), {})

    def test_creates_file(self):
        common.update_doc(self.cfg, git={"entries": []})
        self.assertEqual(json.load(open(self.file)), {"git": {"entries": []}})

    def test_keeps_other_sections(self):
        common.update_doc(self.cfg, git={"v": 1}, ai={"A-1": {"desc": "x"}})
        common.update_doc(self.cfg, releases=[{"v": "4.0.0"}], entries=[])
        doc = common.load_doc(self.cfg)
        self.assertEqual(doc["ai"], {"A-1": {"desc": "x"}})
        self.assertEqual(doc["git"], {"v": 1})
        self.assertEqual(doc["releases"], [{"v": "4.0.0"}])

    def test_replaces_only_given_section(self):
        common.update_doc(self.cfg, git={"v": 1}, ai={"A-1": {}})
        common.update_doc(self.cfg, git={"v": 2})
        self.assertEqual(common.load_doc(self.cfg), {"git": {"v": 2}, "ai": {"A-1": {}}})


class CacheTest(unittest.TestCase):
    """The AI results live in their own file (paths.aiCache, default out/ai-data-cache.json), apart from the data file."""
    setUp, tearDown = UpdateDocTest.setUp, UpdateDocTest.tearDown

    def test_missing_cache_is_empty(self):
        self.assertEqual(common.load_cache(self.cfg), {})

    def test_default_path(self):
        self.assertEqual(common.cache_path(self.cfg), os.path.join(self.d.name, "out/ai-data-cache.json"))

    def test_configured_path(self):
        self.cfg["paths"]["aiCache"] = "ai/results.json"
        self.assertEqual(common.cache_path(self.cfg), os.path.join(self.d.name, "ai/results.json"))

    def test_saved_apart_from_data(self):
        common.update_doc(self.cfg, releases=[{"v": "4.0.0"}])
        common.save_cache(self.cfg, {"A-1": {"desc": "x", "title": "Fix A: y", "tags": ["api"]}})
        self.assertEqual(common.load_cache(self.cfg), {"A-1": {"desc": "x", "title": "Fix A: y", "tags": ["api"]}})
        self.assertNotIn("ai", common.load_doc(self.cfg))

    def test_survives_rebuilt_data_file(self):
        common.save_cache(self.cfg, {"A-1": {"desc": "x"}})
        common.update_doc(self.cfg, git={"v": 1})
        os.remove(self.file)  # data file deleted, then rebuilt from scratch
        common.update_doc(self.cfg, git={"v": 2})
        self.assertEqual(common.load_cache(self.cfg), {"A-1": {"desc": "x"}})


if __name__ == "__main__":
    unittest.main()
