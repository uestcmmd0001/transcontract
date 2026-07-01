import shutil
from pathlib import Path
from typing import Dict

from openpyxl import Workbook, load_workbook
from openpyxl.styles import PatternFill

from .audit_collector import AuditData


STATUS_COLORS = {
    "injected_honored": "C6EFCE",
    "injected_corrected": "E2F0D9",
    "injected_missing": "FFC7CE",
    "overridden_by_model": "FCE4D6",
    "matched_filtered": "D9E1F2",
    "matched_not_injected": "FFEB9C",
    "already_ok": "C6EFCE",
    "revised": "A9D18E",
    "model_better": "DDEBF7",
    "dirty_term_ignored": "FCE4D6",
    "revision_failed": "FFC7CE",
    "still_missing_after_rewrite": "FF9999",
    "soft_used": "E2F0D9",
    "soft_not_used": "FFF2CC",
    "injected_misused": "F4B183",
    "filtered_low_quality": "D9E1F2",
}

STATUS_LABELS = {
    "injected_honored": "注入且译文遵守",
    "injected_corrected": "注入后漏译，补正救回",
    "injected_missing": "注入但最终仍缺失",
    "overridden_by_model": "注入术语未出现，但模型使用了更合理替代表达",
    "matched_filtered": "命中但被过滤，未注入",
    "matched_not_injected": "命中但未进入 prompt",
    "already_ok": "后验检查：译文已自然使用词表术语",
    "revised": "后验 Pass 2 已按词表修订",
    "model_better": "后验 Pass 2 判断模型译法更合适",
    "dirty_term_ignored": "后验 Pass 2 判断词表项不适用",
    "revision_failed": "后验 Pass 2 修订失败",
    "still_missing_after_rewrite": "后验修订后仍缺失",
    "soft_used": "软术语已使用",
    "soft_not_used": "软术语未使用",
    "injected_misused": "注入了低质量术语且被使用",
    "filtered_low_quality": "低质量术语已过滤",
}


def export_audit_xlsx(glossary_xlsx: Path, output_dir: Path, audit: AuditData) -> Dict[str, Path]:
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    term_audit_path = output_dir / "term_audit.xlsx"
    glossary_path = Path(glossary_xlsx)
    highlighted_path = output_dir / f"glossary_highlighted{glossary_path.suffix.lower()}"
    _write_term_audit(term_audit_path, audit)
    _write_highlighted_glossary(glossary_path, highlighted_path, audit)
    return {
        "term_audit": term_audit_path,
        "glossary_highlighted": highlighted_path,
    }


def _write_term_audit(path: Path, audit: AuditData) -> None:
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Term Audit"
    headers = [
        "segment_id",
        "source_term",
        "expected_target",
        "override_target",
        "source_snippet",
        "glossary_rows",
        "in_prompt",
        "matched_before_translation",
        "present_after_translation",
        "corrected",
        "filter_reason",
        "final_status",
    ]
    sheet.append(headers)
    for row in audit.occurrences:
        sheet.append([row.get(header) for header in headers])
    workbook.save(path)


def _write_highlighted_glossary(source: Path, target: Path, audit: AuditData) -> None:
    shutil.copy2(source, target)
    if source.suffix.lower() == ".docx":
        _write_highlighted_word_glossary(target, audit)
        return
    workbook = load_workbook(target)
    sheet = workbook.active
    for row_index, entry in audit.entries.items():
        fill = PatternFill("solid", fgColor=STATUS_COLORS.get(entry["status"], "FFFFFF"))
        for cell in sheet[row_index]:
            cell.fill = fill
    summary = workbook.create_sheet("Audit Summary")
    summary.append(["status", "description", "count"])
    counts = _status_counts(audit)
    for status, description in STATUS_LABELS.items():
        summary.append([status, description, counts.get(status, 0)])
        summary.cell(row=summary.max_row, column=1).fill = PatternFill("solid", fgColor=STATUS_COLORS[status])
    workbook.save(target)


def _write_highlighted_word_glossary(target: Path, audit: AuditData) -> None:
    from docx import Document

    document = Document(str(target))
    table_row_index = 0
    for table in document.tables:
        for row in table.rows:
            table_row_index += 1
            entry = audit.entries.get(table_row_index)
            if entry is None:
                continue
            color = STATUS_COLORS.get(entry["status"], "FFFFFF")
            for cell in row.cells:
                _shade_word_cell(cell, color)

    summary = document.add_table(rows=1, cols=3)
    summary.rows[0].cells[0].text = "status"
    summary.rows[0].cells[1].text = "description"
    summary.rows[0].cells[2].text = "count"
    counts = _status_counts(audit)
    for status, description in STATUS_LABELS.items():
        cells = summary.add_row().cells
        cells[0].text = status
        cells[1].text = description
        cells[2].text = str(counts.get(status, 0))
        _shade_word_cell(cells[0], STATUS_COLORS[status])
    document.save(str(target))


def _shade_word_cell(cell, fill_color: str) -> None:
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    tc_pr = cell._tc.get_or_add_tcPr()
    for existing in tc_pr.findall(qn("w:shd")):
        tc_pr.remove(existing)
    shading = OxmlElement("w:shd")
    shading.set(qn("w:fill"), fill_color)
    tc_pr.append(shading)


def _status_counts(audit: AuditData) -> Dict[str, int]:
    counts: Dict[str, int] = {}
    for entry in audit.entries.values():
        status = entry["status"]
        counts[status] = counts.get(status, 0) + 1
    return counts
