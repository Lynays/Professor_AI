"""Use actual MCP feedback as the input to a section revision."""
import asyncio

from backend.database.models import ChatHistory
from backend.mcp.server import create_mcp_server
from test_gemini_integration import GEMINI_HOST, GEMINI_MODEL, gemini_system
from test_part11_after_class import BUBBLE, INTRO, MERGE, generated_course, providers, rollback_example
from test_phase1 import make_lecture, system
from test_phase2_mcp import _parse_tool_result
from test_visual_context import SORT


def tools_for(course):
    server = create_mcp_server()

    def call(name, **args):
        result = _parse_tool_result(asyncio.run(server.call_tool(name, dict(lecture_id=course, **args))))
        assert result["ok"], result
        return result

    return call


def check_target(call, expected):
    feedback, = call("get_lecture_learning_feedback")["chats"]
    detail, = call("get_lecture", include_markdown=False)["chats"]
    for item in (feedback, detail):
        assert item["section_id"] == expected
        assert item["can_revise_section"] is (expected is not None)
    if expected is None:
        assert not detail["visual_blocks"] and "不可" in feedback["revision_note"]
    else:
        assert [block["section_id"] for block in detail["visual_blocks"]] == [expected]
    return feedback


@providers
def test_use_feedback_to_revise_only_the_moved_chapter(gemini_system, monkeypatch, provider, model, host):
    client, sessions, _ = gemini_system
    sort = "## 冒泡排序\n\n比较相邻两个数并交换。"
    merge = "## 归并排序\n\n归并两个有序数组。"
    cost = "## 复杂度\n\n分析数量级。"
    original = "# 算法\n\n" + sort + "\n\n" + merge
    course, prompts = generated_course(client, monkeypatch, provider, model, host, original)
    call = tools_for(course)
    body = dict(lecture_id=course, section_id=2, question="演示冒泡", request_id="original")
    answer = client.post("/api/chat", json=body).json()
    inserted = original.replace(sort, cost + "\n\n" + sort)
    call("revise_lecture", markdown=inserted)
    feedback, = call("get_lecture_learning_feedback")["chats"]
    replacement = "## 冒泡排序\n\n冒泡排序替换文本。"
    call("revise_lecture", section_id=feedback["section_id"], markdown=replacement)
    assert call("get_lecture")["markdown"] == inserted.replace(sort, replacement)
    assert feedback["section_id"] == 3 and feedback["section"] == "冒泡排序"
    check_target(call, 3)
    call("rollback_lecture_revision")
    assert call("get_lecture")["markdown"] == inserted
    check_target(call, 3)
    call("revise_lecture", markdown="# 算法\n\n" + merge + "\n\n" + cost + "\n\n" + sort)
    check_target(call, 4)
    assert client.post("/api/chat", json=body).json() == answer and len(prompts) == 1
    with sessions() as db:
        row, = db.query(ChatHistory).filter_by(lecture_id=course).all()
        assert (row.section_id, row.section) == (2, "冒泡排序")


def test_feedback_uses_parent_path_after_rollback(gemini_system, monkeypatch):
    client, _, _ = gemini_system
    course, _ = generated_course(client, monkeypatch, "gemini", GEMINI_MODEL, GEMINI_HOST,
                                 INTRO + BUBBLE + MERGE.rstrip())
    rollback_example(client, course)
    call = tools_for(course)
    feedback = check_target(call, 7)
    call("revise_lecture", section_id=feedback["section_id"], markdown="### 例题\n冒泡新步骤。")
    updated = call("get_lecture")["markdown"]
    assert "冒泡新步骤。" in updated and MERGE.rstrip() in updated and "相邻比较并交换" not in updated


def test_old_feedback_requires_unique_current_evidence(system):
    _, sessions, root = system
    original = "# 算法\n## 排序\n交换。"
    course = make_lecture(sessions, root, original)
    call = tools_for(course)
    with sessions.begin() as db:
        db.add(ChatHistory(lecture_id=course, section_id=2, section="排序", question="旧课追问", answer=SORT))
    check_target(call, 2)
    call("revise_lecture", markdown=original + "\n## 排序\n另一个例子。")
    check_target(call, None)
    call("revise_lecture", markdown="# 算法\n## 复杂度\n增长率。")
    check_target(call, None)
    call("revise_lecture", markdown=original)
    check_target(call, None)
    with sessions.begin() as db:
        for title in ("排序", "全课问答"):
            db.add(ChatHistory(lecture_id=course, section=title, question="没有章节编号", answer="历史答复"))
    chats = call("get_lecture_learning_feedback")["chats"]
    assert len(chats) == 3 and all(c["section_id"] is None and not c["can_revise_section"] for c in chats)
    assert chats[0]["answer"] == SORT and chats[0]["question"] == "旧课追问"


def test_feedback_needs_a_current_markdown_target(system):
    _, sessions, root = system
    course = make_lecture(sessions, root, "# 算法\n## 排序\n交换。")
    with sessions.begin() as db:
        db.add(ChatHistory(lecture_id=course, section_id=2, section="排序", question="为什么？",
                           answer=SORT, visual_context='{"summary": "历史读数"}'))
    # Legacy outline still contains the saved ID, but no matching Markdown heading.
    (root / "lesson.md").write_text("# 算法\n## 复杂度\n增长率。", encoding="utf-8")
    feedback = check_target(tools_for(course), None)
    assert feedback["visual_context"] == {"summary": "历史读数"}
