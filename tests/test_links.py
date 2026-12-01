import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from repodiagram.links import LinkBuilder, github_template


class LinksTest(unittest.TestCase):
    def test_github_remote_forms(self):
        sha = "a" * 40
        expected = f"https://github.com/octo/demo/blob/{sha}/{{path}}#L{{line}}"
        for remote in ("https://github.com/octo/demo.git", "git@github.com:octo/demo.git",
                       "ssh://git@github.com/octo/demo", "https://github.com/octo/demo/"):
            with self.subTest(remote=remote):
                self.assertEqual(github_template(remote, sha), expected)
        self.assertIsNone(github_template("https://gitlab.com/octo/demo.git", sha))
        self.assertIsNone(github_template("https://user:token@github.com/octo/demo.git", sha))

    def test_fills_and_quotes_the_template(self):
        links = LinkBuilder("https://x.example/{commit}/{path}#L{line}", prefix="sub dir/", commit="abc")
        self.assertEqual(links("a b.py", 3), "https://x.example/abc/sub%20dir/a%20b.py#L3")
        self.assertIsNone(LinkBuilder(None)("a.py", 1))

    @unittest.skipUnless(shutil.which("git"), "git is not installed")
    def test_for_repo_uses_github_origin_and_subfolder(self):
        with tempfile.TemporaryDirectory() as tmp:
            git = ["git", "-C", tmp, "-c", "user.name=test", "-c", "user.email=test@example.com",
                   "-c", "commit.gpgsign=false", "-c", "core.hooksPath=/dev/null"]
            subprocess.run(["git", "init", "-q", tmp], check=True)
            Path(tmp, "pkg").mkdir()
            Path(tmp, "pkg", "a.py").write_text("x = 1\n")
            subprocess.run(git + ["add", "."], check=True)
            subprocess.run(git + ["commit", "-q", "-m", "init"], check=True)
            subprocess.run(git + ["remote", "add", "origin", "git@github.com:octo/demo.git"], check=True)
            sha = subprocess.run(["git", "-C", tmp, "rev-parse", "HEAD"], capture_output=True, text=True,
                                 check=True).stdout.strip()
            links = LinkBuilder.for_repo(Path(tmp, "pkg"))
        self.assertEqual(links("a.py", 1), f"https://github.com/octo/demo/blob/{sha}/pkg/a.py#L1")


if __name__ == "__main__":
    unittest.main()
