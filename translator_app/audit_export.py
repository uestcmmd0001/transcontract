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
}

STATUS_LABELS = {
    "injected_honored": "注入且译文遵守",
    "injected_corrected": "注入后漏译，补正救回",
    "injected_missing": "注入但最终仍缺失",
    "overridden_by_model": "注入术语未出现，但模型使用了更合理替代表达",
    "matched_filtered": "命中但被过滤，未注入",
    "matched_not_injected": "命中但未进入 prompt",
}


def export_audit_xlsx(glossary_xlsx: Path, output_dir: Path, audit: AuditData) -> Dict[str, Path]:
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    term_audit_path = output_dir / "term_audit.xlsx"
    highlighted_path = output_dir / "glossary_highlighted.xlsx"
    _write_term_audit(term_audit_path, audit)
    _write_highlighted_glossary(Path(glossary_xlsx), highlighted_path, audit)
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


def _status_counts(audit: AuditData) -> Dict[str, int]:
    counts: Dict[str, int] = {}
    for entry in audit.entries.values():
        status = entry["status"]
        counts[status] = counts.get(status, 0) + 1
    return counts
