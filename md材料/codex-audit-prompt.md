# 给 Codex 的提示词：术语召回审计可视化（新功能）

> 目标：把现有「术语证据链」从隐形数据，变成**可审计的可视化产物**——让人能直接看到这次翻译到底用了词表里的哪些条目、各是什么状态。
> 严禁硬编码任何样例词汇/合同内容，一切由 run 实际数据驱动。
> 不要改翻译引擎核心（并发/缓存/补正/JSON 回退/失败隔离）与已验收的结构保真输出，本功能是**下游新增的审计关注点**。

---

## 一、先厘清概念（务必照此理解，否则会建错）

术语**不是 LLM 召回的**——是本地匹配器从词表召回（match），过滤后**注入**（inject）进 prompt，LLM 只负责**遵守**（honor）。三个集合逐级收窄，且**互不相等**：

```
词表 42254 条
   │ 匹配器在原文命中
   ▼
matched（命中）
   │ 过滤（单字 <2、冲突/消歧、批次原因）
   ▼
injected（实际注入 prompt）   ← 与 matched 不等！
   │ LLM 翻译
   ▼
honored（译文用了） / missing（没用） / corrected（补正救回）
```

**审计的核心价值就是把这三个集合的差异显式化**：哪些命中却被过滤、哪些注入却没遵守、哪些靠补正救回。只标「用没用」是浪费这个功能。

---

## 二、已确认的产品决策

| 决策 | 选择 |
|------|------|
| 高亮粒度 | **多态热力图**（按状态上色，非二元用/未用） |
| 产出格式 | **两份 xlsx**：原词表高亮副本 + 聚焦的中英对照审计表 |
| 高亮范围 | **只高亮用到的行**（42254 行里仅命中/注入的几十条上色，其余原样） |

---

## 三、上游必须补的「血缘」（可审计的前提）

证据必须在**发生当下捕获**，不能事后重构（词表有 2520 冲突、2042 重复对，事后 join 会歧义）。

1. **`Term` 增加 `row_index`**：记录该条来自 Excel 第几行（含表头偏移）。注意 dedup/归一化会把多行折叠成一条，要保留「一词多行」的所有原始行号（如 `row_indices: List[int]`）。
2. **`TermHit` 增加 `glossary_row`**（或 `glossary_rows`）：把每次 occurrence 串回词表 entry。
3. **translate 阶段落盘 `prompt_terms`**：记录每个请求**实际注入**了哪些术语（按 segment 或按 batch）。这是 injected 集合的**唯一真相来源**，不允许用「命中集」假装。落到 `05_translate/prompt_terms.json`。

---

## 四、新增 `audit` 阶段与两个模块

流水线位置（纳入 manifest 与 `--from-stage` 回溯，可单独重跑）：

```
glossary → translate(落 prompt_terms) → validate → [audit] → output
```

**聚合与渲染分离**（聚合一份逻辑，渲染可多格式）：

### `audit_collector.py`（聚合）
读 `term_hits.json` / `prompt_terms.json` / `translations.jsonl` / `term_report.json`，产出两种粒度：
- **entry 级**（驱动 Excel 高亮）：每个被用到的词表行 → `status` + 命中次数 + 涉及的 `segment_id` 列表。
- **occurrence 级**（驱动对照表）：每次命中一行，字段：
  `segment_id, source_term, expected_target, source_snippet, glossary_row, in_prompt, present_after_translation, corrected, final_status`。

### `audit_export.py`（渲染）
把聚合数据写成 xlsx。

---

## 五、五状态色板（多态热力图）

| status | 含义 | 建议色 |
|--------|------|--------|
| `injected_honored` | 注入且译文遵守 | 绿 |
| `injected_corrected` | 注入→漏译→补正救回 | 浅绿 |
| `injected_missing` | 注入但译文仍未用（补正也没救回） | 红 |
| `matched_filtered` | 命中但被过滤（单字/冲突），未注入 | 灰 |
| `matched_not_injected` | 命中但因批次等原因未进 prompt | 黄 |

> 颜色值自定，但必须五态可区分。状态判定全部由 run 数据推导，不硬编码词。

---

## 六、两份产物（落 `runs/<run_id>/07_audit/`）

1. **`glossary_highlighted.xlsx`**：
   - **复制用户原始词表**（保留其原有格式/列），用 openpyxl 在副本上操作。
   - **只给用到的行**打 `PatternFill`（按五状态色板），其余 42k 行原样不动——**只遍历用到的行打色，不重写整表**。
   - 新增一个「图例 + 汇总」sheet：列出五状态的含义、颜色、各自计数。
   - 价值：审计者打开的是**他们自己给的那张表**，直接看到系统动了哪几条、各什么状态。

2. **`term_audit.xlsx`**：
   - 聚焦的中英关键词对照表，**只列命中术语**（不是全表）。
   - 每行 = 一次 occurrence（或按 entry 聚合并可展开多 occurrence），带完整证据链字段（见四）。
   - 可排序/筛选（如按 `final_status` 筛出所有 `injected_missing`）。

---

## 七、验收标准

1. 跑 `输入.docx` 后 `07_audit/` 生成两份 xlsx，均可用 Excel 打开。
2. `glossary_highlighted.xlsx` 中**只有本次用到的行**被上色，色与状态对应，汇总 sheet 计数与 occurrence 数据一致。
3. `term_audit.xlsx` 每条命中可追到 `识别(glossary_row)→注入(in_prompt)→校验(present_after)→补正(corrected)→最终(final_status)`。
4. 故意构造一个「命中但被单字过滤」和一个「注入但漏译」的用例，二者在高亮副本里分别显示为 `matched_filtered`(灰) 和 `injected_missing`(红)，证明多态可分。
5. `prompt_terms.json` 内容 = 实际注入，且 ≠ 原始命中集（能体现过滤差异）。
6. `audit` 阶段纳入 manifest，`--from-stage audit` 能复用前置产物只重渲染审计表。
7. 既有测试保持绿；新增 collector 状态判定、export 上色、血缘透传（row_index/glossary_row/prompt_terms）的测试。
8. 全程无 API Key 落盘；无样例词硬编码；不重写 42k 整表。

---

## 八、不要做 / 边界

- 不要事后用 (en,zh) join 词表来反推血缘——必须透传行号（词表有大量冲突/重复，join 歧义）。
- 不要给全表 42k 行上色（已定：只高亮用到的行）。
- 不要把审计逻辑塞进 glossary/translator 核心——独立 collector + export 模块。
- 不要改动翻译引擎与结构保真输出。
- 一词多行（dedup 折叠）要能正确高亮其所有原始行，不可只标一行或漏标。

---

## 九、返工要点（第一版核对结果，必须修）

第一版功能跑通、文件生成、100 测试绿，但**审计的核心价值是空的**——五态退化成三态、血缘没真串上、高亮副本实际没东西。根因是「血缘没真透传 + prompt_terms 走事后重构捷径」，恰好是本提示词反复强调必须做对的两点。逐条修：

**1. 🔴 `prompt_terms` 必须真实捕获，不许事后重构。**
- 现状：`pipeline._build_prompt_terms(hits)` 从命中集重构，把**所有命中**都标 `in_prompt=True`。
- 后果：injected 恒等于 matched，`matched_not_injected`（黄）永远不出现，过滤差异被抹平。
- 要求：由 **translator 在构造每个请求时真实记录**实际注入的 term（按 batch），回传并落盘 `05_translate/prompt_terms.json`。删掉 `_build_prompt_terms` 这条捷径。

**2. 🔴 被过滤的术语要进审计，否则 `matched_filtered`（灰）是死代码。**
- 现状：单字（`len<2`）/冲突术语在 `glossary` 匹配阶段被静默丢弃，根本没成为 hit，审计层看不到；`_status()` 从不产出 `matched_filtered`。
- 要求：glossary 匹配时**记录「命中但被过滤」的条目**（带 glossary_row 与过滤原因），传入审计，标为 `matched_filtered`。实跑应能看到灰色行。

**3. 🟠 修 `TermHit.glossary_rows` 填充——实跑是 None。**
- 现状：字段加了，但匹配时没填，term_audit 表里 `glossary_rows` 全为 None。
- 连锁后果：collector 的 entry 聚合靠 glossary_rows → 全空 → `entry_count: 0` → **glossary_highlighted.xlsx 一行都没高亮**，高亮副本形同虚设。
- 要求：匹配产出 hit 时填入真实词表行号，确保 entry 聚合非空、高亮副本真的上色。

**4. 🟡 修 `corrected` 判定逻辑——当前恒假。**
- 现状：`corrected = in_prompt and key in missing_keys and present`，但 `report.missing` 是**补正后**仍缺失的集合；补正成功的项已不在其中，导致 `corrected` 永远 False（实跑 810 条无一为真）。
- 要求：用**补正前的 missing**（注入时缺失）与**补正后的 present**（最终出现）对比来判定 corrected，需要 term_verifier 暴露补正前后两个快照。

**5. 加验收第 4 条要求的测试（之前缺）。**
- 构造一个「命中但被单字过滤」用例 → 断言高亮副本出现 `matched_filtered`（灰）。
- 构造一个「注入但漏译且补正没救回」用例 → 断言出现 `injected_missing`（红）。
- 构造一个「命中但未进 prompt（批次原因）」用例 → 断言出现 `matched_not_injected`（黄）。
- 没有这三个断言，多态热力图就会继续退化成三态而不被发现。

**核对口径**：修完后实跑 `输入.docx`，`audit_summary.json` 的 `entry_count` 必须 > 0；term_audit 的 `glossary_rows` 非空；五状态中至少 `matched_filtered`、`matched_not_injected` 能在专门构造的用例里出现，证明不是死代码。
