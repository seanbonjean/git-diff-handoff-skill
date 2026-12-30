# 修改同步清单

**涉及文件：** `src/labels.py`、`配置/导出 设置.ini`

**修改概况：** 从 `v1` 同步到 `v2` 共包含 **2 处实质性修改**。一处调整导出标签的大小写，另一处修改导出配置的字段分隔符。

---

## 一、导出标签函数

### 修改 1：将去除首尾空白后的导出标签转成小写

**修改位置：** `src/labels.py` 中的 `export_label` 函数，原版第 6 行。

**修改类型：** 替换

**定位关键词：**

```text
def export_label(value):
    return value.strip()
```

只替换定位结果的第二行，保留第一行的函数定义。文件开头的 `display_label` 函数也有相同的返回语句，请保留原样。

**原始内容（需要替换的部分）：**

```python
    return value.strip()
```

**修改后内容：**

```python
    return value.strip().lower()
```

**操作说明：** 在 `export_label` 内选中整行返回语句，粘贴修改后内容，行首保留四个空格。对于输入 `" AbC "`，这个函数会返回 `"abc"`。

---

## 二、导出配置

### 修改 2：把导出分隔符从逗号改为竖线

**修改位置：** `配置/导出 设置.ini` 的 `[export]` 节，`delimiter` 键，原版第 6 行。

**修改类型：** 替换

**定位关键词：**

```text
[export]
delimiter = ,
```

只替换 `[export]` 和 `encoding = utf-8` 之间的这一行。保留节名和编码设置。

**原始内容（需要替换的部分）：**

```ini
delimiter = ,
```

**修改后内容：**

```ini
delimiter = |
```

**操作说明：** 找到 `[export]` 下的 `delimiter`，将等号右侧的逗号改成一个半角竖线。保留等号两侧各一个空格。

**注意事项：** `[preview]` 节中的同名键仍使用逗号。

---

## 三、同步完成后的检查清单

- [ ] `export_label` 的返回语句以 `.strip().lower()` 结尾，`display_label` 仍以 `.strip()` 结尾。
- [ ] `[export]` 的 `delimiter` 为 `|`，`[preview]` 的为 `,`，两处 `encoding` 均为 `utf-8`。

**同步范围确认：** 两个文件各替换一行，涉及导出标签函数和导出分隔符。预览配置、编码设置及显示标签函数保持原样。
