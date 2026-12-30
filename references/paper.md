# 论文修改同步清单

**涉及文件：** `稿件/卡片 计数.tex`

**修改概况：** 从已确认稿 `confirmed` 到目标稿 `target` 共包含 **3 处实质性修改**，均在 Counting 节。分别调整计数符号、补充白卡计数步骤、删除使用草稿表的要求。

---

## 一、Counting（计数）

### 修改 1：用带下标的符号表示各托盘的计数

**修改位置：** `\section{Counting}` 下的第一句，原版第 8 行。

**修改类型：** 替换

**定位关键词：**

```text
Record the count as $n$.
Count the blue cards first.
```

从第一行的 `Record` 选到该行末尾的句点，保留第二行及两行间的换行。

**原始内容（需要替换的部分）：**

```latex
Record the count as $n$.
```

**修改后内容：**

```latex
Record the count for tray $i$ as $n_i$.
```

**操作说明：** 用新句替换第一句，明确托盘编号 `$i$`，将计数符号改为 `$n_i$`。

**注意事项：** Preparation 节有相同的原句，该处仍用 `$n$`。

---

### 修改 2：补充白卡单独计数的步骤

**修改位置：** Counting 节，原版第 9 行和第 10 行之间。

**修改类型：** 插入

**定位关键词：**

```text
Keep each tray on the table.
```

在定位行之前、`Count the blue cards first.` 之后插入一行，保留这两句。

**修改后内容：**

```latex
Count the white cards separately.
```

**操作说明：** 将新句单独放在两行之间，不留空行。

---

### 修改 3：删除使用草稿表的要求

**修改位置：** Counting 节，原版第 11 行，放置托盘的要求之后。

**修改类型：** 删除

**定位关键词：**

```text
Use the draft form.
```

只删除这一整行和它末尾的换行。保留上一行的托盘要求和下一行的签字表保存要求。

**原始内容（需要删除的部分）：**

```latex
Use the draft form.
```

**操作说明：** 删除后，让 `Save the signed form.` 紧接在 `Keep each tray on the table.` 的下一行。

---

## 二、同步完成后的检查清单

- [ ] Counting 节首句包含 `$i$` 和 `$n_i$`，Preparation 节首句仍为 `Record the count as $n$.`。
- [ ] 蓝卡计数后有且仅有一行 `Count the white cards separately.`，下一行仍是托盘放置要求。
- [ ] 草稿表要求已删除，托盘放置要求与 `Save the signed form.` 相邻。

**同步范围确认：** Counting 节替换、插入、删除各一处。行内数学符号已调整，图表、引用和实验数据未发生改动。
