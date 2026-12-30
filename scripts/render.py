"""Render Markdown using source-bound slots, then check the bytes delivered to the reader."""

import argparse
import hashlib
import io
import json
from pathlib import Path
import re
import sys

from check_patch import excerpts
from extract import add_scope, evidence, git


LANGUAGES = {".tex": "latex", ".md": "markdown", ".py": "python", ".js": "javascript",
             ".ts": "typescript", ".yml": "yaml", ".rs": "rust", ".sh": "bash"}
KINDS = {"insert": "插入", "replace": "替换", "delete": "删除"}
SLOT = re.compile(r"^\{\{(?:scope:[a-f0-9]+|edit:\d+)\}\}$", re.M)


def load_source(args: argparse.Namespace) -> tuple[Path, dict, str]:
    """Resolve the destination root, immutable evidence and safe filename from CLI args."""
    if args.project_root is not None:
        if not args.patch or not args.project_root.is_dir():
            raise ValueError("--project-root 只用于已明确项目根目录的差异文件。")
        root = args.project_root.resolve()
    else:
        root = Path(git(args.repo, "rev-parse", "--show-toplevel").decode().rstrip("\r\n")).resolve()
    if args.patch:
        if args.commit or args.base or args.tip or args.file:
            raise ValueError("差异文件和 Git 版本范围请分开使用。")
        raw = args.patch.read_bytes()
        digest = hashlib.sha256(raw).hexdigest()[:12]
        data = {"patch": digest, "files": []}
        try:
            data["files"] = excerpts(raw.decode("utf-8-sig"), args.word_diff)
        except ValueError as error:
            data["review"] = f"人工核对：{error}"
        return root, data, "diff-" + digest
    if args.word_diff:
        raise ValueError("--word-diff 需配合 --patch 使用。")
    args.snapshots = True
    data = evidence(root, args)
    return root, data, (data["base"] or "root")[:12] + "-" + data["tip"][:12]


def path_label(item: dict) -> str:
    """Format the old and new paths of a file or fragment item for the handoff."""
    paths = [p for p in dict.fromkeys((item["old_path"], item["new_path"])) if p]
    return " → ".join("`" + path.replace("`", "&#96;").replace("\n", r"\n") + "`" for path in paths)


def prepare(data: dict) -> dict:
    """Provide ordered Markdown slots and source context from data without full snapshots."""
    # Bind the draft to both revisions and file selection, even if HEAD moves later.
    # 将草稿绑定到两端版本和文件范围，防止分支移动后套用过期说明。
    fingerprint = hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()[:16]
    plan = {key: value for key, value in data.items() if key != "files"}
    plan.update(scope="{{scope:" + fingerprint + "}}", files=[])
    number = 0
    for item in data["files"]:
        for edit in item.get("edits", []):
            number += 1
            edit["slot"] = "{{edit:" + str(number) + "}}"
            anchor = edit["anchor"]
            if anchor and len(anchor["text"]) > 90:
                prefix = anchor["text"][:90].split("\n")[0].rstrip("\r")
                source = item["original"]
                if prefix.strip() and source.find(prefix) == source.rfind(prefix):
                    anchor["text"] = prefix
        plan["files"].append({k: v for k, v in item.items() if k not in ("original", "target")})
    return plan


def scope_block(data: dict) -> str:
    """Describe exactly the files, side effects and provenance supported by data."""
    names, extra = [], []
    for item in data["files"]:
        label = path_label(item)
        names.append(label)
        status = item.get("status", "")
        if status.startswith("R"):
            extra.append(f"- 重命名 {label}")
        elif status in ("A", "D"):
            extra.append(f"- {'新增' if status == 'A' else '删除'}文件 {label}")
        if status.startswith(("M", "R")) and item["old_mode"] != item["new_mode"]:
            extra.append(f"- {label} 的模式由 {item['old_mode']} 改为 {item['new_mode']}")
        if item.get("review"):
            extra.append(f"- {label}　{item['review']}")
    if "patch" in data:
        comparison = data.get("review", "仅核对所给差异片段，定位词需在原版全文中确认唯一。")
    else:
        comparison = f"`{(data['base'] or '空版本')[:12]}` → `{data['tip'][:12]}`"
        if not names:
            comparison += "。所选范围无实际改动。"
        if data["unchanged"]:
            extra.append("- 已确认未变的文件 " + "、".join(data["unchanged"]))
    content = ["**比较范围：** " + comparison]
    if names:
        content.insert(0, "**涉及文件：** " + "、".join(dict.fromkeys(names)))
    if extra:
        content.append("\n".join(extra))
    return "\n\n".join(content)


def fenced(value: str, language: str) -> str:
    """Fence the exact source value using language for highlighting, preserving source EOLs."""
    width = max([2] + [len(run) for run in re.findall(r"`+", value)]) + 1
    fence = "`" * width
    return fence + language + "\n" + value + ("" if value.endswith("\n") else "\n") + fence


def edit_block(item: dict, edit: dict, manual: bool) -> str:
    """Render one edit within item, suppressing sensitive code if manual review was chosen."""
    path = item["new_path"] or item["old_path"]
    ext = Path(path).suffix.lower()
    language = LANGUAGES.get(ext, ext[1:] if re.fullmatch(r"\.[a-z0-9]+", ext) else "text")
    kind = KINDS[edit["kind"]]
    line = edit["old_line"] + item.get("offset", 0)
    old, new = edit["old"], edit["new"]
    source = item.get("original") or ""
    anchor = edit["anchor"]
    location = f"原版第 {line} 行起"
    if not item["old_path"]:
        location = "新文件"
    elif not old:
        location = f"原版第 {line} 行之前"
        if not source and not item.get("partial"):
            location = "文件开头"
        elif edit["old_line"] > len(io.StringIO(source).readlines()):
            location = f"原版第 {line - 1} 行之后"
    chunks = [f"**修改位置：** {path_label(item)}，{location}", f"**修改类型：** {kind}"]
    if manual:
        return "\n\n".join(chunks + ["**人工核对：** 请在本地核对两端原文，此项未附可复制内容。"])
    if anchor:
        keyword = anchor["text"]
        if source.find(keyword) < 0 or source.find(keyword) != source.rfind(keyword):
            raise ValueError("定位词无法在原文中唯一定位。")
        chunks.extend(["**定位关键词：**", fenced(keyword, "text")])
    elif source or item.get("partial"):
        chunks.append("**人工核对：** 缺少唯一定位词，请先确认所属结构和相邻内容。")
    for title, value in [(f"原始内容（需要{kind}的部分）", old), ("修改后内容", new)]:
        if not value:
            continue
        chunks.extend([f"**{title}：**", fenced(value, language)])
        notes = []
        if "\r\n" in value:
            notes.append("含 CRLF 换行")
        if re.search(r"[ \t]+(?:\r?\n|$)", value):
            notes.append("保留行末空白")
        if not value.endswith("\n"):
            notes.append("末尾没有换行，勿复制围栏前的分隔换行")
        if notes:
            chunks.append("该代码块" + "，".join(notes) + "。")
    return "\n\n".join(chunks)


def blocks(data: dict, scope: str, review: list[int]) -> dict[str, str]:
    """Build scope and edit slots from unabridged data, withholding edits selected by review."""
    result = {scope: scope_block(data)}
    for item in data["files"]:
        for edit in item.get("edits", []):
            result[edit["slot"]] = edit_block(item, edit, len(result) in review)
    if any(i < 1 or i >= len(result) for i in review):
        raise ValueError("--review 必须对应有效的修改编号。")
    return result


def payloads(block: str, edit: dict) -> tuple[str, str]:
    """Read old and new text from the actual Markdown block, using edit for final-newline state."""
    values = re.findall(r"^(`{3,})\w+\n(.*?)^\1$", block, re.M | re.S)
    if edit["anchor"]:
        if not values or values.pop(0)[1] != edit["anchor"]["text"] + "\n":
            raise ValueError("交接稿的定位词与原文不一致。")
    result = []
    for side in ("old", "new"):
        source = edit[side]
        snippet = values.pop(0)[1] if source and values else ""
        if not source.endswith("\n"):
            snippet = snippet.removesuffix("\n")
        if snippet != source:
            raise ValueError(f"交接稿的 {side} 代码块与来源不一致。")
        result.append(snippet)
    if values:
        raise ValueError("交接稿中存在额外代码块。")
    return result[0], result[1]


def verify(report: str, data: dict, expected: dict[str, str], review: list[int]) -> None:
    """Check report against expected slots, replaying data except explicitly withheld review items."""
    # Separate source regions before checking prose, since source can contain Markdown itself.
    # 先划分来源区块再检查说明文字，避免将原文中的 Markdown 当成模板命令。
    rest = "\n" + report + "\n"
    delivered = {}
    for index, (slot, block) in enumerate(expected.items()):
        prose, found, rest = rest.partition("\n" + block + "\n")
        if not found:
            raise ValueError(f"{slot} 内容不符、遗漏或顺序错误。")
        check_prose(prose)
        if index and index not in review:
            delivered[slot] = found[1:-1]
        rest = "\n" + rest
    check_prose(rest)
    for item in data["files"]:
        if "edits" not in item:
            continue
        lines = io.StringIO(item.get("original") or "").readlines()
        complete = True
        for edit in reversed(item["edits"]):
            if edit["slot"] not in delivered:
                complete = False
                continue
            old, new = payloads(delivered[edit["slot"]], edit)
            start = edit["old_line"] - 1
            end = start + len(io.StringIO(old).readlines())
            if "".join(lines[start:end]) != old:
                raise ValueError("待替换内容与原版不符。")
            lines[start:end] = [new]
        if complete and "".join(lines).encode() != (item.get("target") or "").encode():
            raise ValueError("回放结果与目标文本不一致。")


def check_prose(text: str) -> None:
    """Reject unbound source blocks or unexpanded template slots in the surrounding text."""
    reserved = r"\*\*(?:涉及文件|比较范围|修改位置|修改类型|原始内容|修改后内容|定位关键词)"
    if SLOT.search(text) or re.search(r"(?m)^[ \t]*(?:`{3,}|~{3,}|" + reserved + ")", text):
        raise ValueError("草稿只写中文说明和占位符，请勿手工填写源码区块。")


def save(root: Path, name: str, payload: bytes) -> Path:
    """Save payload with exclusive creation under project root using name for collisions."""
    folder = root / "git-diff-doc"
    folder.mkdir(exist_ok=True)
    if folder.is_symlink() or folder.resolve(strict=True) != folder:
        raise ValueError("git-diff-doc 指向其他目录，已停止写入。")
    serial = 1
    while True:
        suffix = "" if serial == 1 else f"-{serial}"
        path = folder / f"修改同步清单-{name}{suffix}.md"
        try:
            with path.open("xb") as output:
                output.write(payload)
        except FileExistsError:
            serial += 1
            continue
        if path.read_bytes() != payload:
            raise ValueError(f"写入后内容有变化，请勿交付 {path}")
        return path


def main() -> None:
    """Plan, render or independently verify a single Markdown handoff."""
    parser = argparse.ArgumentParser(description=__doc__)
    root = parser.add_mutually_exclusive_group(required=True)
    root.add_argument("--repo", type=Path, help="Git worktree or any subdirectory")
    root.add_argument("--project-root", type=Path, help="explicit non-Git project for --patch")
    add_scope(parser)
    parser.add_argument("--patch", type=Path, help="UTF-8 unified diff file")
    parser.add_argument("--word-diff", action="store_true")
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--plan", action="store_true", help="print JSON evidence and draft slots")
    action.add_argument("--draft", help="UTF-8 Markdown draft with slots, or - for stdin")
    action.add_argument("--verify", type=Path, help="verify a saved Markdown file read-only")
    parser.add_argument("--review", type=int, action="append", default=[], help="omit sensitive edit N")
    parser.add_argument("--stdout", action="store_true", help="preview only, do not write")
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    try:
        project, data, name = load_source(args)
        plan = prepare(data)
        if args.plan:
            print(json.dumps(plan, ensure_ascii=False, indent=2))
            return
        expected = blocks(data, plan["scope"], args.review)
        if args.verify:
            path = args.verify
        else:
            raw = sys.stdin.buffer.read() if args.draft == "-" else Path(args.draft).read_bytes()
            draft = raw.decode("utf-8-sig").replace("\r\n", "\n")
            if SLOT.findall(draft) != list(expected):
                raise ValueError("版本、文件范围或占位符顺序不符，请重新检查 --plan。")
            report = SLOT.sub(lambda match: expected[match[0]], draft)
            verify(report, data, expected, args.review)
            if args.stdout:
                sys.stdout.buffer.write(report.encode("utf-8"))
                return
            path = save(project, name, report.encode("utf-8"))
        verify(path.read_bytes().decode("utf-8"), data, expected, args.review)
        manual = [data["review"]] if "review" in data else []
        for item in data["files"]:
            if item.get("review"):
                manual.append(f"{path_label(item)}　{item['review']}")
            for edit in item.get("edits", []):
                if not edit["anchor"] and (item.get("original") or item.get("partial")):
                    manual.append(f"{edit['slot']} 缺少唯一定位词")
        print(json.dumps({"path": str(path.resolve()), "source": "patch" if args.patch else "git",
                          "blocks": len(expected) - 1, "omitted": args.review, "manual": manual},
                         ensure_ascii=False))
    except (ValueError, OSError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
