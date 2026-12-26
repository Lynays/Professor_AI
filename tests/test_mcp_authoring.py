"""Part 10. Real FastMCP tools, stored drafts, PDF extraction and an offline prompt replay."""
import asyncio
import hashlib
import json

from fastapi.testclient import TestClient
import pymupdf
import pytest

from backend.config import settings
from backend.core.model_manager import ModelManager
from backend.mcp.server import create_mcp_server
from backend.teaching_templates.models import CoursePlan
from backend.teaching_templates.planner import fill_style
from backend.teaching_templates.registry import universal_spec
from test_course_publish import _sample_course_plan
from test_mcp_server import _parse_tool_result, mcp_env
from test_teaching_templates import sample_unit


UNREVIEWED = {"goals": "not_reviewed", "facts": "not_reviewed", "sources": "not_reviewed"}
BAD = '# 数据\n\n~~~interactive-block\n{"type":"quiz","options":["a","b"],"question":"?","answer":9}\n~~~'


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("MCP authoring must not construct a model")
    monkeypatch.setattr(ModelManager, "get_llm", forbidden)
    monkeypatch.setattr(settings, "MCP_ALLOWED_IMPORT_DIRS", "")


async def call(server, name, **args):
    return _parse_tool_result(await server.call_tool(name, args))


def test_schema_round_trip_and_cross_unit_constraints(mcp_env):
    server, hub, _, _ = mcp_env

    async def run():
        tab = await hub.register_client("plan", visible=True)
        default = await call(server, "get_teaching_specs")
        assert not any(k.startswith("course_plan") for k in default)
        specs = await call(server, "get_teaching_specs", include_course_plan=True, include_templates=True)
        schema = CoursePlan.model_json_schema()
        assert specs["course_plan_schema"] == schema and specs["templates"]
        digest = hashlib.sha256(json.dumps(schema, sort_keys=True, separators=(",", ":")).encode())
        assert specs["course_plan_schema_version"] == "sha256:" + digest.hexdigest()
        example = specs["course_plan_example"]
        for invalid in ({"units": []}, {**example, "course_order": ["缺失"]}):
            error = await call(server, "create_lecture_draft", title="课", topic_request="统计", course_plan=invalid)
            assert not error["ok"] and error["error_code"] == "INVALID_COURSE_PLAN"
            assert tab.queue.empty()
        draft = await call(server, "create_lecture_draft", title="课", topic_request="统计", course_plan=example)
        assert draft["ok"] and draft["expected_h1"] == "# " + example["title"]
        assert len(draft["unit_budgets"]) == draft["total_units"] == 6
        assert draft["terms"] == example["terms"]

    asyncio.run(run())


@pytest.mark.parametrize("case", ["normal", "split", "last", "none"])
def test_prompt_page_coverage(mcp_env, case):
    server, _, _, root = mcp_env
    source = root / "input.pdf"
    if case != "none":
        with pymupdf.open() as doc:
            for n in range(1, 22):
                page = doc.new_page()
                text = f"P{n:02}"
                if case == "split" and n <= 20:
                    text += " abcdefghijklmnop"
                if case == "last" and n == 21:
                    text += ("\n" + "a" * 40) * 16
                page.insert_text((40, 40), text)
            doc.save(source)

    async def run():
        args = {"topic": "数据", "pdf_path": str(source) if case != "none" else ""}
        prompt = (await server.get_prompt("author_professor_course", args)).messages[0].content.text
        if case == "none":
            assert "import_and_read_pdf" not in prompt and "自拟示例" in prompt and "不适用" in prompt
            return
        assert prompt.index("truncated") < prompt.index("has_more_pages")
        assert all(key in prompt for key in ("retry_ranges", "单页", "停止重试", "不得引用", "禁止绕过"))
        calls, verified, unknown = [], [], []
        path = str(source)

        async def read(lo, hi):
            nonlocal path
            assert (lo, hi) not in calls
            calls.append((lo, hi))
            page = await call(server, "import_and_read_pdf", file_path=path,
                              page_start=lo, page_end=hi, max_chars=500)
            assert page["ok"] and page["total_pages"] == 21
            path = page["pdf_storage_path"]
            if page["truncated"] and lo < page["page_end"]:
                assert page["next_page_start"] is None
                for a, b in page["retry_ranges"]:
                    assert lo <= a <= b <= page["page_end"] and b - a < hi - lo
                    await read(a, b)
            else:
                assert not page["retry_ranges"]
                unknown.extend(page["unverified_pages"])
                for i in range(lo, page["page_end"] + 1):
                    if i not in page["unverified_pages"]:
                        assert not page["truncated"] and f"P{i:02}" in page["content"]
                        verified.append(i)
            return page

        batch = await read(1, 20)
        while batch["has_more_pages"]:
            batch = await read(batch["page_end"] + 1, batch["total_pages"])
        assert calls == [(1, 20)] + ([(1, 10), (11, 20)] if case == "split" else []) + [(21, 21)]
        assert unknown == ([21] if case == "last" else [])
        assert verified == list(range(1, 21 if case == "last" else 22))
        assert len(list((root / "uploads").glob("*.pdf"))) == 1

    asyncio.run(run())


def test_direct_tools_reject_missing_index_and_allow_explicit_force(mcp_env):
    server, hub, _, _ = mcp_env

    async def run():
        tab = await hub.register_client("direct", visible=True)
        plan = _sample_course_plan()
        spec = fill_style(universal_spec("缓存"), CoursePlan.model_validate(plan))
        draft = await call(server, "create_lecture_draft", title="课", topic_request="缓存", course_plan=plan)
        lid = draft["lecture_id"]
        assert tab.queue.get_nowait()["type"] == "open_lecture"
        for i in (1, 2, 3, 3, 5, 6, 7):
            text = sample_unit(spec, i - 1) if i <= 6 else "## 额外单元"
            unit = await call(server, "upsert_lecture_unit", lecture_id=lid, unit_index=i, markdown=text)
            assert tab.queue.get_nowait()["type"] == "lecture_updated"
            if i == 1:
                assert tab.queue.get_nowait()["type"] == "library_updated"
        assert unit["completed_units"] == 6 and unit["unit_indexes"] == [1, 2, 3, 5, 6, 7]
        check = await call(server, "validate_lecture_markdown", lecture_id=lid)
        assert check["ok"] and not check["ready_to_finalize"] and check["readiness_scope"] == "course"
        assert check["missing_units"] == [4] and check["unexpected_units"] == [7]
        assert any("第 4 单元" in issue for issue in check["spec_issues"])
        assert not any("第 5 单元" in issue for issue in check["spec_issues"])
        refused = await call(server, "finalize_lecture", lecture_id=lid)
        assert refused["ok"] and refused["static_ok"] and not refused["finalized"]
        assert refused["missing_units"] == [4] and refused["would_block_without_force"]
        assert refused["semantic_review"] == UNREVIEWED and refused["status"] == "draft"
        assert "未定稿" in refused["message"] and not {"summary", "url", "success"} & refused.keys()
        assert tab.queue.empty() and tab.busy and tab.attached_lecture_id == lid
        saved = await call(server, "get_lecture", lecture_id=lid)
        assert saved["status"] == "draft" and saved["draft"]["completed_units"] == unit["unit_indexes"]
        forced = await call(server, "finalize_lecture", lecture_id=lid, force=True)
        assert forced["forced"] and forced["finalized"] and not forced["ready_to_finalize"]
        assert forced["missing_units"] == [4] and forced["semantic_review"] == UNREVIEWED
        assert tab.queue.get_nowait()["type"] == "lecture_completed" and not tab.busy

    asyncio.run(run())


def test_prompt_replay_repairs_once_then_preflights(mcp_env):
    server, _, _, _ = mcp_env

    async def run():
        prompt = (await server.get_prompt("author_professor_course", {"topic": "缓存"})).messages[0].content.text
        assert prompt.index("upsert_lecture_unit") < prompt.rindex("validate_lecture_markdown") < prompt.index("finalize_lecture(")
        assert all(key in prompt for key in (
            "include_course_plan=true", "expected_h1", "unit_budgets", "introduce_terms", "terms",
            "interactive_validation", "unit_evaluation", "score", "ratio", "passed", "每单元最多修复一次",
            "unit_indexes", "missing_units", "unexpected_units", "目标覆盖", "事实正确性", "来源页码",
            "semantic_review", "不自动启用付费审核或 force", "finalized=false", "仅 finalized=true",
        ))
        plan = _sample_course_plan()
        draft = await call(server, "create_lecture_draft", title="课", topic_request="缓存", course_plan=plan)
        lid = draft["lecture_id"]
        assert draft["terms"] == plan["terms"]
        for budget in draft["unit_budgets"]:
            i = budget["unit_index"]
            title = draft["expected_h1"] if i == 1 else "## " + budget["title"]
            text = title + "\n\n"
            for term in draft["terms"]:
                if term["english"] in budget["introduce_terms"]:
                    text += "{english}（{chinese}，{japanese}）：{explanation}\n\n".format(**term)
            for attempt in range(2):
                body = text if i == 1 and not attempt else text + "测试" * (budget["min_chars"] // 2)
                result = await call(server, "upsert_lecture_unit", lecture_id=lid, unit_index=i, markdown=body)
                assert result["interactive_validation"]["ok"] and result["ready_to_finalize"]
                assert result["readiness_scope"] == "unit_static"
                ev = result["unit_evaluation"]
                assert ev["score"] == round(ev["ratio"] * 100, 1)
                if ev["passed"]:
                    break
                assert i == 1 and attempt == 0 and ev["score"] < 88 and ev["issues"]
            assert ev["passed"] and attempt == int(i == 1)
        check = await call(server, "validate_lecture_markdown", lecture_id=lid)
        assert check["ready_to_finalize"] and check["unit_indexes"] == list(range(1, 7))
        assert check["semantic_review"] == UNREVIEWED
        result = await call(server, "finalize_lecture", lecture_id=lid)
        assert result["finalized"] and not result["forced"] and result["semantic_review"] == UNREVIEWED

    asyncio.run(run())


def test_custom_count_advisory_warning_and_short_publish(mcp_env):
    server, _, _, _ = mcp_env

    async def run():
        draft = await call(server, "create_lecture_draft", mode="custom", total_units=2, title="课", topic_request="短课")
        lid = draft["lecture_id"]
        unit = await call(server, "upsert_lecture_unit", lecture_id=lid, unit_index=2, markdown="自拟例子")
        assert unit["unit_evaluation"] is None and unit["interactive_validation"]["warnings"]
        check = await call(server, "validate_lecture_markdown", lecture_id=lid)
        assert check["missing_units"] == [1] and not check["ready_to_finalize"]
        assert not check["would_block_without_force"]
        done = await call(server, "finalize_lecture", lecture_id=lid)
        assert done["finalized"] and done["warnings"] and not done["forced"]
        short = await call(server, "publish_lecture", title="短课", markdown="# 短课\n\n自拟例子。")
        assert short["published"] and short["status"] == "completed"

    asyncio.run(run())


def test_streamable_http_rejection_without_prompt(mcp_env):
    """Replay JSON-RPC over HTTP/SSE without ever requesting prompts/get."""
    _, hub, _, root = mcp_env
    tab = asyncio.run(hub.register_client("http", visible=True))
    server = create_mcp_server(in_process_hub=hub, allow_local_file_paths=False)
    outside = root / "outside.pdf"
    outside.write_bytes(b"%PDF-")
    with TestClient(server.streamable_http_app(), base_url="http://127.0.0.1:48173") as client:
        client.headers.update({"accept": "application/json, text/event-stream"})
        seq = 0

        def rpc(method, **params):
            nonlocal seq
            seq += 1
            response = client.post("/mcp", json=dict(jsonrpc="2.0", id=seq, method=method, params=params))
            assert response.status_code == 200 and "text/event-stream" in response.headers["content-type"]
            if method == "initialize":
                client.headers["mcp-session-id"] = response.headers["mcp-session-id"]
            data = next(line[6:] for line in response.text.splitlines() if line.startswith("data: {"))
            return json.loads(data)["result"]

        def tool(name, **arguments):
            reply = rpc("tools/call", name=name, arguments=arguments)
            assert not reply["isError"]
            return reply["structuredContent"]

        rpc("initialize", protocolVersion="2025-03-26", capabilities={}, clientInfo=dict(name="test", version="1"))
        client.post("/mcp", json=dict(jsonrpc="2.0", method="notifications/initialized"))
        denied = tool("import_and_read_pdf", file_path=str(outside))
        assert denied["error_code"] == "FILE_ACCESS_DENIED"
        draft = tool("create_lecture_draft", title="课", topic_request="短课", mode="custom", total_units=1)
        lid = draft["lecture_id"]
        assert tab.queue.get_nowait()["type"] == "open_lecture"
        unit = tool("upsert_lecture_unit", lecture_id=lid, unit_index=1, markdown=BAD)
        assert unit["ok"] and not unit["ready_to_finalize"]
        assert tab.queue.get_nowait()["type"] == "lecture_updated"
        assert tab.queue.get_nowait()["type"] == "library_updated"
        result = tool("finalize_lecture", lecture_id=lid)
        assert result["ok"] and not result["finalized"] and not result["static_ok"]
        assert "QUIZ_INVALID_ANSWER" in {e["code"] for e in result["errors"]}
        assert result["status"] == "draft" and "成功" not in result["message"]
        assert not {"url", "summary", "success"} & result.keys() and tab.queue.empty() and tab.busy
        assert tool("get_lecture", lecture_id=lid)["markdown"] == BAD
        forced = tool("finalize_lecture", lecture_id=lid, force=True)
        assert forced["forced"] and forced["finalized"] and forced["errors"] == result["errors"]
        assert tab.queue.get_nowait()["type"] == "lecture_completed"
