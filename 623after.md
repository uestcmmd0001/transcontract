# 623after 完整真实跑分析与反馈

> 依据：run `runs/623after2/20260623_080003_094528_输入`，qwen `Qwen3-80B`，**完整中文文档**（161 段全跑，非 smoke）。
> 核对方式：独立读取原始 `输入.docx` / 输出 docx / 各阶段产物，不依赖程序自报。
> 结论：这是目前最好的一版——结构保真彻底过关、强污染清零、长词缺口能自动检出。但暴露了术语噪声的下一层，需继续治理。

---

## 一、大幅改善（实测确认，先肯定）

| 项 | 结果 |
|----|------|
| 结构保真（完整文档） | ✅ 505 段 / 342 空段 / `lost_styles:0`，左右栏一致，完美 |
| 最严重污染清零 | ✅ `feed（mecc.）`=0、`8.26 Define`=0、`milloperator`=0、`qualityof`=0、`characteristicfeature`=0（全文计数为 0） |
| 标题翻译 | ✅ 「1. 术语及定义」→ `Terms and Definitions`（上一版是 `8.26 Define, Establish`） |
| INCOTERMS 误伤修复 | ✅ 全文保留 8 处，不再被粘连规则误过滤 |
| 长词覆盖检测 | ✅ 新增 `term_coverage_gaps.json`，检出 62 处「复合词只命中泛化短词」（`技术文件→file`、`适用范围→range`、`合同生效日期` 区域），供人工补词表 |
| 审计分布 | ✅ 健康：`injected_honored:416 / matched_filtered:426 / soft_not_used:174 / injected_missing:138 / filtered_low_quality:43 / soft_used:37 / injected_corrected:20` |

高亮版 `bilingual_marked.docx`：在中文原文列对 574 处命中术语打黄色底色（单色），标出「哪些词是术语驱动的」，供人工快速审阅。与 `glossary_highlighted.xlsx`（词表上的多态热力图）是两个互补产物，定位清晰。

---

## 二、下一层问题（本轮新暴露，建议继续治理）

### 问题 1：🟠 仍有一层脏词漏过质量过滤、被当 hard 注入

`term_report.missing_before_correction` 里可见一批仍在硬注入的坏译法，分三类：

- **无虚词的双词粘连（现有规则漏网）**：
  - `试运行 → commissioningoperation`（commissioning+operation 无空格）
  - `原料 → rawmaterial`
  - 现有 `glued_function_word` 只抓「合法词+虚词+合法词」，这类**两个实词直接粘连、不含虚词**的漏过了。
- **噪声残渣**：
  - `说明 → PLC-designation PLC`、`地址 → PLC address PLC`（`PLC` 前后缀噪声）
  - `类设备 → class 0equipment 0`（夹了数字 `0` 的垃圾串）
- **语义错译（格式合法、含义错）**：
  - `协议 → protocol`（合同语境应为 agreement）
  - `提供 → offer`（应为 provide）
  - 这类**格式规则判不出**，属于词表内容本身翻译错误。

### 问题 2：🟡 `injected_missing` 指标把「好」和「坏」混为一谈

全文 `injected_missing:138`（占 574 命中的 24%），但其中**很大一部分是模型正确地拒绝了坏词表**：

- 词表强制 `提供→offer`，模型正确输出 `provide` → 审计记 `injected_missing`（失败）。
- 词表强制 `协议→protocol`，模型用了 `agreement` → 审计记 `injected_missing`（失败）。

即该指标**把「模型无视好术语（真失败）」与「模型纠正坏术语（实际正确）」混在一起**。`corrected_term_count:19 / correction_still_missing:118`——这 118 里掺了不少「模型救了词表的场」。后果：审计会低估真实译文质量，并误导「命中率要提高」的方向（部分 missing 其实是好事，不该去强行拉高）。

---

## 二之补：翻译精度评估（整合 Codex 全文阅读 + 独立核对）

Codex 通读全文后的三层结论，经独立核对成立：**大意基本可读 / 合同英文风格不稳 / 术语执行未达验收级**。

### A. 语义可读，但合同固定表达不稳

- 多数条款忠实，无大面积漏译/乱序/幻觉，161 段全有结果、失败 0。
- 但合同固定表达偏机翻：`合同生效日期→Order effect date`（应为 `Contract Coming into force Date` / `Effective Date`）、`工作范围→range of work`（应为 `Scope of Works`）、`机能障碍→functional handicap`（应为 `malfunction`）。
- 与组长样例对比：样例像同一套人工合同体系（`Scope of Works`/`Delivery Schedule`/`Annex`/`shall have the meaning described in Article...`），当前 Qwen 输出像逐句机翻——能读，但不是「同一套合同译法」。这类需「合同固定短语表 / 风格记忆」，非普通 prompt 能解。

### B. 术语落实率 76% 是被**系统性低估**的——verifier 度量本身有偏差（关键）

报告 `hard hits:574 / present:436 / missing:138`，落实率约 76%。但这个数**偏低，因为 verifier 的匹配尺子有系统性误判**。

独立测 `term_verifier._contains_target`（英文用词边界正则 `(?![a-z0-9])`）：

| 术语 | 译文实际含 | verifier 判定 |
|------|-----------|--------------|
| `manufacture` | `manufactured` | **False（误判 missing）** |
| `attachment` | `Annex`（同义） | False |
| `commissioningoperation` | `commissioning operation`（空格） | False |
| `offer` | `provide`（合理替换） | False |

`manufacture` 本是 `manufactured` 的词根前缀，纯字符串包含能匹配，但 verifier 的**词边界**因后接 `d` 主动拒绝 → **派生词/复数/大小写变体全被误判 missing**。所以 138 这个数里混入了「模型用了正确派生形态、只是 verifier 不认」的假失败。**先校准尺子，再谈落实率。**

### C. 138 missing 分三类（不能一概当失败）

1. **词表强制泛词，模型合理拒绝**（实为正确）：`提供→offer`(缺26)、`附件→attachment`(缺10)、`时间→time`(缺8)、`性能→property`(缺7)、`通过→pass`(缺6)——模型常译成 `provide/Annex/schedule/performance/by`，更合理。
2. **词表格式问题导致匹配不上**：`试运行→commissioningoperation`(缺16，粘连) + verifier 不归一化。
3. **verifier 误判**（B 节）：派生词/同义被词边界拒绝。

真正「模型无视了好术语」的硬失败，远少于 138。

### D. 补正闭环效果有限

`correction_count:161 / corrected_term_count:19 / still_missing:118`：几乎每段都试了补正，真正救回仅 19。原因：① 部分目标译法本身不合理，模型不愿强塞；② 形态/大小写/空格差异导致 verifier 仍判 missing；③ 二次补正 prompt 不够强（未逐项要求「修正后每个术语是否出现」）。

### 定位结论

当前结果适合：**快速中英对照草稿 / 内部理解版 / 术语召回审计流程验证**；不适合：**正式合同交付 / 组长样例级 / 术语验收版**。最大瓶颈不是 Qwen 单独的问题，而是**词表质量 + 术语强制策略 + verifier 度量 + 合同固定表达记忆**这四者尚未治理到位。

---

## 三、修复建议（按优先级）

> 优先级排序原则：**先校准度量，再决定改多少**。当前所有质量判断都建立在一个有系统性偏差的尺子（verifier）上，先修尺子，否则会对着虚高的 missing 数过度清洗词表。

### P1（最高）：verifier 形态归一化 + 同义白名单 —— 先校准尺子

- 英文匹配支持词根/派生/复数/大小写归一化：`manufacture` 应匹配 `manufactured/manufacturing`；空格归一化让 `commissioning operation` 匹配 `commissioningoperation`。
- 可选同义白名单：`attachment≈Annex` 等高频合同同义不算 missing。
- 价值：纯度量修正，不动词表/prompt，立刻让 76% 反映真实落实率，避免误导后续施工力度。
- **此项必须排第一**，因为后面所有"missing 还剩多少"的判断都依赖它准确。

### P2：`injected_missing` 区分「模型纠正了坏词」

1. **补粘连/噪声过滤规则**（扩展 `assess_term_quality`，仍由数据特征驱动、不硬编码具体词）：
   - 无空格的双实词粘连：如能切成两个独立英文词且无空格（`commissioningoperation`、`rawmaterial`）→ 判 low_quality 或 suspicious_glued。
   - 含数字的异常串：英文译法内部夹独立数字 token（`class 0equipment 0`）→ 判 low_quality。
   - 重复标记/缩写噪声：同一缩写在译法首尾重复（`PLC ... PLC`）→ 判 low_quality 或清洗。

2. **`injected_missing` 区分「模型纠正了坏词」**：
   - 当一个 hard term 被判 missing，但该 term 本身被 `term_policy` 判可疑、或模型给出的是更合理的常见译法时，新增一个状态（如 `overridden_by_model` / `missing_low_quality_term`），不计入「失败」。
   - 目的：让命中率/审计如实反映「模型无视好术语」的真问题，而不是把「模型纠错」也算成失败。

### P3：词表内容治理（内容工程，量大，放在度量校准之后）

- 清洗/降级污染项：`提供→offer`、`性能→property`、`通过→pass`、`试运行→commissioningoperation` 这类强制泛词或格式坏项。
- 增加**合同固定短语表**（长词优先）：`工作范围→Scope of Works`、`合同生效日期→Contract Coming into force Date`、`交货时间表→Delivery Schedule` 等。这正是 `term_coverage_gaps.json` 已在检出的缺口，可据其清单补充。
- **顺序提醒**：务必在 P1（verifier 校准）之后做，先看真实 missing 还剩多少，再决定清洗力度，避免为虚高的 missing 数过度施工。

### P4：语义错译靠检出供人工复核，不自动硬注入

- `协议→protocol`、`提供→offer` 这类格式合法、语义错的，过滤规则治不了。
- 沿用 `term_coverage_gaps.json` 的思路，把「存疑硬术语」单列一份供人工复核，而不是无条件硬注入。

### P5：prompt 与补正策略

- prompt 从泛化的 "professional translator" 改为明确贴近**工程/合同英文（FIDIC 风格）**，引入合同固定表达倾向。
- 补正阶段只补**真正高价值 hard term**，不对大量泛词硬补；二次补正 prompt 要求逐项列出「修正后每个术语是否出现」。

---

## 四、核对口径（防自报造假）

- **verifier 校准验证**：`manufacture` 必须匹配 `manufactured`、`commissioning operation` 匹配 `commissioningoperation`；校准后重算落实率，与校准前对比（应明显高于 76%，因消除了形态误判）。
- 用独立脚本统计全文译文中 `commissioningoperation`、`rawmaterial`、`PLC`、`class 0equipment` 等噪声出现次数，修复后应显著下降或归零。
- `injected_missing` 拆分后，「真失败（模型无视好术语）」与「模型纠正坏术语」「verifier 误判」应能在 `term_audit.xlsx` 分列查看。
- `term_coverage_gaps` / 存疑硬术语清单可被人工逐条复核（含 segment_id、源词、译法、glossary_row）。
- 既有通过项（结构保真、强污染清零、INCOTERMS 保留）不得回归。

---

## 五、总体判断

- **可向组长展示的成果**：完整合同结构保真 + 强污染清零（`8.26 Define`/`for feed` 消失、`Terms and Definitions` 正确）+ 术语证据链（高亮版 + 审计 xlsx + 覆盖缺口）。这是「翻译链路可信 + 版式稳定 + 可审计」的完整闭环。
- **当前定位**：适合快速中英对照草稿 / 内部理解版 / 术语审计流程验证；**不**适合正式合同交付 / 组长样例级 / 术语验收版。
- **最大瓶颈不是 Qwen 单独的问题**，而是四件事尚未治理到位：① verifier 度量有系统性偏差（先修）；② 词表内容质量（粘连/噪声/语义错译）；③ 术语强制策略（泛词不该硬塞）；④ 合同固定表达记忆缺失（长词/风格）。
- **施工顺序的核心提醒**：先校准 verifier（P1）拿到真实落实率，再决定词表清洗与固定短语表的投入力度——否则会对着一个虚高的 missing 数过度施工。方向正确，剩余是度量校准 + 词表质量精细化，不是架构问题。
