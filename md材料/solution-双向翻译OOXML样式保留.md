# 双向翻译与 OOXML 样式保留方案

## 背景

当前项目已经支持中文 Word 翻译为左英右中的双语 Word。后续必须测试英文文档输入，即：

```text
英文输入 -> 左栏英文原文，右栏中文译文
```

这会影响当前 writer 的核心假设。不能再假定：

```text
右栏永远是原文
中文永远是输入
只需要保留右栏 OOXML
```

产品规则应固定为：

```text
左栏永远英文
右栏永远中文
```

但样式保留规则应按角色判断：

```text
源文列：尽量保留原文 OOXML
译文列：继承源文段落/表格样式骨架，再替换为译文文本
```

## 核心问题

### 中文输入

```text
输入方向：zh_to_en

左栏：英文译文
右栏：中文原文
```

因此：

```text
右栏是 source column，应保留原始中文 OOXML。
左栏是 translation column，应克隆源文样式骨架，再替换为英文译文。
```

### 英文输入

```text
输入方向：en_to_zh

左栏：英文原文
右栏：中文译文
```

因此：

```text
左栏是 source column，应保留原始英文 OOXML。
右栏是 translation column，应克隆源文样式骨架，再替换为中文译文。
```

如果 writer 固定“右栏保留源文 OOXML”，英文输入时就会错：原文在左栏，右栏是译文。

## 设计原则

### 1. 列位置按语言固定

无论输入方向：

```text
left  = English
right = Chinese
```

这是产品层面的固定规则，方便用户形成稳定认知。

### 2. OOXML 保留按角色决定

```text
source column:
  preserve original OOXML as much as possible

translation column:
  clone source paragraph/table style skeleton
  replace text with translation
  adjust language font
```

不要按左右栏硬编码保留策略。

### 3. 字体按语言决定

```text
English column:
  Times New Roman

Chinese column:
  中文字体，如宋体/等线，或继承原中文字体
```

字体也不要按 source/translation 决定，而应按语言列决定。

### 4. 术语标记按源文列决定

术语命中发生在源文中，因此高亮/批注应默认标在 source column。

```text
zh_to_en:
  source column = right
  标中文术语

en_to_zh:
  source column = left
  标英文术语
```

如果后续希望同时标译文中的术语落实情况，可以作为第二层能力扩展。

## Column Roles 设计

建议新增统一角色函数，例如：

```python
def column_roles(direction: str) -> dict:
    if direction == "zh_to_en":
        return {
            "left_language": "english",
            "right_language": "chinese",
            "source_col": "right",
            "translation_col": "left",
            "english_col": "left",
            "chinese_col": "right",
        }

    if direction == "en_to_zh":
        return {
            "left_language": "english",
            "right_language": "chinese",
            "source_col": "left",
            "translation_col": "right",
            "english_col": "left",
            "chinese_col": "right",
        }
```

所有 writer 逻辑必须通过该角色函数判断：

- 哪一栏放原文。
- 哪一栏放译文。
- 哪一栏保留原 OOXML。
- 哪一栏应用英文/中文字体。
- 哪一栏放术语高亮。

## Blackframe Aligned 正式版中的处理

建议后续正式交付版采用：

```text
blackframe-aligned
```

结构：

```text
N 行 x 2 列
每个源段落一行
外框黑线保留
中间竖线保留
内部横线隐藏或极浅
左栏永远英文
右栏永远中文
```

每一行的写入逻辑：

### zh_to_en

```text
left cell:
  英文译文
  克隆中文源段落样式骨架
  替换文本
  字体改 Times New Roman

right cell:
  中文原文
  尽量保留原始 OOXML
  术语高亮/批注标在这里
```

### en_to_zh

```text
left cell:
  英文原文
  尽量保留原始 OOXML
  术语高亮/批注标在这里

right cell:
  中文译文
  克隆英文源段落样式骨架
  替换文本
  字体改中文字体
```

这样可以同时满足：

```text
左英右中
视觉对齐由 Word 表格引擎保证
源文 OOXML 保真
译文继承格式
后续英译中可扩展
```

## 真实表格中的处理

真实表格不能简单使用正文 blackframe 行表逻辑。应根据产品选择不同策略。

### 策略 A：单元格内上下堆叠

当前模式：

```text
source text
translation text
```

方向处理：

```text
zh_to_en:
  中文原文
  英文译文

en_to_zh:
  英文原文
  中文译文
```

优点：

- 最保留原始表格网格。
- 简单稳定。

缺点：

- 宽表拥挤。
- 中英左右固定认知不明显。

### 策略 B：复制表格

交付版候选：

```text
英文表
中文表
```

方向处理：

```text
zh_to_en:
  英文译表 + 中文原表

en_to_zh:
  英文原表 + 中文译表
```

关键原则仍然是：

```text
英文在前/左，中文在后/右
源文表尽量保留原 OOXML
译文表克隆源表结构后替换文本
```

### 策略 C：单元格内小双栏

暂不建议首版实现，复杂度较高。

## Page Break / Section Break 处理

分页和分节也应按源文结构保留，而不是按左右栏硬编码。

原则：

```text
显式分页符来自源文 block
章节标题的 page_break_before 来自源文 block
keep_with_next 来自源文 block
表题与表格绑定来自源文 block
```

在 `blackframe-aligned` 中，分页信息应附着在对应行或行前段落上。

对于英译中：

```text
分页符仍来自英文源文结构
但输出位置要作用于整行，而不是只作用于左格
```

## 术语高亮与审计

术语高亮默认标记 source column。

```text
zh_to_en:
  标右栏中文术语

en_to_zh:
  标左栏英文术语
```

批注内容应包含：

```text
source term
target term
glossary row
policy level
direction
```

后续可以扩展：

```text
译文列标记术语落实位置
```

但首版建议保持 source column 标记，避免误伤译文。

## 审计报告增强

为支持双向，建议报告中明确输出：

```json
{
  "direction": "en_to_zh",
  "left_language": "english",
  "right_language": "chinese",
  "source_column": "left",
  "translation_column": "right",
  "source_ooxml_preserved_column": "left",
  "term_mark_column": "left"
}
```

对于中文输入：

```json
{
  "direction": "zh_to_en",
  "source_column": "right",
  "translation_column": "left",
  "source_ooxml_preserved_column": "right",
  "term_mark_column": "right"
}
```

这样后续验收不会混淆“左栏/右栏”和“源文/译文”。

## 需要 ClaudeCode 重点评审的问题

### 1. OOXML 克隆粒度

需要讨论：

```text
source column 是否 deep-clone 原段落 OOXML？
translation column 是否 clone 段落 skeleton 后替换 runs？
```

风险：

- 直接 `.text = ...` 会丢 run 样式。
- deep clone 后替换 run 文本可能保留更多样式，但实现复杂。

### 2. 英译中时中文字体如何确定

候选：

```text
宋体
等线
继承文档 theme 中的 EastAsia 字体
```

建议优先：

```text
继承原文段落样式骨架 + 设置 EastAsia 字体
```

### 3. 英文源文中的术语高亮是否会破坏原 OOXML

如果 source column deep-clone 原文 OOXML，再插入高亮/comment，可能破坏原 run 结构。

需要决定：

```text
高亮版允许轻微改写 run
无高亮版必须最大保真
```

### 4. blackframe-aligned 是否适用于英译中正式版

理论上适用，因为它固定左英右中。

但需要真实英文 Word 样本验证：

```text
英文原文在左栏是否保留标题/编号/分页
中文译文在右栏是否继承格式但不破坏中文字体
```

### 5. 真实英文合同样本

后续必须新增至少一个真实英文输入测试：

```text
英文合同/技术文件 docx
配套术语 Excel
输出左英右中
源文样式保留在左栏
译文样式继承在右栏
```

## 推荐验收标准

### 中文输入 zh_to_en

```text
左栏为英文译文
右栏为中文原文
右栏保留源文样式
左栏继承格式并使用 Times New Roman
术语高亮在右栏源文
```

### 英文输入 en_to_zh

```text
左栏为英文原文
右栏为中文译文
左栏保留源文样式
右栏继承格式并使用中文字体
术语高亮在左栏源文
```

### 共同验收

```text
外层黑框保留
左右视觉对齐由 Word 表格行保证
显式分页符继承
章节标题 keep_with_next
真实表格按选定策略处理
审计报告明确 source/translation/left/right 角色
```

## 一句话结论

后续英译中一定会推翻“右栏永远保留源文 OOXML”的假设。正确做法是：

```text
左栏永远英文，右栏永远中文；
源文列保留原 OOXML，译文列继承源文格式骨架；
具体哪一列是源文，由 direction 决定。
```

这套角色模型必须先定下来，再实现 blackframe-aligned 或其他正式版 writer。
