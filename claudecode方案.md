# ClaudeCode 方案：英转中后验术语润色技术路线

## 1. 方案定位

本方案与 codex 方案目标一致，均为后验模式（`--term-mode posterior`），核心差异在模块拆分粒度、数据模型设计、Pass 2 Prompt 结构，以及对现有代码的改动边界。

后验模式的核心思路：

```
自由翻译（Pass 1） → 词表对齐（align） → LLM 术语润色（Pass 2） → 审计与输出
```

Pass 1 不注入任何词表约束，让 LLM 在最大上下文自由度下完成翻译。Pass 2 以中间译文 + 词表对齐差异为输入，做最小化术语修订。脏数据的容忍由 Pass 2 的 LLM 语义判断提供，而非规则过滤。

---

## 2. 整体流程变更

### 现有先验流程

```
extract → detect → chunk → glossary → translate(+terms) → validate → audit → output
```

### 新后验流程

```
extract → detect → chunk → translate_free ─┐
                                           ├─→ align → term_rewrite → audit → output
                         └── glossary ────┘
```

`translate_free` 与 `glossary` 互相独立，可以并发执行，二者都完成后进入 `align`。

阶段对比：

| 阶段 | 先验 | 后验 | 说明 |
|------|------|------|------|
| extract | ✓ | ✓ 复用 | 无变化 |
| detect | ✓ | ✓ 复用 | 无变化 |
| chunk | ✓ | ✓ 复用 | 无变化 |
| glossary | 在 translate 前 | 在 translate 后（并发） | 顺序调整，逻辑不变 |
| translate | 注入 hard/soft terms | translate_free，无注入 | Pass 1 |
| validate | LLM 纠错 | 合并入 align | 功能被 align 覆盖 |
| align | 无 | **新增** | 差异计算核心 |
| term_rewrite | 无 | **新增** | Pass 2 LLM 润色 |
| audit | 现有字段 | 扩展字段 | 新增中间译文溯源 |
| output | ✓ | ✓ 复用 | 无变化 |

---

## 3. Stage 1：translate_free

### 职责

无术语约束的纯 LLM 翻译。要求 LLM 同时返回自身使用的术语映射（`term_map`），用于后续 align 阶段加速对齐。

### System Prompt（translate_free 模式）

```
You are a professional contract translator.
Translate every segment FROM English INTO Chinese.
Use formal written contract language.
Preserve numbers, clause numbers, dates, amounts, currencies, units, and product names.
Do not add explanations, markdown, or comments.
Any context entries are read-only references; do not translate them and do not include them in output.
Return only JSON array, one object per segment:
{
  "id": "...",
  "translation": "...",
  "term_map": {"source_term_en": "rendered_as_zh", ...}
}
term_map should include technical terms, equipment names, process names, and domain vocabulary you translated.
term_map is best-effort; omit entries you are not confident about.
```

与现有 `SYSTEM_PROMPT` 相比，移除了 "Follow the provided terminology" 指令，新增 `term_map` 输出要求。

### 输出结构

```json
{
  "segment_id": "seg-0021",
  "source": "The direct cooling water flows back to the swirl tank.",
  "text": "直接冷却水回流至涡流池。",
  "term_map": {
    "direct cooling water": "直接冷却水",
    "swirl tank": "涡流池"
  },
  "provider": "qwen",
  "model": "Qwen3-80B",
  "raw_status": "ok"
}
```

### 产物路径

```
runs/<run_id>/05_translate_free/
  translations.jsonl
  failed_segments.json
```

### 缓存 key

```
SHA256(segment_text + direction + prompt_version + model)
```

不含任何词表信息，命中率远高于先验方案。词表变更不会使 Pass 1 缓存失效。

---

## 4. Stage 2：glossary（并发执行）

与现有实现逻辑一致，调用 `glossary.match_with_audit()` + `apply_term_policy()`。

**差异点**：不再需要 `policy_level=hard` 的强制区分，因为 Pass 2 由 LLM 自行判断是否采纳，hard/soft 标签变为 LLM 的参考信息而非强制约束。仍保留 `filtered` 级别，filtered 不进入 Pass 2 prompt，只进审计。

**产物路径**：`03_glossary/term_hits.json`（同现有结构，无需改动）

---

## 5. Stage 3：align（新增）

### 职责

对每个有词表命中的 segment，将 `term_map`（LLM 自报）与词表目标做比对，生成 `TermCorrection` 列表。判断哪些 segment 需要进入 Pass 2，哪些可以直接复用中间译文。

### 对齐逻辑

```python
def align_segment(
    intermediate: IntermediateTranslation,
    hits: List[TermHit],
) -> AlignmentResult:
    corrections = []
    for hit in hits:
        # 优先从 LLM 返回的 term_map 查找
        current = intermediate.term_map.get(hit.source.lower())

        # Fallback：term_map 缺失时，尝试从译文反向推断
        # 仅作参考，允许为 None（Pass 2 prompt 中仍可正常工作）
        if current is None:
            current = _infer_rendering_heuristic(intermediate.text, hit)

        already_correct = (
            current == hit.target
            or _contains_target(intermediate.text, hit.target)
        )

        corrections.append(TermCorrection(
            segment_id=hit.segment_id,
            source_term=hit.source,
            glossary_target=hit.target,
            intermediate_rendering=current,      # 可为 None
            policy_level=getattr(hit, "policy_level", "hard"),
            needs_rewrite=not already_correct,
            glossary_rows=hit.glossary_rows,
        ))
    return AlignmentResult(
        segment_id=intermediate.segment_id,
        corrections=corrections,
    )
```

`_infer_rendering_heuristic` 是降级逻辑，无法推断时返回 `None`，Pass 2 prompt 在 `intermediate_rendering` 为空时仍能工作（LLM 依据上下文判断）。

### 跳过 Pass 2 的优化

如果一个 segment 的所有 TermCorrection 都是 `needs_rewrite=False`，该 segment 直接用中间译文作为最终结果，不触发 Pass 2 调用。这是主要的成本控制手段。

### 产物路径

```
runs/<run_id>/06_align/
  term_corrections.jsonl
  align_summary.json        # 统计：多少 segment 需要 rewrite，多少直接通过
```

---

## 6. Stage 4：term_rewrite（新增）

### 职责

只对 `has_rewrite_needed=True` 的 segment 发起 LLM 调用，做最小化术语修订。

### Pass 2 System Prompt

```
You are a professional contract translation editor.
You will receive a list of translation segments. Each segment has:
- source: the original English text
- current_translation: an existing Chinese translation
- term_corrections: terminology adjustments to apply

Your task:
1. Revise current_translation to use the required_term for each correction.
2. Minimize all other changes. Only adjust text immediately surrounding the changed term for grammatical consistency.
3. If a required_term would produce unnatural or broken Chinese, use your judgment to incorporate the term as naturally as possible.
4. You may output decision "model_better" if the current rendering is clearly more appropriate for the context — in that case, keep the current_translation unchanged.
5. Return only JSON array:
[{
  "id": "...",
  "translation": "...",
  "actions": [
    {
      "source_term": "...",
      "decision": "revised | already_ok | model_better | dirty_term_ignored",
      "before": "...",
      "after": "..."
    }
  ]
}]
```

### Pass 2 User Message 结构

```json
[
  {
    "id": "seg-0021",
    "source": "The direct cooling water flows back to the swirl tank.",
    "current_translation": "直接冷却水回流至涡流池。",
    "term_corrections": [
      {
        "source_term": "swirl tank",
        "current_rendering": "涡流池",
        "required_term": "旋流池",
        "policy_level": "hard"
      }
    ]
  }
]
```

`current_rendering` 为空时，省略该字段，LLM 依据 `current_translation` 自行定位。

### Pass 2 输出解析

```json
{
  "id": "seg-0021",
  "translation": "直接冷却水回流至旋流池。",
  "actions": [
    {
      "source_term": "swirl tank",
      "decision": "revised",
      "before": "涡流池",
      "after": "旋流池"
    }
  ]
}
```

### 回退机制

- Pass 2 整批失败 → 拆成单 segment 重试（复用现有 `_handle_batch_failure` 逻辑）
- 单 segment 失败 → 直接使用中间译文，audit 记录 `revision_failed`
- Pass 2 输出 JSON 解析失败 → 复用现有 `json_repair` 逻辑

### 缓存 key（Pass 2）

```
SHA256(intermediate_text + sorted(source_term+required_term pairs) + prompt_version + model)
```

Pass 1 与 Pass 2 缓存独立存储，互不影响。

### 产物路径

```
runs/<run_id>/06_post_rewrite/
  revised_translations.jsonl     # 仅包含实际发起 Pass 2 的 segment
  revision_actions.jsonl         # 每个术语的决策记录
  skipped_segments.json          # 直接复用中间译文的 segment id 列表
  failed_segments.json
```

---

## 7. 术语决策状态

Pass 2 的 `actions` 中，每个术语的 `decision` 取值：

| 状态 | 含义 | 是否修改译文 |
|------|------|------|
| `already_ok` | 中间译文已符合词表，align 阶段判定，不进入 Pass 2 | 否 |
| `revised` | Pass 2 按词表修订了译文 | 是 |
| `model_better` | LLM 判断当前译法更符合上下文，未采纳词表 | 否 |
| `dirty_term_ignored` | LLM 判断词表项质量低或语义不匹配 | 否 |
| `revision_failed` | Pass 2 调用失败，回退中间译文 | 否 |

这些状态直接写入 audit，解释每个术语被改、被保留或被忽略的原因。

---

## 8. 数据模型变更

在 `models.py` 新增三个 dataclass，不修改现有模型：

```python
@dataclass
class IntermediateTranslation(TranslationResult):
    """Pass 1 的翻译结果，含 LLM 自报的术语映射"""
    term_map: Dict[str, str] = field(default_factory=dict)

    def to_dict(self):
        d = super().to_dict()
        d["term_map"] = self.term_map
        return d


@dataclass
class TermCorrection:
    """单个术语的对齐与修订需求"""
    segment_id: str
    source_term: str
    glossary_target: str
    intermediate_rendering: Optional[str]   # None 表示无法推断
    policy_level: str                       # hard / soft
    needs_rewrite: bool
    glossary_rows: List[int] = field(default_factory=list)

    def to_dict(self):
        return asdict(self)


@dataclass
class AlignmentResult:
    """一个 segment 的完整对齐结果"""
    segment_id: str
    corrections: List[TermCorrection] = field(default_factory=list)

    @property
    def has_rewrite_needed(self) -> bool:
        return any(c.needs_rewrite for c in self.corrections)
```

---

## 9. 新增文件

| 文件 | 职责 |
|------|------|
| `translator_app/term_aligner.py` | `align_segment()` 逻辑，term_map 对齐与 `needs_rewrite` 判断 |
| `translator_app/post_editor.py` | Pass 2 的 prompt 构造、LLM 调用、响应解析、回退逻辑 |
| `translator_app/post_audit.py` | 后验模式的 audit 数据聚合与 Excel 导出 |

`term_verifier.py` 的 `_contains_target` 工具函数被 `term_aligner.py` 复用，不做修改。

---

## 10. prompt.py 变更

新增两个 mode 常量：

```python
FREE_TRANSLATION_PROMPT_VERSION = "posterior-free-v1"
POST_REWRITE_PROMPT_VERSION = "posterior-rewrite-v1"
```

`get_system_prompt()` 扩展 `mode` 参数，支持 `"translate_free"` 和 `"term_rewrite"` 两个新值。

---

## 11. pipeline.py 变更

新增参数 `term_mode: Literal["prior", "posterior"] = "prior"`，先验流程完整保留。

后验分支的阶段列表：

```python
POSTERIOR_STAGES = [
    "extract", "detect", "chunk",
    "translate_free", "glossary",   # 并发
    "align", "term_rewrite",
    "audit", "output",
]
```

`translate_free` 与 `glossary` 的并发通过 `ThreadPoolExecutor` 实现，二者完成后顺序执行 `align`。

CLI `cli.py` 新增 `--term-mode [prior|posterior]` 参数，默认 `prior`，不破坏现有调用。

---

## 12. 运行目录结构（后验模式）

```
runs/<run_id>/
  01_extracted/
    blocks.json
  02_detect/
    direction.json
  04_chunks/
    chunks.json
  05_translate_free/
    translations.jsonl          # IntermediateTranslation，含 term_map
    failed_segments.json
  03_glossary/
    term_hits.json
    soft_term_hits.json
    filtered_term_hits.json
  06_align/
    term_corrections.jsonl
    align_summary.json
  06_post_rewrite/
    revised_translations.jsonl
    revision_actions.jsonl
    skipped_segments.json
    failed_segments.json
  07_audit/
    post_term_audit.xlsx
    audit_summary.json
  07_output/
    delivery/
      bilingual.docx
      bilingual_marked.docx
    review/
      bilingual_aligned.docx
```

最终译文合并规则：优先使用 `revised_translations.jsonl`；若 segment 在 `skipped_segments.json` 中，复用 `free_translations.jsonl`；若 segment 在 `failed_segments.json` 中，复用中间译文并在 audit 标记。

---

## 13. audit 字段扩展

在现有 `AuditOccurrence` 基础上新增：

| 字段 | 含义 |
|------|------|
| `intermediate_rendering` | LLM 在 Pass 1 中自然使用的译法 |
| `naturally_correct` | Pass 1 结果已与词表一致，无需 Pass 2 |
| `rewrite_applied` | Pass 2 是否实际修改了该术语 |
| `revision_decision` | Pass 2 返回的 decision 值 |
| `glossary_adopted` | 最终输出是否包含词表术语 |

---

## 14. 缓存策略

| | Pass 1 | Pass 2 |
|---|---|---|
| **key 组成** | segment_text + direction + prompt_version + model | intermediate_text + sorted(corrections) + prompt_version + model |
| **命中率** | 高（与词表无关） | 中（词表变化时才失效） |
| **缓存目录** | `cache/pass1/` | `cache/pass2/` |
| **独立存储** | 是 | 是 |

两个缓存目录独立，不与先验 `cache/translations/` 共用，避免 key 格式冲突。

---

## 15. 风险与降级

### 风险一：term_map 不可靠或缺失

控制：`term_map` 为 best-effort 输出，`align` 阶段缺失时降级为纯 `_contains_target` 比对。Pass 2 prompt 中 `current_rendering` 字段设为可选，LLM 依据上下文自行定位，功能不中断，只是 audit 中 `intermediate_rendering` 字段为空。

### 风险二：Pass 2 过度改写

控制：prompt 明确"minimize all other changes"；对比 `free_translation` 与 `revised_translation` 的 token 差异，超过阈值时标记 `needs_review`；`revision_actions` 提供逐术语 before/after 记录，可人工核查。

### 风险三：调用成本翻倍

控制：只有 `has_rewrite_needed=True` 的 segment 进入 Pass 2；Pass 1 缓存命中率远高于先验（无词表因子）；建议上线前统计"LLM 自然翻译已与词表一致"的比例，预估实际 Pass 2 触发率，通常专业词汇 LLM 本身翻译正确率不低，Pass 2 触发率可能远低于 100%。

### 风险四：JSON 输出不稳定

控制：沿用现有 `json_repair` 逻辑；批量失败拆单段重试；单段失败回退中间译文，audit 记录 `revision_failed`。

---

## 16. 实施优先级

| 优先级 | 任务 | 涉及文件 | 复杂度 |
|--------|------|----------|--------|
| P0 | Pass 1 prompt + translate_free 调用 | `prompt.py`, `translator/base.py` | 低，复用现有 HttpTranslator |
| P0 | `term_aligner.py` 实现 align 逻辑 | 新增文件 | 中，核心新逻辑 |
| P0 | `post_editor.py` 实现 Pass 2 调用与解析 | 新增文件 | 中，复用 `correct_terms` 框架 |
| P0 | `pipeline.py` 增加 posterior 分支 | `pipeline.py` | 中 |
| P1 | 新数据模型 | `models.py` | 低 |
| P1 | Pass 1/2 独立缓存 | `translation_cache.py` | 低 |
| P2 | audit 字段扩展 | `post_audit.py`, `audit_collector.py` | 低 |
| P2 | A/B 对比输出（同一文档同时运行两种模式） | `pipeline.py`, `cli.py` | 中 |

---

## 17. 验收实验建议

建议先做小规模 A/B 对比，不直接替换主流程。

**测试集**：从已有合同文档中选英文正文 30–50 段，覆盖：长句（20+ 词）、含设备名的技术条款、含数字和单位的规格段。

**对比组**：
- A 组：当前先验模式（`--term-mode prior`）
- B 组：后验模式（`--term-mode posterior`）

**验收维度**：
1. 中文译文自然度（人工评分 1–5）
2. 工程术语一致性（与词表对照）
3. Pass 2 触发率（触发 / 总 segment）
4. 脏词污染是否减少（`dirty_term_ignored` + `model_better` 比例）
5. 过度改写风险（`needs_review` 标记比例）
6. 审计表是否能解释每个术语的处理原因
