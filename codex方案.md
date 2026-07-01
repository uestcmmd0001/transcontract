# Codex 方案：英转中后验术语润色技术路线

## 1. 方案定位

当前讨论的核心变化是：不要在第一步翻译前把词表强行注入 prompt，而是先让大模型基于上下文完成一次自然翻译，再用词表对中间译文做后验术语润色。

建议把这个模式定义为：

```bash
--direction en_to_zh
--term-mode posterior
```

它的目标不是替代所有现有能力，而是作为一个可 A/B 对比的新模式。当前重点先放在英转中，因为英文原文有较稳定的词边界，更适合做源文侧术语召回；中文译文侧则交给 LLM 做语义对齐和局部润色，而不是机械字符串替换。

## 2. 为什么不做机械替换

第二阶段的难点容易被低估。不能简单地把词表目标词在译文里做字符串替换，原因有三点。

第一，存在跨语言对齐问题。自由翻译之后，系统并不知道英文原文中的某个 term 被翻译成了中文译文里的哪几个字。例如 `blast furnace` 可能被译成“高炉”，但词表要求“鼓风炉”。如果没有词级 alignment，程序很难可靠定位应该替换的位置。

第二，机械替换可能破坏语法和语感。中文没有显式词边界，直接替换词片段可能造成搭配不自然、句子断裂或上下文重复。复杂工程句里，这个风险比先验注入更难人工发现。

第三，后验不能消除词表维护成本。脏数据可以在后验阶段被过滤或忽略，但仍需要一套质量分层规则决定哪些词可以进入二次润色 prompt，哪些只进入审计。

因此，第二阶段应定义为 LLM 辅助的术语后验润色，而不是规则替换。

## 3. 总体流程

```mermaid
flowchart TD
    A["DOCX 输入"] --> B["docx_reader<br/>解析段落、表格、位置路径"]
    B --> C["chunker<br/>生成英文 segment"]
    C --> D["Stage 1<br/>纯 LLM 英译中"]
    D --> E["free_translations.jsonl<br/>自由译文中间结果"]

    C --> F["glossary matcher<br/>英文原文侧召回术语"]
    F --> G["term_policy<br/>质量分层：hard / soft / filtered"]
    G --> H["post_revision_tasks.jsonl<br/>每段候选术语与修订任务"]

    C --> I["Stage 2<br/>LLM 后验术语润色"]
    E --> I
    H --> I

    I --> J["revised_translations.jsonl<br/>最终译文"]
    I --> K["post_revision_actions.jsonl<br/>术语动作记录"]
    I --> L["post_term_audit.xlsx<br/>可审计表格"]

    J --> M["docx_writer<br/>左英文原文 / 右中文译文"]
    M --> N["bilingual.docx"]
    M --> O["bilingual_marked.docx"]
```

## 4. Stage 1：纯 LLM 翻译

第一阶段只负责翻译质量和上下文自然度，不注入专业词表。

### 输入

每个英文 segment：

```json
{
  "segment_id": "s00021",
  "source": "The direct cooling water flows back to the swirl tank.",
  "direction": "en_to_zh"
}
```

### Prompt 约束

这一阶段只保留通用翻译约束：

- 忠实原文，不增删信息；
- 使用正式工程、合同文体；
- 保留编号、数字、型号、单位、日期、金额；
- 不输出解释；
- 不引入词表硬约束；
- 尽量保持 segment 粒度，避免合并或拆散段落。

### 输出

建议输出到：

```text
05_translate/free_translations.jsonl
```

单行结构：

```json
{
  "segment_id": "s00021",
  "source": "The direct cooling water flows back to the swirl tank.",
  "direction": "en_to_zh",
  "text": "直接冷却水回流至涡流池。",
  "status": "ok",
  "provider": "qwen",
  "model": "Qwen3-80B"
}
```

## 5. Stage 2：词表后验润色

第二阶段负责术语一致性和可解释审计。它的输入不是单纯译文，而是：

- 英文原文；
- 第一阶段自由译文；
- 英文原文侧召回出的候选术语；
- 词表质量标签；
- 词表行号；
- 可选上下文窗口。

### 输入示例

```json
{
  "mode": "post_glossary_revision",
  "source_language": "english",
  "target_language": "chinese",
  "segment_id": "s00021",
  "source_text": "The direct cooling water flows back to the swirl tank.",
  "free_translation": "直接冷却水回流至涡流池。",
  "terms": [
    {
      "source": "swirl tank",
      "target": "旋流池",
      "glossary_rows": [1234],
      "policy_level": "hard"
    }
  ]
}
```

### Prompt 约束

第二阶段 prompt 的核心指令应是：

- 保持自由译文的语义、句式和流畅度；
- 只在确有必要时调整术语；
- 优先采用 high-confidence / hard 术语；
- 对低质量、明显错误、泛化短词或不合语境的词条可以忽略；
- 不重写整段，不增加解释；
- 输出严格 JSON；
- 必须说明每个候选术语的处理动作。

### 输出示例

```json
{
  "segment_id": "s00021",
  "revised_text": "直接冷却水回流至旋流池。",
  "actions": [
    {
      "source_term": "swirl tank",
      "target_term": "旋流池",
      "decision": "revised",
      "before": "涡流池",
      "after": "旋流池",
      "reason": "词表译法更符合工程语境"
    }
  ]
}
```

## 6. 术语决策状态

第二阶段不要只输出“命中/未命中”，需要记录每个术语的最终动作。建议状态如下：

| 状态 | 含义 | 是否修改译文 |
| --- | --- | --- |
| `already_ok` | 自由译文已经符合词表译法或等价表达 | 否 |
| `revised` | 已按词表修订译文 | 是 |
| `model_better` | 模型译法更符合当前语境，未采用词表 | 否 |
| `dirty_term_ignored` | 词表项低质量或明显错误 | 否 |
| `ambiguous_term_skipped` | 术语过短、过泛、容易误伤 | 否 |
| `not_found_in_translation` | 无法可靠定位译文对应表达 | 否或待人工 |
| `revision_failed` | 二次润色失败，回退自由译文 | 否 |

这样审计表能解释：为什么某个词被改、为什么某个词没改、为什么某个词被忽略。

## 7. 词表质量分层

后验模式仍然需要 `term_policy` 作为单一事实源，避免不同阶段的质量判断漂移。

建议分三层：

### hard

适合进入第二阶段 prompt，并要求 LLM 优先遵守：

- 多词专业短语；
- 设备名、系统名、工艺名；
- 项目专有译法；
- 人工确认过的高质量术语。

### soft

可以进入第二阶段 prompt，但不强制：

- 普通工程词；
- 有多种译法的词；
- 需要结合上下文判断的术语。

### filtered

不进入第二阶段 prompt，只进入审计或质量报告：

- 粘连词；
- 明显错拼；
- 数字/符号项；
- 单字、泛词；
- 目标译法为空；
- 一词多译混乱项；
- 明显与当前语境不匹配的低质量词。

## 8. 模块设计

建议在现有架构上增量增加后验模式，不推倒重来。

```text
translator_app/
  pipeline.py
    增加 term_mode: prior | posterior | hybrid
    posterior 下拆成 free_translate 与 post_glossary_revision 两阶段

  prompt.py
    FREE_TRANSLATION_PROMPT
    POST_GLOSSARY_REVISION_PROMPT

  post_editor.py
    build_revision_tasks()
    revise_translations()
    parse_revision_response()
    merge_free_and_revised_results()

  post_audit.py
    collect_post_revision_audit()
    export_post_audit_xlsx()

  term_policy.py
    继续作为词表质量判断的单一事实源

  translator/base.py
    增加 revision 调用能力，或复用通用 JSON batch 调用
```

不建议把第二阶段塞进 `term_verifier.py`。`term_verifier` 更适合作为校验器；后验润色是一个实际会改译文的新阶段，应独立成模块，便于测试和审计。

## 9. 阶段产物

建议后验模式的 run 目录如下：

```text
runs/<run_id>/
  01_extracted/
    blocks.json

  04_chunks/
    chunks.json

  05_translate/
    free_translations.jsonl
    failed_segments.json

  06_post_glossary/
    post_term_hits.json
    post_revision_tasks.jsonl
    revised_translations.jsonl
    post_revision_actions.jsonl
    post_term_audit.xlsx
    post_summary.json

  07_output/
    bilingual.docx
    bilingual_marked.docx
```

最终 Word 默认使用 `revised_translations.jsonl`。如果某个 segment 没有术语命中，直接复用 `free_translations.jsonl`。如果二次润色失败，也回退自由译文，并在审计表中标记 `revision_failed`。

## 10. 输出 Word 规则

英转中后验模式下，建议输出列规则固定为：

- 左栏：英文原文；
- 右栏：中文译文；
- 高亮版：可在英文原文侧标出 source term，在中文译文侧标出采用的 target term；
- 审计表中保留词表行号、处理状态、修订前后文本。

如果当前阶段仍不能完全保留 Word 原结构，应明确标注这是翻译质量验证版；正式交付版再处理目录、表格、页眉页脚、分页、复杂样式保真。

## 11. 风险与控制

### 风险一：二次润色过度改写

控制方式：

- prompt 明确“只改术语，不重写整段”；
- 对比 `free_translation` 与 `revised_translation`；
- 如果差异过大，标记 `needs_review`。

### 风险二：脏词仍污染译文

控制方式：

- `term_policy` 先过滤；
- filtered 不进入 prompt；
- LLM 仍可对 hard/soft 给出 `dirty_term_ignored` 或 `model_better`。

### 风险三：调用成本增加

控制方式：

- 只有命中 hard/soft 术语的 segment 才进入第二阶段；
- 无术语段直接复用自由译文；
- 对 revision task 做缓存，缓存键包含 source、free_translation、terms fingerprint、model、prompt_version。

### 风险四：JSON 输出不稳定

控制方式：

- 沿用 JSON repair；
- 批量失败拆单段；
- 单段失败回退自由译文；
- 审计中记录 `revision_failed`。

## 12. 验收实验

建议先做 A/B 小实验，而不是直接替换主流程。

### 测试输入

从 `输入3.docx` 中选英文正文 30 到 50 段，尽量避开复杂封面和目录，先看翻译质量。

### 对比组

- A 组：当前先验术语注入模式；
- B 组：后验模式，第一阶段自由翻译，第二阶段 LLM 术语润色。

### 验收维度

- 中文译文自然度；
- 工程术语一致性；
- 脏词污染是否减少；
- 二次润色是否过度改写；
- 审计表能否解释术语采用、跳过和修订原因；
- Word 输出是否满足左英文、右中文的基本查看需求。

## 13. 推荐结论

后验模式是值得实验的方向，尤其适合当前词表质量不稳定、但大模型英转中能力较强的场景。

推荐路线不是“翻译后机械替换”，而是：

```text
自由翻译 -> 英文源文侧术语召回 -> 词表质量分层 -> LLM 后验术语润色 -> 审计与输出
```

这样可以把第一阶段交给模型处理语境和流畅度，把第二阶段用于术语一致性和可解释审计。它比纯先验方案更不容易被脏词污染，也比机械后验替换更安全。

