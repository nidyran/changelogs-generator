import json, os, sys, tempfile, unittest
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
import common


class Base(unittest.TestCase):
    """A config file in a temporary folder, with paths.changes set."""

    def setUp(self):
        self.d = tempfile.TemporaryDirectory()
        cfg = os.path.join(self.d.name, "config.json")
        with open(cfg, "w") as f:
            json.dump({"paths": {"changes": "out/changes.json"}}, f)
        os.environ["CHANGELOG_CONFIG"] = cfg
        self.cfg = common.config()
        self.file = os.path.join(self.d.name, "out", "changes.json")

    def tearDown(self):
        os.environ.pop("CHANGELOG_CONFIG", None)
        self.d.cleanup()

    def read(self):
        with open(self.file) as f:
            return json.load(f)


class UpdateDocTest(Base):
    def test_missing_file_is_empty(self):
        self.assertEqual(common.load_doc(self.cfg), {})

    def test_creates_file(self):
        common.update_doc(self.cfg, entries=[])
        self.assertEqual(self.read(), {"entries": []})

    def test_keeps_other_sections(self):
        common.update_doc(self.cfg, meta={"v": 1}, ai={"A-1": {"desc": "x"}})
        common.update_doc(self.cfg, releases=[{"v": "4.0.0"}], entries=[])
        doc = common.load_doc(self.cfg)
        self.assertEqual(doc["ai"], {"A-1": {"desc": "x"}})
        self.assertEqual(doc["meta"], {"v": 1})
        self.assertEqual(doc["releases"], [{"v": "4.0.0"}])

    def test_replaces_only_given_section(self):
        common.update_doc(self.cfg, meta={"v": 1}, ai={"A-1": {}})
        common.update_doc(self.cfg, meta={"v": 2})
        self.assertEqual(common.load_doc(self.cfg), {"meta": {"v": 2}, "ai": {"A-1": {}}})


class DefaultPathsTest(Base):
    """paths.raw, paths.changes and paths.trackerCache have defaults; an older config with only paths.data still works."""

    def test_defaults(self):
        cfg = dict(self.cfg, paths={"data": "out/changelog.json"})
        for key, rel in (("raw", "out/raw-data.json"), ("changes", "out/changes.json"), ("trackerCache", "out/tracker-data-cache.json")):
            self.assertEqual(common.path(cfg, key), os.path.join(self.d.name, rel), key)

    def test_configured_path_wins(self):
        cfg = dict(self.cfg, paths={"raw": "data/raw.json"})
        self.assertEqual(common.path(cfg, "raw"), os.path.join(self.d.name, "data/raw.json"))

    def test_load_raw(self):
        self.assertEqual(common.load_raw(self.cfg), {})
        os.makedirs(os.path.join(self.d.name, "out"))
        with open(os.path.join(self.d.name, "out", "raw-data.json"), "w") as f:
            json.dump({"commits": {"a": {}}}, f)
        self.assertEqual(common.load_raw(self.cfg), {"commits": {"a": {}}})


class AiFileTest(Base):
    """AI-01..04: the AI results live in paths.ai (out/ai-data.jsonl), one JSON line per change; changes.json has none."""

    def write_ai(self, text):
        os.makedirs(os.path.join(self.d.name, "out"), exist_ok=True)
        with open(os.path.join(self.d.name, "out", "ai-data.jsonl"), "w", encoding="utf-8") as f:
            f.write(text)

    def test_no_cache_helpers(self):
        for name in ("cache_path", "load_cache", "save_cache"):
            self.assertFalse(hasattr(common, name), name)

    def test_default_path(self):
        self.assertEqual(os.path.normpath(common.path(self.cfg, "ai")), os.path.join(self.d.name, "out", "ai-data.jsonl"))

    def test_missing_file_is_empty(self):
        self.assertEqual(common.load_ai(self.cfg), {})

    def test_later_lines_add_to_a_change_and_cut_lines_are_skipped(self):
        self.write_ai('{"id": "A-1", "desc": "x", "tags": ["api"]}\n{"id": "commit:abc", "desc": "y"}\n'
                      '{"id": "A-1", "title": "Fix A: z"}\nnot json\n{"desc": "no id"}\n{"id": "B-2", "desc": "cut')
        self.assertEqual(common.load_ai(self.cfg), {"A-1": {"desc": "x", "tags": ["api"], "title": "Fix A: z"}, "commit:abc": {"desc": "y"}})

    def test_process_drops_an_old_ai_section(self):
        common.update_doc(self.cfg, releases=[{"v": "4.0.0"}], ai={"A-1": {"desc": "x"}})  # written by an older version
        common.update_doc(self.cfg, drop=("ai",), meta={}, releases=[{"v": "4.0.1"}], entries=[], review={}, sources={})  # what process writes
        self.assertNotIn("ai", common.load_doc(self.cfg))


if __name__ == "__main__":
    unittest.main()
