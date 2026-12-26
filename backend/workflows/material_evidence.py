"""Check candidate material locations against the frozen extraction before handoff."""
import json
import re

from backend.workflows.models import MaterialAnalysis, MaterialEvidence

_TABLE_FAILURE = "[Table extraction unavailable; do not invent source table rows.]"


def _source_pages(content):
    """Index only unambiguous page markers and complete tables from the saved extraction."""
    parts = re.split(r"(?m)^\[Page ([1-9][0-9]*)\]\r?\n", content)
    pages = {}
    for number, body in zip(parts[1::2], parts[2::2]):
        if number != str(len(pages) + 1):
            return {}
        text, marker, raw = body.replace("\r\n", "\n").rpartition("[Source tables, verbatim cells]\n")
        tables = []
        if not marker:
            text = body
        elif _TABLE_FAILURE not in text:
            try:
                tables = json.loads(raw)
            except (ValueError, RecursionError):
                pass
        pages[int(number)] = (text, tables)
    return pages


def _at(items, index):
    if isinstance(items, list) and index and index <= len(items):
        return items[index - 1]


def _unit_matches(unit, header, cell):
    """Compare complete source labels without conversions, token splitting or case folding."""
    unit = unit.strip()
    if not unit:
        return False
    # Only a whole header or a terminal, explicitly delimited label identifies
    # the unit. A slash, a magnitude prefix or a power is part of the label.
    header = header.strip()
    label = re.fullmatch(
        r"[^()（）\[\]【】/·×^*]*(?:\(([^()]+)\)|（([^（）]+)）|\[([^\[\]]+)\]|【([^【】]+)】)", header
    )
    if label:
        header_unit = label.group(label.lastindex).strip()
        if header_unit != unit:
            return False
    elif header != unit and re.search(r"[()（）\[\]【】/·×^*²³]", header):
        return False  # Ambiguous or conflicting notation cannot confirm a cell suffix.
    cell = cell.strip()
    number = re.match(r"[-+]?(?:[0-9]+(?:\.[0-9]+)?|\.[0-9]+)(?:[eE][-+]?[0-9]+)?", cell)
    if number:
        suffix = cell[number.end():].strip()
        if suffix:
            return suffix == unit
    return bool(label) or header == unit


def _locate(item, pages):
    def missing(reason):
        return MaterialEvidence(source="unverified", page=item.page if item.page in pages else None,
                                reason=reason)

    if item.source == "supplement":
        return MaterialEvidence(source="supplement", quote=item.quote, reason=item.reason)
    if item.source in ("unverified", "unknown"):
        return missing(item.reason or "来源未知。")
    if item.page not in pages or not item.quote.strip():
        return missing("缺少原页或原文。")
    text, tables = pages[item.page]
    if item.source == "table":
        table = _at(tables, item.table)
        header = _at(_at(table, 1), item.column)
        cell = _at(_at(table, item.row), item.column)
        if not item.header.strip() or header != item.header or cell != item.quote:
            return missing("原表、表头或单元格无法核对。")
        if item.unit and not _unit_matches(item.unit, header, cell):
            return missing("无法从表头或单元格核对完整单位。")
        return MaterialEvidence(source="table", page=item.page, table=item.table, row=item.row,
                                column=item.column, header=header, unit=item.unit, quote=cell)
    if item.quote not in text:
        return missing("原页找不到对应文字。")
    if item.source == "formula":
        if not item.conditions.strip() or item.conditions not in pages.get(item.condition_page, ("", []))[0]:
            return missing("公式适用条件无法在指定页核对。")
        return MaterialEvidence(source="formula", page=item.page, quote=item.quote,
                                condition_page=item.condition_page, conditions=item.conditions)
    return MaterialEvidence(source="text", page=item.page, quote=item.quote)


def check_material(material: MaterialAnalysis, content: str) -> MaterialAnalysis:
    if not material.evidence and _TABLE_FAILURE not in content:
        return material
    pages = _source_pages(content)
    evidence = [_locate(item, pages) for item in material.evidence]
    # Extraction failures are known without relying on the model to report them.
    # Replaying the admission checkpoint must not append the same gap twice.
    for page, (text, _) in pages.items():
        if _TABLE_FAILURE in text:
            gap = MaterialEvidence(source="unverified", page=page, reason="表格提取失败，不得补写原表行。")
            if gap not in evidence:
                evidence.append(gap)
    data = material.model_dump()
    if any(item.source == "unverified" for item in evidence):
        data.update(analysis_status="insufficient", reason=material.reason or "部分教材证据无法核对，见各条 reason。")
    return MaterialAnalysis.model_validate({**data, "evidence": evidence})
