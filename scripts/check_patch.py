"""Check the structure of a pasted diff without reconstructing either file."""

import argparse
import json
from pathlib import Path
import re
import sys

from extract import changes


HUNK = re.compile(r"@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@(?: .*)?")
NO_NEWLINE = r"\ No newline at end of file"


def check(text: str, word_diff: bool) -> list[dict]:
    """Check unified hunk counts in text. Explicit word_diff input lacks exact whitespace."""
    if not text.strip():
        raise ValueError("输入为空，请确认比较范围或补充差异。")
    if word_diff or "\x1b" in text or re.search(r"\[-.*?-\]|\{\+.*?\+\}|^~\r?$", text, re.M):
        raise ValueError("词级或带颜色的差异可能省略空白或换行。请用两端原文核实。")
    if "\0" in text or not text.endswith("\n"):
        raise ValueError("含二进制内容或末行不完整，请核对原始文件。")
    lines = [line.removesuffix("\r") for line in text.split("\n")[:-1]]
    hunks = []
    index = 0
    file_header = 0
    while index < len(lines):
        line = lines[index]
        if line.startswith("diff --git "):
            if index and not file_header:
                raise ValueError("缺少文件的改动片段。")
            file_header = 0
            index += 1
            continue
        if not file_header and line.startswith(("index ", "new file mode ", "deleted file mode ",
                                           "old mode ", "new mode ", "similarity index ",
                                           "rename from ", "rename to ")):
            index += 1
            continue
        if line.startswith("--- ") and index + 1 < len(lines) and lines[index + 1].startswith("+++ "):
            file_header = index + 1
            index += 2
            if index == len(lines) or not HUNK.fullmatch(lines[index]):
                raise ValueError("文件头后缺少完整的 @@ 片段。")
            continue
        match = HUNK.fullmatch(line)
        if not file_header or not match:
            raise ValueError(f"第 {index + 1} 行需核实文件头、换行或差异格式。")
        old_start, old_count, new_start, new_count = map(int, match.groups("1"))
        header = index + 1
        index += 1
        removed = added = common = 0
        # Headers can look like deleted/added lines. Consume precisely the declared counts.
        # 删除行和新增行也可能形似文件头，按声明的两侧行数确定片段边界。
        while removed + common < old_count or added + common < new_count:
            if index == len(lines) or lines[index][:1] not in (" ", "+", "-"):
                raise ValueError(f"第 {header} 行起的片段可能截断、折行或缺少行前缀。")
            prefix = lines[index][0]
            common += prefix == " "
            removed += prefix == "-"
            added += prefix == "+"
            index += 1
            if index < len(lines) and lines[index] == NO_NEWLINE:
                index += 1
        if (removed + common, added + common) != (old_count, new_count) or not (added or removed):
            raise ValueError(f"第 {header} 行起的片段与声明的行数或改动不符。")
        hunks.append({"header": header, "end": index, "file_header": file_header,
                      "old_start": old_start, "new_start": new_start,
                      "removed_lines": removed, "added_lines": added})
    if not file_header or not hunks:
        raise ValueError("缺少可核对的文本差异，可能只涉及路径、模式或二进制内容。")
    return hunks


def excerpts(text: str, word_diff: bool) -> list[dict]:
    """Extract only visible rows from text after checking structure and word_diff mode."""
    lines = text.split("\n")
    fragments = []
    for hunk in check(text, word_diff):
        file_index = hunk["file_header"] - 1
        old_path, new_path = [row[4:].split("\t")[0].removesuffix("\r")
                              for row in lines[file_index:file_index + 2]]
        if not old_path or not new_path or old_path == new_path == "/dev/null":
            raise ValueError("请核实差异的文件名。")
        if (old_path.startswith("a/") or old_path == "/dev/null") and (
                new_path.startswith("b/") or new_path == "/dev/null"):
            old_path = old_path.removeprefix("a/")
            new_path = new_path.removeprefix("b/")
        old, new = [], []
        for i in range(hunk["header"], hunk["end"]):
            row = lines[i]
            if row.removesuffix("\r") == NO_NEWLINE:
                continue
            # Preserve the patch's visible whitespace, including CRLF and final-line markers.
            # 按原始字节保留片段中可见的空白，分别处理 CRLF 和末行无换行标记。
            payload = row[1:] + "\n"
            if lines[i + 1].removesuffix("\r") == NO_NEWLINE:
                payload = row[1:].removesuffix("\r")
            if row[0] != "+":
                old.append(payload)
            if row[0] != "-":
                new.append(payload)
        before, after = "".join(old), "".join(new)
        fragments.append({
            "old_path": None if old_path == "/dev/null" else old_path,
            "new_path": None if new_path == "/dev/null" else new_path,
            "original": before, "target": after,
            "offset": hunk["old_start"] - int(bool(old)), "partial": True,
            "edits": changes(before, after),
        })
    return fragments


def main() -> None:
    """Read a patch file or standard input and report structural evidence as JSON."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", nargs="?", type=Path, help="UTF-8 diff file (default stdin)")
    parser.add_argument("--word-diff", action="store_true", help="known word-level input")
    args = parser.parse_args()
    try:
        raw = args.path.read_bytes() if args.path else sys.stdin.buffer.read()
        hunks = check(raw.decode("utf-8-sig"), args.word_diff)
        result = {"status": "仅片段行数匹配", "hunks": hunks}
    except (OSError, ValueError) as error:
        result = {"status": "人工核对", "reason": str(error)}
    sys.stdout.reconfigure(encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
