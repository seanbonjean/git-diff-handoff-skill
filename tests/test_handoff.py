"""Run the two CLI entry points against disposable, synthetic Git objects."""

import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest
import zlib


SKILL = Path(__file__).resolve().parents[1]
CODE = "src/labels.py"
CONFIG = "配置/导出 设置.ini"
APP_BEFORE = {
    CODE: """def display_label(value):
    return value.strip()


def export_label(value):
    return value.strip()
""",
    CONFIG: """[preview]
delimiter = ,
encoding = utf-8

[export]
delimiter = ,
encoding = utf-8
""",
}
APP_AFTER = {
    CODE: """def display_label(value):
    return value.strip()


def export_label(value):
    return value.strip().lower()
""",
    CONFIG: """[preview]
delimiter = ,
encoding = utf-8

[export]
delimiter = |
encoding = utf-8
""",
}
PAPER = "稿件/卡片 计数.tex"
ORIGINAL = r"""\documentclass{article}
\begin{document}
\section{Preparation}
Record the count as $n$.
Label each tray.

\section{Counting}
Record the count as $n$.
Count the blue cards first.
Keep each tray on the table.
Use the draft form.
Save the signed form.
\end{document}
"""
TARGET = r"""\documentclass{article}
\begin{document}
\section{Preparation}
Record the count as $n$.
Label each tray.

\section{Counting}
Record the count for tray $i$ as $n_i$.
Count the blue cards first.
Count the white cards separately.
Keep each tray on the table.
Save the signed form.
\end{document}
"""
PATCH = """--- a/example.tex
+++ b/example.tex
@@ -2,2 +2,3 @@
 上一行
-Red.
+Blue.
+Green.
"""


def fixture(root: Path) -> None:
    """Populate a fresh temporary root with a standalone repository and a dirty worktree."""
    # Write only disposable fixture bytes. All Git processes in the suite are readers.
    # 只在临时目录构造合成样本，整个测试中的 Git 进程均只读。
    metadata = root / ".git"
    heads = metadata / "refs" / "heads"
    heads.mkdir(parents=True)
    (metadata / "HEAD").write_bytes(b"ref: refs/heads/target\n")
    (metadata / "config").write_bytes(b"[core]\n\trepositoryformatversion = 0\n")

    def store(kind: str, data: bytes) -> str:
        """Store Git object payload data of type kind and return its fixture ID."""
        raw = f"{kind} {len(data)}\0".encode() + data
        oid = hashlib.sha1(raw).hexdigest()
        path = metadata / "objects" / oid[:2] / oid[2:]
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(zlib.compress(raw))
        return oid

    def tree(files: dict[str, bytes]) -> str:
        """Encode the relative paths and blob contents in files as a Git tree."""
        entries = {}
        subtrees = {}
        for path, content in files.items():
            name, separator, tail = path.partition("/")
            if separator:
                subtrees.setdefault(name, {})[tail] = content
            else:
                entries[name] = b"100644 " + name.encode() + b"\0" + bytes.fromhex(store("blob", content))
        for name, children in subtrees.items():
            entries[name + "/"] = b"40000 " + name.encode() + b"\0" + bytes.fromhex(tree(children))
        return store("tree", b"".join(entries[key] for key in sorted(entries)))

    def version(name: str, files: dict[str, bytes], *parents: str) -> str:
        """Expose files as synthetic revision name with parents giving its history."""
        identity = "Example <example@example.invalid> 1700000000 +0000"
        header = f"tree {tree(files)}\n" + "".join(f"parent {oid}\n" for oid in parents)
        oid = store("commit", f"{header}author {identity}\ncommitter {identity}\n\n{name}\n".encode())
        (heads / name).write_bytes(oid.encode() + b"\n")
        return oid

    stable = {"notes.md": b"# Notes\n", "old name.txt": "第一行\n第二行\n".encode()}
    start = version("confirmed", {PAPER: ORIGINAL.encode(), **stable})
    draft = ORIGINAL.replace("$n$", "$n_0$").replace("Label each tray.", "Temporary.")
    interim = version("interim", {PAPER: draft.encode(), **stable}, start)
    tip = version("target", {PAPER: TARGET.encode(), **stable}, interim)
    extras = {
        PAPER: TARGET.encode(), "改名 后.txt": stable["old name.txt"],
        "new [a].md": "# 标题\r\n保留  两个空格\t\n无尾换行".encode(),
        "binary.dat": b"\x00\xff", "legacy.txt": b"\xff\xfa", "blank.txt": b"",
    }
    extra = version("supplement", extras, tip)
    version("merge", extras, tip, extra)
    v1 = version("v1", {name: text.encode() for name, text in APP_BEFORE.items()})
    version("v2", {name: text.encode() for name, text in APP_AFTER.items()}, v1)
    (metadata / "refs" / "tags").mkdir()
    (metadata / "refs" / "tags" / "shared").write_bytes(tip.encode() + b"\n")
    (heads / "shared").write_bytes(v1.encode() + b"\n")
    notes = {"重复.txt": b"x\n" * 20, "list.md": b"Body\n", "space.txt": b"  Alpha\t\r\n"}
    previous = version("notes-before", notes)
    version("notes-after", {
        "重复.txt": b"x\n" * 21, "list.md": b"Start\nBody\nEnd\n", "space.txt": b"  Alpha\t",
    }, previous)
    (root / PAPER).parent.mkdir()
    (root / PAPER).write_bytes(b"Local unsaved draft.\n")


def run(script: str, *args: str, stdin: bytes = b"", success: bool = True) -> dict:
    """Exercise script with CLI args and stdin bytes, expecting success or a clean failure."""
    result = subprocess.run(
        [sys.executable, "-B", "-X", "utf8", SKILL / "scripts" / script, *args],
        input=stdin, capture_output=True,
    )
    if success:
        if result.returncode:
            raise AssertionError(result.stderr.decode("utf-8", "replace"))
        return json.loads(result.stdout)
    if result.returncode != 2 or result.stdout or b"Traceback" in result.stderr:
        raise AssertionError(result)
    return {}


class Handoff(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        """Give cls a temporary fixture, removed automatically after all tests."""
        workspace = tempfile.TemporaryDirectory()
        cls.addClassCleanup(workspace.cleanup)
        cls.root = Path(workspace.name)
        fixture(cls.root)

    def extract(self, *args: str, success: bool = True) -> dict:
        """Run the extractor in this case's fixture using args and the expected success flag."""
        return run("extract.py", "--repo", str(self.root), *args, success=success)

    def test_net_changes_and_unique_anchor(self) -> None:
        baseline = {p: p.read_bytes() for p in self.root.rglob("*") if p.is_file()}
        result = self.extract("--base", "confirmed", "--tip", "target", "--file", PAPER, "--snapshots")
        self.assertEqual(baseline, {p: p.read_bytes() for p in self.root.rglob("*") if p.is_file()})
        paper, = result["files"]
        self.assertEqual((paper["original"], paper["target"]), (ORIGINAL, TARGET))
        edits = paper["edits"]
        self.assertEqual([item["kind"] for item in edits], ["replace", "insert", "delete"])
        self.assertEqual([item["old_line"] for item in edits], [8, 10, 11])
        self.assertEqual(ORIGINAL.count(edits[0]["old"]), 2)
        for item in edits:
            self.assertEqual(ORIGINAL.count(item["anchor"]["text"]), 1)
        self.assertEqual(edits[1]["old"], "")
        self.assertEqual(edits[2]["new"], "")
        self.assertNotIn("Temporary.", str(result))
        self.assertNotIn("n_0", str(result))

    def test_commit_and_root(self) -> None:
        paper, = self.extract("--commit", "HEAD", "--snapshots")["files"]
        self.assertIn("Temporary.", paper["original"])
        self.assertEqual(paper["target"], TARGET)
        result = self.extract("--commit", "confirmed", "--file", PAPER)
        self.assertIsNone(result["base"])
        self.assertEqual(result["files"][0]["edits"][0]["new"], ORIGINAL)

    def test_multiple_files_and_binary(self) -> None:
        files = self.extract("--commit", "supplement", "--snapshots")["files"]
        indexed = {item["new_path"] or item["old_path"]: item for item in files}
        self.assertEqual(len(indexed), 6)
        for path in ("binary.dat", "legacy.txt"):
            self.assertIn("人工核对", indexed[path]["review"])
            self.assertNotIn("edits", indexed[path])
        self.assertEqual(indexed["notes.md"]["edits"][0]["old"], "# Notes\n")
        self.assertIsNone(indexed["notes.md"]["target"])
        self.assertEqual(indexed["blank.txt"]["edits"], [])
        self.assertEqual(indexed["blank.txt"]["target"], "")
        self.assertIsNone(indexed["blank.txt"]["original"])
        text = indexed["new [a].md"]["edits"][0]["new"]
        self.assertEqual(text, "# 标题\r\n保留  两个空格\t\n无尾换行")

    def test_rename_and_literal_paths(self) -> None:
        for path in ("old name.txt", "改名 后.txt"):
            files = self.extract("--commit", "supplement", "--file", path, "--file", "new [a].md")["files"]
            self.assertEqual(len(files), 2)
            rename, = [item for item in files if item["status"] == "R100"]
            self.assertEqual((rename["old_path"], rename["new_path"]), ("old name.txt", "改名 后.txt"))
            self.assertEqual(rename["edits"], [])

    def test_no_difference(self) -> None:
        self.assertEqual(self.extract("--base", "HEAD", "--tip", "target")["files"], [])
        result = self.extract("--commit", "target", "--file", "notes.md")
        self.assertEqual((result["files"], result["unchanged"]), ([], ["notes.md"]))

    def test_plain_text_boundaries(self) -> None:
        files = self.extract("--commit", "notes-after")["files"]
        edits = {item["old_path"]: item["edits"] for item in files}
        self.assertIsNone(edits["重复.txt"][0]["anchor"])
        first, last = edits["list.md"]
        self.assertEqual((first["old_line"], first["new"], first["after"]), (1, "Start\n", "Body\n"))
        self.assertEqual((last["old_line"], last["new"], last["before"]), (2, "End\n", "Body\n"))
        newline, = edits["space.txt"]
        self.assertEqual((newline["old"], newline["new"]), ("  Alpha\t\r\n", "  Alpha\t"))

    def test_invalid_or_ambiguous_scope(self) -> None:
        for args in ((), ("--base", "target"), ("--commit", "missing"), ("--commit", "merge"),
                     ("--commit", "shared"), ("--base", "v1", "--tip", "shared"),
                     ("--commit", "target", "--file", "missing.tex"), ("--commit=--help",)):
            with self.subTest(args=args):
                self.extract(*args, success=False)
        self.assertEqual(self.extract("--base", "supplement", "--tip", "merge")["files"], [])
        self.assertEqual(self.extract("--base", "refs/heads/shared", "--tip", "v1")["files"], [])

    def test_git_generated_patches(self) -> None:
        command = ["git", "--no-pager", "--no-optional-locks", "-c", "core.fsmonitor=false",
                   "diff", "--no-ext-diff", "--no-textconv", "--no-color"]
        unified = subprocess.check_output([*command, "v1", "v2", "--"], cwd=self.root)
        self.assertEqual(len(run("check_patch.py", stdin=unified)["hunks"]), 2)
        self.assertEqual(run("check_patch.py", stdin=unified[:-12])["status"], "人工核对")
        word = subprocess.check_output([*command, "--word-diff=plain", "confirmed", "target", "--"],
                                       cwd=self.root)
        self.assertEqual(run("check_patch.py", stdin=word)["status"], "人工核对")
        paper, = self.extract("--base", "confirmed", "--tip", "target", "--snapshots")["files"]
        self.assertEqual(paper["target"], TARGET)

    def test_patch_counts_and_no_newline(self) -> None:
        patch = PATCH + "@@ -8 +9 @@\n-end\n+END\n\\ No newline at end of file\n"
        hunks = run("check_patch.py", stdin=patch.encode())["hunks"]
        self.assertEqual([(h["removed_lines"], h["added_lines"]) for h in hunks], [(1, 2), (1, 1)])

    def test_ambiguous_patches(self) -> None:
        for patch in ("", PATCH[:-7], PATCH.rstrip(), PATCH.replace("Green.", "Gr\neen."),
                      PATCH + "+Extra\n", PATCH.replace("-Red.", "[-Red.-]{+Blue.+}"),
                      "\x1b[32mBlue\x1b[0m\n", PATCH + "~\n", "Binary files a and b differ\n"):
            with self.subTest(patch=patch):
                self.assertEqual(run("check_patch.py", stdin=patch.encode())["status"], "人工核对")
        self.assertEqual(run("check_patch.py", "--word-diff", stdin=PATCH.encode())["status"], "人工核对")

    def test_code_and_config_report(self) -> None:
        report = (SKILL / "references" / "code-config.md").read_text(encoding="utf-8")
        files = self.extract("--commit", "v2", "--snapshots")["files"]
        self.assertEqual({item["old_path"] for item in files}, {CODE, CONFIG})
        self.assertEqual(report.count("- [ ] "), 2)
        sections = report.split("### 修改 ")[1:]
        self.assertEqual(len(sections), 2)
        for item in files:
            path = item["old_path"]
            self.assertEqual((item["original"], item["target"]), (APP_BEFORE[path], APP_AFTER[path]))
            section, = [section for section in sections if path in section.split("**修改类型")[0]]
            blocks = re.findall(r"^\x60{3}\w+\n(.*?)^\x60{3}$", section, re.M | re.S)
            keyword, old, new = blocks
            edit, = item["edits"]
            self.assertEqual((old, new), (edit["old"], edit["new"]))
            source = item["original"]
            self.assertEqual(source.count(old), 2)
            self.assertEqual(source.count(keyword), 1)
            self.assertTrue(keyword.endswith(old))
            result = source.replace(keyword, keyword[:-len(old)] + new, 1)
            self.assertEqual(result.encode(), item["target"].encode())

    def test_paper_report(self) -> None:
        report = (SKILL / "references" / "paper.md").read_text(encoding="utf-8")
        blocks = re.findall(r"^\x60{3}(text|latex)\n(.*?)^\x60{3}$", report, re.M | re.S)
        self.assertEqual([label for label, _ in blocks], ["text", "latex", "latex", "text", "latex", "text", "latex"])
        first, old, new, second, addition, third, deletion = (body for _, body in blocks)
        for keyword in (first, second, third):
            self.assertEqual(ORIGINAL.count(keyword.removesuffix("\n")), 1)
        start = ORIGINAL.index(first)
        self.assertTrue(ORIGINAL[start:].startswith(old))
        copy = ORIGINAL[:start] + new + ORIGINAL[start + len(old):]
        copy = copy.replace(second, addition + second, 1)
        self.assertTrue(copy[copy.index(third):].startswith(deletion))
        copy = copy.replace(third, third[len(deletion):], 1)
        self.assertEqual(copy.encode(), TARGET.encode())
        self.assertIn(PAPER, report)
        self.assertEqual(report.count("- [ ] "), 3)


class RenderHandoff(unittest.TestCase):
    def setUp(self) -> None:
        """Give each case an independent temporary project with a nested working directory."""
        workspace = tempfile.TemporaryDirectory()
        self.addCleanup(workspace.cleanup)
        self.root = Path(workspace.name).resolve() / "协作 项目"
        self.root.mkdir()
        fixture(self.root)
        self.args = ["--repo", str(self.root / "稿件"), "--base", "v1", "--tip", "v2"]
        self.folder = self.root / "git-diff-doc"

    def outline(self, args: list[str]) -> bytes:
        """Build a prose-only Markdown draft from the slots returned for source args."""
        plan = run("render.py", *args, "--plan")
        parts = ["# 修改同步清单", plan["scope"], "**修改概况：** 核对以下变动。"]
        for item in plan["files"]:
            for edit in item.get("edits", []):
                parts.extend(["### 修改说明", edit["slot"], "**操作说明：** 请保留相邻行。"])
        return ("\n\n".join(parts) + "\n").encode()

    def test_root_exclusive_save_and_readback(self) -> None:
        draft = self.outline(self.args)
        self.assertFalse(self.folder.exists())
        first = run("render.py", *self.args, "--draft", "-", stdin=draft)
        path = Path(first["path"])
        self.assertEqual(path.parent, self.folder)
        self.assertFalse((self.root / "稿件" / "git-diff-doc").exists())
        original = path.read_bytes()
        self.assertIn(b"    return value.strip().lower()\n", original)
        self.assertIn(b"[export]\ndelimiter = ,", original)
        self.assertIn(CONFIG.encode(), original)
        self.assertEqual(first, run("render.py", *self.args, "--verify", str(path)))
        other = Path(run("render.py", *self.args, "--draft", "-", stdin=draft)["path"])
        self.assertNotEqual(path, other)
        self.assertEqual(original, path.read_bytes())
        self.assertEqual(original, other.read_bytes())
        self.assertEqual((self.root / PAPER).read_bytes(), b"Local unsaved draft.\n")

    def test_reject_tampered_markdown(self) -> None:
        draft = self.outline(self.args)
        path = Path(run("render.py", *self.args, "--draft", "-", stdin=draft)["path"])
        original = path.read_bytes()
        for old, new in [(b"[export]", b"[preview]"), (b".lower()", b".upper()"),
                         (b"    return", b"   return"), (b"delimiter = |", b"delimiter = ,")]:
            with self.subTest(old=old):
                self.assertIn(old, original)
                path.write_bytes(original.replace(old, new, 1))
                run("render.py", *self.args, "--verify", str(path), success=False)

    def test_invalid_draft_never_creates_directory(self) -> None:
        draft = self.outline(self.args)
        first, second = b"{{edit:1}}", b"{{edit:2}}"
        for wrong in [draft.replace(second, b""), draft + first, draft.replace(first, second),
                      draft.replace(first, b"__SWAP__").replace(second, first).replace(b"__SWAP__", second),
                      draft + b"```text\ninvented\n```\n"]:
            run("render.py", *self.args, "--draft", "-", stdin=wrong, success=False)
        run("render.py", "--repo", str(self.root), "--commit", "target", "--draft", "-",
            stdin=draft, success=False)
        self.assertFalse(self.folder.exists())

    def test_preview_and_line_endings(self) -> None:
        for rev in ("target", "notes-after", "supplement", "confirmed"):
            args = ["--repo", str(self.root), "--commit", rev]
            out = subprocess.check_output(
                [sys.executable, "-B", "-X", "utf8", SKILL / "scripts/render.py",
                 *args, "--draft", "-", "--stdout"], input=self.outline(args))
            if rev == "notes-after":
                self.assertIn(b"  Alpha\t\r\n", out)
                self.assertIn("末尾没有换行".encode(), out)
                self.assertIn("缺少唯一定位词".encode(), out)
            elif rev == "supplement":
                self.assertIn("人工核对".encode(), out)
                self.assertIn("重命名".encode(), out)
            elif rev == "confirmed":
                self.assertIn(ORIGINAL.encode(), out)
        self.assertFalse(self.folder.exists())

    def test_sensitive_edit_is_withheld(self) -> None:
        result = run("render.py", *self.args, "--draft", "-", "--review", "1",
                     stdin=self.outline(self.args))
        report = Path(result["path"]).read_bytes()
        self.assertNotIn(b"return value", report)
        self.assertIn(b"delimiter = |", report)
        self.assertEqual(result["omitted"], [1])

    def test_patch_fences_and_partial_scope(self) -> None:
        patch = self.root / "变动.diff"
        patch.write_bytes(b"--- a/guide.md\n+++ b/guide.md\n@@ -1 +1,3 @@\n-old\n+```\n+new\n+```\n")
        args = ["--project-root", str(self.root), "--patch", str(patch)]
        result = run("render.py", *args, "--draft", "-", stdin=self.outline(args))
        report = Path(result["path"]).read_bytes()
        self.assertIn(b"````markdown\n```\nnew\n```\n````", report)
        self.assertIn("仅核对所给差异片段".encode(), report)
        for raw in (PATCH[:-8].encode(), b"[-old-]{+new+}\n"):
            patch.write_bytes(raw)
            result = run("render.py", *args, "--draft", "-", stdin=self.outline(args))
            report = Path(result["path"]).read_bytes()
            self.assertIn("人工核对".encode(), report)
            self.assertNotIn(b"```", report)


if __name__ == "__main__":
    unittest.main(verbosity=2)
