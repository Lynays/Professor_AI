"""Read only the extracted task snapshot. Never reopen an upload during writing."""
import json
import re

from backend.workflows.models import LectureState


# Match the MCP PDF reader's default character allowance, counting JSON escapes here.
_LIMIT = 40_000
_PAGE_BUDGET = _LIMIT - 512  # Reserve space for the coverage notice.
_TABLES = "[Source tables, verbatim cells]\n"
_UNAVAILABLE = "[Table extraction unavailable; do not invent source table rows.]"


def _size(text: str) -> int:
    return len(json.dumps(text, ensure_ascii=False))


def _excerpt(page: str, budget: int) -> str:
    """Keep table boundaries intact even when one page exceeds the allowance."""
    text, marker, tables = page.rpartition(_TABLES)
    if marker:
        if _size(tables) <= budget:
            return f"[节选，仅发送原表，正文未发送]\n{marker}{tables}"
        # The extractor serializes tables as arrays of rows. Keep the header
        # with a contiguous prefix of whole rows, never a sliced JSON cell.
        try:
            parsed = json.loads(tables)
        except (ValueError, RecursionError):
            parsed = []
        if not isinstance(parsed, list) or not parsed or not isinstance(parsed[0], list):
            return "[表格无法核对，正文及表行均未发送]"
        rows = []
        for row in parsed[0]:
            budget -= _size(json.dumps(row, ensure_ascii=False))
            if budget < 0 or not isinstance(row, list):
                break
            rows.append(row)
        if rows:
            notice = f"[节选，仅发送第 1 表前 {len(rows)} 行，正文和其余表行未发送]"
            return f"{notice}\n{marker}" + json.dumps([rows], ensure_ascii=False)
    else:
        text = page
    notice = "[节选，仅发送正文开头，其余内容未发送]"
    if marker:
        notice += " 原表超出预算，表行未发送。"
    excerpt = text[:4000]
    if _UNAVAILABLE in text and _UNAVAILABLE not in excerpt:
        notice += " " + _UNAVAILABLE
    return f"{notice}\n{excerpt}"


def custom_pdf_source(state: LectureState) -> str:
    if not state.pdf_path:
        return "未上传课件；明确标注自拟示例，不可声称来自课件。"
    source = state.pdf_content
    if not source.strip():
        return "缺失 PDF 提取内容，不得根据摘要补写原文或原表行。示例须标注为自拟示例。"
    if len(source) <= _LIMIT and _size(source) <= _LIMIT:
        return source

    # Preserve page order in the message, but allocate space to requested
    # pages, original tables and topic matches before unrelated prose.
    warning = "仅可核对已发送片段。证据缺失时不得依摘要补写原文、补齐原表行或声称已核对全文。"
    parts = re.split(r"(?m)^\[Page (\d+)\]\n", source)
    pages = list(zip(parts[1::2], parts[2::2]))
    if not pages:
        return f"{warning} 无页码。\n{_excerpt(source, _PAGE_BUDGET)}"
    requested = set(re.findall(r"第\s*(\d+)\s*页", state.user_request))
    requested.update(re.findall(r"\bpage\s+(\d+)", state.user_request, re.I))
    topic = state.request.topic if state.request else ""

    def priority(index):
        number, body = pages[index]
        return number in requested, _TABLES in body, topic in body

    remaining = _PAGE_BUDGET
    selected = {}
    for index in sorted(range(len(pages)), key=priority, reverse=True):
        number, body = pages[index]
        label = f"[Page {number}]\n"
        chunk = label + body.removesuffix("\n")
        cost = _size(chunk)
        if cost > remaining and (cost > _PAGE_BUDGET or _TABLES in body or number in requested):
            chunk = label + _excerpt(body, remaining - 128)
            cost = _size(chunk)
        if cost <= remaining:
            selected[index] = chunk
            remaining -= cost

    missing = [number for i, (number, _) in enumerate(pages) if i not in selected]
    omitted = "、".join(missing) or "无（页内缺失见节选标记）"
    if len(omitted) > 300:
        omitted = f"除下列页外的其余 {len(missing)} 页"
    sent = "\n".join(selected[i] for i in sorted(selected))
    return f"{warning} 共 {len(pages)} 页，未发送页：{omitted}。已发送：\n{sent}"
