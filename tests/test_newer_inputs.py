import os, sys, tempfile, unittest
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
from common import newer_inputs


class NewerInputsTest(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.TemporaryDirectory()
        self.p = lambda n: os.path.join(self.d.name, n)

    def tearDown(self):
        self.d.cleanup()

    def touch(self, n, t):
        open(self.p(n), "w").close(); os.utime(self.p(n), (t, t))

    def test_up_to_date(self):
        self.touch("in", 100); self.touch("out", 200)
        self.assertEqual(newer_inputs(self.p("out"), [self.p("in")]), [])

    def test_input_newer(self):
        self.touch("a", 100); self.touch("b", 300); self.touch("out", 200)
        self.assertEqual(newer_inputs(self.p("out"), [self.p("a"), self.p("b")]), [self.p("b")])

    def test_output_missing(self):
        self.touch("in", 100)
        self.assertEqual(newer_inputs(self.p("out"), [self.p("in")]), [self.p("in")])

    def test_missing_input_ignored(self):
        self.touch("out", 200)
        self.assertEqual(newer_inputs(self.p("out"), [self.p("nope")]), [])


if __name__ == "__main__":
    unittest.main()
