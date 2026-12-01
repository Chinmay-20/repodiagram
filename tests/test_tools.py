import tempfile
import unittest
from pathlib import Path

from repodiagram.tools import MAX_READ_LINES, RepoTools, ToolError
from tests.helpers import SHOP


class ListDirTest(unittest.TestCase):
    def test_folders_first_and_ignored_folders_skipped(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "src").mkdir()
            (root / "src" / "app.py").write_text("x = 1\n")
            (root / "node_modules" / "lib").mkdir(parents=True)
            (root / "README.md").write_text("hi\n")
            text = RepoTools(root).list_dir(".", 2)
        self.assertEqual(text.splitlines(), ["./", "src/", "  app.py", "README.md"])

    def test_depth_one_does_not_descend(self):
        text = RepoTools(SHOP).list_dir(".", 1)
        self.assertIn("shop/", text)
        self.assertNotIn("cli.py", text)


class ReadFileTest(unittest.TestCase):
    def test_numbers_lines(self):
        text = RepoTools(SHOP).read_file("shop/orders.py", 7, 8)
        self.assertEqual(text.splitlines(), [
            "shop/orders.py (lines 7-8 of 9)",
            "7| def place_order(item, quantity):",
            "8|     total = price_for(item) * quantity",
        ])

    def test_caps_long_reads(self):
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, "big.txt").write_text("".join(f"line {n}\n" for n in range(1, 401)))
            text = RepoTools(tmp).read_file("big.txt")
        self.assertIn(f"lines 1-{MAX_READ_LINES} of 400", text)
        self.assertIn(f"start_line={MAX_READ_LINES + 1}", text)

    def test_line_past_end_is_an_error(self):
        with self.assertRaises(ToolError):
            RepoTools(SHOP).read_file("shop/pricing.py", 50)

    def test_refuses_binary_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, "x.bin").write_bytes(b"\x00\x01\x02")
            with self.assertRaises(ToolError):
                RepoTools(tmp).read_file("x.bin")


class GrepTest(unittest.TestCase):
    def test_finds_definition(self):
        self.assertEqual(RepoTools(SHOP).grep(r"def place_order"),
                         "shop/orders.py:7: def place_order(item, quantity):")

    def test_glob_filters_files(self):
        tools = RepoTools(SHOP)
        self.assertEqual(tools.grep("Shop", glob="*.py"), "no matches")
        self.assertIn("README.md:1:", tools.grep("Shop", glob="*.md"))

    def test_bad_regex_is_an_error(self):
        with self.assertRaises(ToolError):
            RepoTools(SHOP).grep("(unclosed")


class PathSafetyTest(unittest.TestCase):
    def test_refuses_paths_outside_root(self):
        tools = RepoTools(SHOP)
        for path in ("../README.md", "/etc/passwd", "~/x", "shop/../../README.md"):
            with self.subTest(path=path), self.assertRaises(ToolError):
                tools.read_file(path)

    def test_refuses_symlink_that_leaves_root(self):
        with tempfile.TemporaryDirectory() as tmp:
            outside = Path(tmp, "secret.txt")
            outside.write_text("token=abc\n")
            root = Path(tmp, "repo")
            root.mkdir()
            (root / "link.txt").symlink_to(outside)
            tools = RepoTools(root)
            with self.assertRaises(ToolError):
                tools.read_file("link.txt")
            self.assertEqual(tools.grep("token"), "no matches")


class CallTest(unittest.TestCase):
    def test_dispatch_and_bad_input(self):
        tools = RepoTools(SHOP)
        self.assertIn("def price_for", tools.call("read_file", {"path": "shop/pricing.py"}))
        with self.assertRaises(ToolError):
            tools.call("delete_file", {})
        with self.assertRaises(ToolError):
            tools.call("read_file", {"path": "shop/pricing.py", "start_line": "first"})


class LineNumberTest(unittest.TestCase):
    """Line numbers must match editors and GitHub, which split on newlines only."""

    def test_unusual_line_breaks_do_not_shift_line_numbers(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            # A form feed, a Unicode line separator and a Windows line ending before the function.
            form_feed, line_separator = chr(0x0C), chr(0x2028)
            text = f"x = 1\r\n# part two{form_feed}\ns = 'a{line_separator}b'\ndef target():\n    pass\n"
            (root / "a.py").write_bytes(text.encode())
            tools = RepoTools(root)
            lines = tools.lines("a.py")
            self.assertEqual(len(lines), 5)
            self.assertEqual(lines[0], "x = 1")
            self.assertEqual(lines[3], "def target():")
            self.assertIn("4| def target():", tools.read_file("a.py"))
            self.assertIn("a.py:4: def target():", tools.grep("def target"))

    def test_last_line_without_newline_and_empty_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "a.py").write_text("one\ntwo")
            (root / "b.py").write_text("")
            (root / "c.py").write_text("one\n\n")
            tools = RepoTools(root)
            self.assertEqual(tools.lines("a.py"), ["one", "two"])
            self.assertEqual(tools.lines("b.py"), [])
            self.assertEqual(tools.lines("c.py"), ["one", ""])


if __name__ == "__main__":
    unittest.main()
