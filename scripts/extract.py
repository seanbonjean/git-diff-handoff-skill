"""Compare committed files and emit exact text evidence as JSON on stdout."""

import argparse
import difflib
import io
import json
import os
from pathlib import Path
import re
import subprocess
import sys


def git(repo: Path, *args: str) -> bytes:
    """Run a read-only Git query given by args in the repository directory repo."""
    result = subprocess.run(
        ["git", "--no-pager", "--no-optional-locks", "--no-replace-objects",
         "--literal-pathspecs", "-c", "core.fsmonitor=false", "-c", "core.warnAmbiguousRefs=true",
         *args],
        cwd=repo, capture_output=True, env={**os.environ, "GIT_NO_LAZY_FETCH": "1", "LC_ALL": "C"},
    )
    # A tag and a branch may share a short name even when rev-parse exits successfully.
    # 标签与分支同名时，rev-parse 可能仍成功退出，不能直接选用它返回的版本。
    if args[0] == "rev-parse" and b"ambiguous" in result.stderr:
        raise ValueError("版本名有歧义，请用完整引用名或提交 ID。")
    if result.returncode:
        raise ValueError(result.stderr.decode("utf-8", "replace").strip() or "Git 查询失败")
    return result.stdout


def resolve(repo: Path, ref: str) -> str:
    """Resolve the user-supplied ref to one immutable commit in repo."""
    if not ref.strip() or ref.startswith("-"):
        raise ValueError(f"无效版本 {ref!r}")
    try:
        oid = git(repo, "rev-parse", "--verify", "--end-of-options", ref + "^{commit}")
    except ValueError as error:
        raise ValueError(f"无法确认版本 {ref!r}，请指定本地可读取的提交。{error}") from error
    return oid.strip().decode("ascii")


def endpoints(repo: Path, options: argparse.Namespace) -> tuple[str | None, str]:
    """Choose the two commits in repo from CLI options. Only a root has no base."""
    if options.commit is None and options.base is not None and options.tip is not None:
        return resolve(repo, options.base), resolve(repo, options.tip)
    if options.commit is None or options.base is not None or options.tip is not None:
        raise ValueError("请指定单次 --commit，或同时指定 --base 和 --tip。")
    target = resolve(repo, options.commit)
    # Shallow boundaries can hide parents in revision walks. Read the actual header.
    # 浅克隆会在遍历历史时隐藏父提交，直接核对提交对象头。
    header = git(repo, "cat-file", "commit", target).partition(b"\n\n")[0]
    parents = re.findall(rb"^parent ([0-9a-f]+)$", header, re.MULTILINE)
    if len(parents) > 1:
        raise ValueError("合并提交有多个父版本，请用 --base 和 --tip 明确同步范围。")
    return (resolve(repo, parents[0].decode()) if parents else None), target


def anchor(source: str, lines: list[str], start: int, end: int,
           left: int, right: int) -> dict | None:
    """Find a unique string in source using its lines, edit [start,end) and stable bounds left/right."""
    # Try a changed line or an insertion neighbour, then extend into unchanged text.
    # 优先使用改动行或插入点紧邻的一行，重复时扩展到相邻的保留行。
    for width in range(1, 6):
        for index in range(min(start, right - width), max(left, start - width) - 1, -1):
            if end > start and index + width == start:
                continue
            text = "".join(lines[index:index + width]).removesuffix("\n").removesuffix("\r")
            if text.strip() and source.find(text) == source.rfind(text):
                return {"line": index + 1, "text": text}
    return None


def changes(old: str, new: str) -> list[dict]:
    """Compare exact old and new blob text, preserving LF, CRLF and missing final newlines."""
    if old == new:
        return []
    original, target = io.StringIO(old).readlines(), io.StringIO(new).readlines()
    runs = difflib.SequenceMatcher(None, original, target, autojunk=False).get_opcodes()
    edits = []
    for index, (kind, start, end, new_start, new_end) in enumerate(runs):
        if kind == "equal":
            continue
        left = runs[index - 1][1] if index else start
        right = runs[index + 1][2] if index + 1 < len(runs) else end
        edits.append({
            "kind": kind, "old_line": start + 1, "new_line": new_start + 1,
            "anchor": anchor(old, original, start, end, left, right),
            "before": "".join(original[max(left, start - 2):start]),
            "old": "".join(original[start:end]), "new": "".join(target[new_start:new_end]),
            "after": "".join(original[end:min(right, end + 2)]),
        })
    return edits


def snapshot(repo: Path, oid: str, path: str | None) -> str:
    """Read blob oid in repo for path, treating an absent side as empty for comparison."""
    if path is None:
        return ""
    if Path(path).suffix.lower() in {
        ".bin", ".exe", ".dll", ".pdf", ".doc", ".docx", ".pptx", ".xlsx", ".png",
        ".jpg", ".jpeg", ".gif", ".zip"
    }:
        raise ValueError("非纯文本文档")
    raw = git(repo, "cat-file", "blob", oid)
    if re.search(rb"[\x00-\x08\x0e-\x1f]", raw) or raw.startswith(b"version https://git-lfs.github.com/spec/"):
        raise ValueError("二进制文件或 Git LFS 指针")
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError as error:
        raise ValueError("非 UTF-8 文本或二进制文件") from error


def evidence(repo: Path, options: argparse.Namespace) -> dict:
    """Read endpoint differences in repo using the exact paths and snapshot flag in options."""
    base, tip = endpoints(repo, options)
    requested = {path.replace(os.sep, "/") for path in options.file}
    if "" in requested:
        raise ValueError("请用 --file 指定仓库根目录下的完整相对文件名。")
    # Detect renames before filtering so either spelling selects the same file pair.
    # 在筛选路径前识别重命名，允许用旧名或新名选中同一对文件。
    raw = git(repo, "diff-tree", "-r", "-z", "--raw", "--no-commit-id", "--no-abbrev",
              "--no-ext-diff", "--no-textconv", "--ignore-submodules=none", "-M",
              *([base, tip] if base else ["--root", tip]), "--")
    records = iter(raw.decode("utf-8").split("\0"))
    files, seen = [], set()
    for header in records:
        if not header:
            break
        old_mode, new_mode, old_id, new_id, status = header[1:].split()
        first = next(records)
        second = next(records) if status[0] in "RC" else first
        if requested and not requested.intersection((first, second)):
            continue
        seen.update((first, second))
        old_path = None if status == "A" else first
        new_path = None if status == "D" else second
        item = {
            "status": status, "old_path": old_path, "new_path": new_path,
            "old_id": old_id if old_path else None, "new_id": new_id if new_path else None,
            "old_mode": old_mode, "new_mode": new_mode,
        }
        files.append(item)
        if {old_mode, new_mode} - {"000000", "100644", "100755"}:
            item["review"] = "人工核对：涉及符号链接、子模块或特殊文件"
            continue
        try:
            old = snapshot(repo, old_id, old_path)
            new = snapshot(repo, new_id, new_path)
        except ValueError as error:
            item["review"] = f"人工核对：{error}"
            continue
        item["edits"] = changes(old, new)
        if options.snapshots:
            item["original"] = old if old_path else None
            item["target"] = new if new_path else None
    unchanged = sorted(requested - seen)
    for path in unchanged:
        entry = git(repo, "ls-tree", "--full-tree", "-z", tip, "--", path)
        info, _, name = entry.partition(b"\t")
        if name != path.encode("utf-8") + b"\0" or b" tree " in info:
            raise ValueError(f"未找到文件 {path!r}，请核对相对于仓库根目录的路径。")
    return {"base": base, "tip": tip, "unchanged": unchanged, "files": files}


def add_scope(parser: argparse.ArgumentParser) -> None:
    """Add the shared read-only revision and path selectors to the CLI parser."""
    parser.add_argument("--commit", help="one non-merge commit")
    parser.add_argument("--base", help="confirmed collaborator version")
    parser.add_argument("--tip", help="target version")
    parser.add_argument("--file", action="append", default=[], help="exact repo-relative file, repeatable")


def main() -> None:
    """Print JSON only after the requested scope is resolved."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=Path.cwd())
    add_scope(parser)
    parser.add_argument("--snapshots", action="store_true", help="include full UTF-8 file texts")
    options = parser.parse_args()
    try:
        result = evidence(options.repo, options)
    except (OSError, ValueError) as error:
        parser.error(str(error))
    sys.stdout.reconfigure(encoding="utf-8")
    print(json.dumps(result, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
