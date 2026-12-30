# git-diff-handoff

把 Git 差异写成一份收件人能用编辑器照着操作的中文清单。清单标出文件、原版定位词、修改边界、待改的原文和可粘贴的新内容，并列出每一步应保留的内容。适用于代码、配置、操作手册、普通文本和论文等。

先看[代码与配置的多文件交接](references/code-config.md)或[论文修改同步清单](references/paper.md)。两份示例的原版与目标版均由[测试](tests/test_handoff.py)提供。

## 使用 Skill

将整个 `git-diff-handoff` 文件夹复制到以下任一位置，确保 `SKILL.md` 就在该文件夹内。目标已存在时先核对版本，保留已有文件。

- 单个项目用 `<项目根目录>/.agents/skills/git-diff-handoff/`。
- 个人复用可用 `~/.agents/skills/git-diff-handoff/`。

在新会话中输入 `$git-diff-handoff`，附上项目、范围及交接对象。可以直接改写下面的请求。

```text
$git-diff-handoff 同事手里是 v1，请整理到 v2 的修改同步清单，只看 src/labels.py 和“配置/导出 设置.ini”。
```

```text
$git-diff-handoff 把 HEAD 这一次提交中 docs/guide.md 的改动写成使用手册维护者能照做的步骤。
```

```text
$git-diff-handoff 请根据下面的 diff 写交接说明，把无法还原的部分单列为人工核对。
```

也可以直接指定本目录的 [SKILL.md](SKILL.md)，让 Codex 按其中步骤执行。

## 清单保存在哪里

默认将 Markdown 保存到 **被分析项目根目录的 `git-diff-doc/`**。例如，比较 `D:\work\article\paper\main.tex` 所属仓库 `D:\work\article` 的两个版本时，清单位于 `D:\work\article\git-diff-doc\`。对话中返回文件链接、摘要和核验结果。目录按需创建，文件名带版本标识，同名时依次加 `-2`、`-3`。新文件可能出现在 Git 的未跟踪列表中，工具不修改 `.gitignore` 或暂存区。

只想查看效果时，在请求中写明“仅在会话中预览，不保存”。仅有粘贴的差异时，请指明对应项目。如果无法确认项目，先在会话中预览。

## 原文与新文怎样核验

Agent 负责解释变动、说明操作边界和编写检查清单。脚本根据版本和文件范围生成占位符，直接从来源填入定位词、原文和新文。保存后，脚本重新读取 Markdown，核对代码块，并在内存中把变动应用到旧文本，逐字节比较目标文本。已保存文件还可用 `--verify` 独立复核。

核验覆盖可还原的文本块。中文说明、实质修改数和业务含义需要结合上下文复核。只提供 unified diff 时只核对可见片段。词级差异、截断、非文本文件及主动隐藏的敏感内容需人工核对。核验只针对交付时的 Markdown，聊天转抄、后续修改或转成其他格式的副本需要另行检查。

## 单独运行脚本

从本目录执行。使用 Python 3.10 或更高版本的标准库，比较仓库版本还需要本地 Git。示例里的目录、版本和文件名按项目替换。

### 生成与核验

```text
python -B -X utf8 scripts/render.py --repo "项目目录" --base v1 --tip v2 --plan
python -B -X utf8 scripts/render.py --repo "项目目录" --base v1 --tip v2 --draft "说明草稿.md"
python -B -X utf8 scripts/render.py --repo "项目目录" --base v1 --tip v2 --verify "生成的清单.md"
```

1. `--plan` 只读输出 JSON，给出 `scope` 和各处 `edits[].slot`。也可使用 `--commit REV`、重复的 `--file` 或 `--patch "改动.diff"`。非 Git 项目提供差异文件时，将 `--repo` 改为 `--project-root` 并给出项目根目录。
2. 根据[草稿模板](assets/template.md)填写中文说明，把示意标记替换成实际 `scope` 和各个 `slot`，依次独占一行。不要手写原文、新文和围栏。渲染与核验时保持相同的版本、路径和范围。
3. `--draft` 读取 UTF-8 草稿，传 `-` 可使用标准输入。需要预览时加 `--stdout`，不会创建目录。敏感项用 `--review N` 隐去第 N 个变动的源码，复核时也传入相同选项。
4. 默认保存后向标准输出返回 JSON。用返回的 `path` 作为 `--verify` 的参数。标记遗漏、版本变化、代码块被改动或回放不一致时，脚本以非零状态退出。请重新核对输入和草稿。

### 只读查看差异

```text
python -B -X utf8 scripts/extract.py --repo "项目目录" --commit HEAD
python -B -X utf8 scripts/extract.py --repo "项目目录" --base v1 --tip v2 --file "src/labels.py" --file "配置/导出 设置.ini" --snapshots
python -B -X utf8 scripts/check_patch.py "改动.diff"
python -B -X utf8 scripts/check_patch.py --word-diff "词级差异.txt"
```

- `extract.py` 读取本地提交对应的 Git 对象。`--commit` 比较一次提交与其父版本，`--base` 和 `--tip` 比较两端净变化。指定合并提交时用后者明确基准。省略 `--file` 会查看全部变动文件。
- 默认只输出变动行块、定位候选和邻近上下文。`--snapshots` 附上变动文件的完整两侧文本，适合核对结构及回放操作。脚本不会读取未提交的正文。路径或版本无效时以非零状态退出。
- `check_patch.py` 读取 UTF-8 差异文件或标准输入。查看 JSON 的 `status` 和 `reason`。片段行数匹配只说明可见行数自洽。词级差异可能丢失精确空白，需要对照两端原文。二进制、非 UTF-8 文本和复杂生成物按文件另行核实。
- 这两个只读脚本向标准输出写 JSON。原文可能含敏感信息，请按交接范围选择文件。

## 验收

```text
python -B -X utf8 tests/test_handoff.py
```

测试在临时目录构造合成仓库，检查净变化、重复定位、文件操作、根目录选择、重名保护和预览。测试还会改动已生成的定位词、大小写、缩进和配置值，验证独立核验能否识别错误。两份示例中的代码块会在内存中应用到原版，并与目标版逐字节比较。

## 许可证

本项目采用 [MIT + No Capture（MITNC-1.1）](LICENSE) 源码可用许可证。
