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


if __name__ == "__main__":
    unittest.main()
