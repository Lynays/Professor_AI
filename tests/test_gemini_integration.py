"""Test the Gemini API from the application through CrewAI to an HTTP transport."""
import asyncio
import json
import threading
from concurrent.futures import ThreadPoolExecutor

import httpx
import pytest
from fastapi.testclient import TestClient

from backend.app import app
from backend.config import settings
from backend.core.model_manager import ModelManager
from backend.database.models import Settings, StudentProfile
from backend.runtime.agent_manager import AgentManager
from backend.runtime.agent_runtime import AgentRuntime
from backend.runtime.task_store import TaskStore
from backend.services.lecture_service import LectureService, _slots
from backend.services.profile_service import ProfileService
from backend.workflows.lecture_flow import LectureFlow
from backend.workflows.models import REVIEW_INCOMPLETE_WARNING
from test_adaptive_teaching import AdaptiveRunner, selection
from test_agent_skills import TeachingRunner
from test_phase1 import make_lecture, practice_output, system

GEMINI_HOST = "generativelanguage.googleapis.com"
GEMINI_MODEL = "gemini-test-model"
GEMINI_KEY = "synthetic-gemini-key"
ROUTER_MODEL = "google/gemini-2.5-pro"
ROUTER_KEY = "synthetic-openrouter-key"
configure_saved = ModelManager.configure_saved


@pytest.fixture
def gemini_system(system, monkeypatch):
    monkeypatch.setattr(ModelManager, "configure_saved", configure_saved)
    yield system
    ModelManager.reset()


def mock_transport(monkeypatch, handler):
    transport = httpx.MockTransport(handler)
    for client in (httpx.Client, httpx.AsyncClient):
        original = client._transport_for_url

        def for_url(self, url, original=original):
            return original(self, url) if url.host == "testserver" else transport

        monkeypatch.setattr(client, "_transport_for_url", for_url)


def completion(model, content):
    return httpx.Response(200, json={
        "id": "test-completion", "model": model, "created": 1, "object": "chat.completion",
        "choices": [{"index": 0, "finish_reason": "stop",
                     "message": {"role": "assistant", "content": content}}],
    })


def post_settings(client, provider, model, key=""):
    return client.post("/api/settings", json={"provider": provider, "model_name": model, "api_key": key})


@pytest.mark.parametrize("key", [GEMINI_KEY, ""])
def test_settings_returns_partial_deployment_config_without_model(gemini_system, monkeypatch, key):
    client, _, _ = gemini_system
    monkeypatch.setattr(settings, "MODEL_PROVIDER", "gemini")
    monkeypatch.setattr(settings, "MODEL_NAME", "")
    monkeypatch.setattr(settings, "GEMINI_API_KEY", key)
    response = client.get("/api/settings")
    assert response.json() == {"success": True, "provider": "gemini", "model_name": "",
                               "has_api_key": bool(key), "use_local_model": False}
    assert GEMINI_KEY not in response.text
    assert post_settings(client, "gemini", GEMINI_MODEL).status_code == (200 if key else 422)


def test_deployment_key_rotation_and_explicit_key_precedence(gemini_system, monkeypatch):
    client, sessions, directory = gemini_system
    rotated_key = "synthetic-gemini-rotated-key"
    explicit_key = "synthetic-gemini-user-key"
    monkeypatch.setattr(settings, "MODEL_PROVIDER", "gemini")
    monkeypatch.setattr(settings, "MODEL_NAME", GEMINI_MODEL)
    monkeypatch.setattr(settings, "GEMINI_API_KEY", GEMINI_KEY)
    monkeypatch.setattr(settings, "OPENROUTER_API_KEY", ROUTER_KEY)
    lecture_id = make_lecture(sessions, directory)
    captured_auth = []

    def respond(request):
        assert request.url.host == GEMINI_HOST
        captured_auth.append(request.headers["Authorization"])
        return completion(GEMINI_MODEL, "Final Answer: 函数的定义。")

    mock_transport(monkeypatch, respond)
    assert post_settings(client, "gemini", GEMINI_MODEL).status_code == 200
    with sessions() as db:
        assert db.query(Settings).one().api_key is None
    assert GEMINI_KEY.encode() not in (directory / "test.db").read_bytes()

    monkeypatch.setattr(settings, "GEMINI_API_KEY", rotated_key)
    with TestClient(app) as restarted:
        payload = {"lecture_id": lecture_id, "question": "函数是什么？"}
        assert restarted.post("/api/chat", json=payload).status_code == 200
        assert post_settings(restarted, "gemini", GEMINI_MODEL).status_code == 200
        with sessions() as db:
            assert db.query(Settings).one().api_key is None
        assert post_settings(restarted, "gemini", GEMINI_MODEL, explicit_key).status_code == 200
        assert post_settings(restarted, "gemini", GEMINI_MODEL).status_code == 200
        monkeypatch.setattr(settings, "GEMINI_API_KEY", "")
        assert restarted.post("/api/chat", json=payload).status_code == 200
        assert post_settings(restarted, "openrouter", ROUTER_MODEL).status_code == 422
        assert restarted.post("/api/lecture", data={"prompt": "学习函数", "provider": "openrouter",
                                                   "model": ROUTER_MODEL}).status_code == 422
    assert captured_auth == [f"Bearer {rotated_key}", f"Bearer {explicit_key}"]


def test_settings_and_lecture_credentials_are_provider_scoped(gemini_system, monkeypatch):
    client, _, _ = gemini_system
    monkeypatch.setattr(settings, "MODEL_PROVIDER", "gemini")
    monkeypatch.setattr(settings, "MODEL_NAME", GEMINI_MODEL)
    monkeypatch.setattr(settings, "OPENROUTER_API_KEY", ROUTER_KEY)
    monkeypatch.setattr(settings, "GEMINI_API_KEY", "")
    assert client.get("/api/settings").json() == {
        "success": True, "provider": "gemini", "model_name": GEMINI_MODEL,
        "has_api_key": False, "use_local_model": False,
    }
    assert post_settings(client, "gemini", GEMINI_MODEL).status_code == 422
    monkeypatch.setattr(settings, "GEMINI_API_KEY", GEMINI_KEY)
    assert post_settings(client, "gemini", GEMINI_MODEL).status_code == 200
    response = client.get("/api/settings")
    assert response.json() == {"success": True, "provider": "gemini", "model_name": GEMINI_MODEL,
                               "has_api_key": True, "use_local_model": False}
    assert GEMINI_KEY not in response.text
    assert post_settings(client, "openrouter", ROUTER_MODEL).status_code == 422
    assert client.post("/api/lecture", data={"prompt": "学习函数", "model": ROUTER_MODEL}).status_code == 422
    assert client.post("/api/settings", json={"api_key": ROUTER_KEY, "model_name": ROUTER_MODEL}).status_code == 200
    assert client.get("/api/settings").json()["provider"] == "openrouter"
    assert client.post("/api/lecture", data={"prompt": "学习函数", "model": GEMINI_MODEL,
                                             "provider": "gemini"}).status_code == 422
    assert post_settings(client, "unknown", GEMINI_MODEL, GEMINI_KEY).status_code == 422


def test_concurrent_provider_http_routes_and_keys(monkeypatch):
    ollama_model = "llama3.2"
    monkeypatch.setattr(settings, "OLLAMA_BASE_URL", "http://localhost:11434")
    expected = {
        GEMINI_MODEL: (f"https://{GEMINI_HOST}/v1beta/openai/chat/completions", GEMINI_KEY),
        ROUTER_MODEL: ("https://openrouter.ai/api/v1/chat/completions", ROUTER_KEY),
        ollama_model: ("http://localhost:11434/v1/chat/completions", "ollama"),
    }

    def respond(request):
        body = json.loads(request.content)
        address, key = expected[body["model"]]
        assert str(request.url) == address
        assert request.headers["Authorization"] == f"Bearer {key}"
        return completion(body["model"], body["model"])

    mock_transport(monkeypatch, respond)
    monkeypatch.setattr(settings, "MODEL_REQUEST_TIMEOUT_SECONDS", 75)
    barrier = threading.Barrier(3)

    def call(model, key, provider=None, local=False):
        ModelManager.configure(key, model, local, provider)
        try:
            barrier.wait(timeout=5)
            llm = ModelManager.get_llm()
            assert llm.timeout == 75
            return llm.call("测试请求")
        finally:
            ModelManager.reset()

    with ThreadPoolExecutor(max_workers=3) as pool:
        gemini = pool.submit(call, GEMINI_MODEL, GEMINI_KEY, "gemini")
        router = pool.submit(call, ROUTER_MODEL, ROUTER_KEY)
        ollama = pool.submit(call, ollama_model, "", local=True)
        assert gemini.result() == GEMINI_MODEL
        assert router.result() == ROUTER_MODEL
        assert ollama.result() == ollama_model


def test_gemini_recovery_and_all_teaching_capabilities(gemini_system, monkeypatch):
    client, sessions, _ = gemini_system
    schemas = {"TeachingRequest": "understand-request", "Dependencies": "analyze-dependencies",
               "TeachingOutline": "build-outline", "OutlineReview": "check-outline"}
    requests, question_ids = [], []

    def respond(request):
        assert str(request.url) == f"https://{GEMINI_HOST}/v1beta/openai/chat/completions"
        assert request.headers["Authorization"] == f"Bearer {GEMINI_KEY}"
        body = json.loads(request.content)
        assert body["model"] == GEMINI_MODEL
        schema = body.get("response_format", {}).get("json_schema", {}).get("name")
        requests.append(schema)
        if schema in schemas:
            result = asyncio.run(TeachingRunner().arun(schemas[schema], {}))
        elif schema == "GeneratedPractice":
            result = practice_output()
        elif schema == "Evaluation":
            result = {"questions": [{"question_id": q, "score": 90, "explanation": "正确", "improvement": ""}
                                    for q in question_ids], "explanation": "掌握良好"}
        elif schema == "LearningProfile":
            result = {"mastered": ["函数"], "weak": [], "misconceptions": [], "learning_style": "例子",
                      "preferred_examples": "函数", "difficulty": "入门", "teaching_speed": "慢"}
        else:
            assert schema is None
            result = "Final Answer: # 函数\n函数将输入映射到输出。"
        return completion(GEMINI_MODEL, result if isinstance(result, str) else json.dumps(result))

    mock_transport(monkeypatch, respond)
    monkeypatch.setattr(settings, "MODEL_PROVIDER", "gemini")
    monkeypatch.setattr(settings, "GEMINI_API_KEY", GEMINI_KEY)
    assert post_settings(client, "gemini", GEMINI_MODEL).status_code == 200
    journal = TaskStore.for_sessions(sessions)
    with monkeypatch.context() as pause:
        # Leave the admitted task queued as though the process stopped before its worker started.
        pause.setattr(LectureService, "_launch", lambda task_id, acquired=False: _slots.release())
        response = client.post("/api/lecture", data={"prompt": "学习函数", "provider": "gemini", "model": GEMINI_MODEL})
        assert response.status_code == 200
        task_id = response.json()["task_id"]
        snapshot = journal.get(task_id)["payload"]
        assert (snapshot["provider"], snapshot["model"]) == ("gemini", GEMINI_MODEL)
        assert GEMINI_KEY not in json.dumps(snapshot)
        assert GEMINI_KEY.encode() not in journal.path.read_bytes()
        assert journal.credential(task_id) == GEMINI_KEY
        assert post_settings(client, "openrouter", ROUTER_MODEL, ROUTER_KEY).status_code == 200
    monkeypatch.setattr(settings, "GEMINI_API_KEY", "synthetic-gemini-rotated-key")

    with TestClient(app) as restarted:
        stream = restarted.get(f"/api/lecture/stream/{task_id}").text
        assert '"type": "result"' in stream and GEMINI_KEY not in stream
        status = restarted.get(f"/api/lecture/tasks/{task_id}").json()
        assert status["status"] == "completed"
        lecture_id = status["lecture_id"]
        assert "函数" in restarted.get(f"/api/lecture/{lecture_id}").json()["markdown"]
        assert journal.get(task_id)["credential"] is None
        assert post_settings(restarted, "gemini", GEMINI_MODEL, GEMINI_KEY).status_code == 200
        answer = restarted.post("/api/chat", json={"lecture_id": lecture_id, "question": "什么是函数？"})
        assert answer.status_code == 200 and "函数" in answer.json()["answer"]
        practice = restarted.post("/api/practice/generate", json={"lecture_id": lecture_id}).json()
        question_ids.extend(q["id"] for q in practice["questions"])
        assert len(question_ids) == 7
        submit = restarted.post("/api/practice/submit", json={"practice_id": practice["practice_id"],
                                "answers": [{"question_id": q, "answer": "学生解答"} for q in question_ids]})
        assert submit.status_code == 200 and submit.json()["score"] == 90
        with sessions() as db:
            ProfileService.update(db, lecture_id)
            assert json.loads(db.query(StudentProfile).one().mastered) == ["函数"]
    assert requests == [*schemas, None, None, "GeneratedPractice", "Evaluation", "LearningProfile"]


@pytest.mark.parametrize(("status", "after_repair"), [(404, True), (429, False)])
def test_gemini_final_review_failure_publishes_lecture_and_warning(gemini_system, monkeypatch, status, after_repair):
    client, sessions, _ = gemini_system
    topic = "SQL 查询基础"
    requests = []

    class ReviewRunner(AdaptiveRunner):
        async def arun(self, name, inputs, context=None, schema=None):
            if name == "review-teaching-course" and (not after_repair or self.reviews):
                return await AgentRuntime().arun(name, inputs, context=context, schema=schema)
            return await super().arun(name, inputs, context, schema)

    runner = ReviewRunner(topic)
    runner.fail_reviews = int(after_repair)
    monkeypatch.setattr(AgentManager, "lecture", lambda task_callback=None: LectureFlow.build(runner=runner, task_callback=task_callback))

    def respond(request):
        assert request.url.host == GEMINI_HOST
        body = json.loads(request.content)
        requests.append(body["response_format"]["json_schema"]["name"])
        return httpx.Response(status, headers={"x-should-retry": "false"}, json={"error": {"message": GEMINI_KEY}})

    mock_transport(monkeypatch, respond)
    assert post_settings(client, "gemini", GEMINI_MODEL, GEMINI_KEY).status_code == 200
    response = client.post("/api/lecture", data={"prompt": selection(topic), "provider": "gemini", "model": GEMINI_MODEL})
    assert response.status_code == 200
    task_id = response.json()["task_id"]
    stream = client.get(f"/api/lecture/stream/{task_id}").text
    events = [json.loads(line[6:]) for line in stream.splitlines() if line.startswith("data: ")]
    assert events[-1]["type"] == "result" and not any(event["type"] == "error" for event in events)
    result = events[-1]["data"]
    assert result["review_warning"] == REVIEW_INCOMPLETE_WARNING and GEMINI_KEY not in stream
    assert requests == ["LectureReview"]
    saved = TaskStore.for_sessions(sessions).get(task_id)
    assert saved["state"]["review_incomplete"] and len(saved["state"]["lecture_parts"]) == 6
    assert result["markdown"] == "\n\n".join(saved["state"]["lecture_parts"])
    with TestClient(app) as restarted:
        task = restarted.get(f"/api/lecture/tasks/{task_id}").json()
        assert task["status"] == "completed" and task["error"] is None
        assert task["review_warning"] == REVIEW_INCOMPLETE_WARNING
        detail = restarted.get(f"/api/lecture/{result['id']}").json()
        assert detail["review_warning"] == REVIEW_INCOMPLETE_WARNING and detail["error"] is None
        assert detail["markdown"] == result["markdown"] and detail["sections"]


def test_gemini_model_not_found_during_template_planning_is_not_retried(gemini_system, monkeypatch):
    client, sessions, _ = gemini_system
    requests = []

    def respond(request):
        assert request.url.host == GEMINI_HOST
        body = json.loads(request.content)
        schema = body["response_format"]["json_schema"]["name"]
        requests.append(schema)
        if schema == "TeachingRequest":
            result = asyncio.run(TeachingRunner().arun("understand-request", {}))
            return completion(GEMINI_MODEL, json.dumps(result))
        assert schema == "CoursePlan"
        return httpx.Response(404, json={"error": {"message": "Model not found"}})

    mock_transport(monkeypatch, respond)
    assert post_settings(client, "gemini", GEMINI_MODEL, GEMINI_KEY).status_code == 200
    response = client.post("/api/lecture", data={"prompt": selection("函数入门"), "provider": "gemini", "model": GEMINI_MODEL})
    task_id = response.json()["task_id"]
    events = client.get(f"/api/lecture/stream/{task_id}").text
    terminal = client.get(f"/api/lecture/tasks/{task_id}").json()
    assert terminal["status"] == "failed"
    assert "Gemini 模型不可用" in terminal["error"] and "Gemini 模型不可用" in events
    assert requests == ["TeachingRequest", "CoursePlan"]
    assert TaskStore.for_sessions(sessions).get(task_id)["state"]["planning_attempts"] == 1


@pytest.mark.parametrize(("status", "reason", "detail", "http_status"), [
    (400, "API_KEY_INVALID", "Gemini API Key 无效", 502),
    (404, "NOT_FOUND", "Gemini 模型不可用", 502),
    (429, "RESOURCE_EXHAUSTED", "Gemini 请求达到速率或配额限制", 429),
])
def test_gemini_errors_reach_api_and_terminal_events(gemini_system, monkeypatch, status, reason, detail, http_status):
    client, sessions, directory = gemini_system
    lecture_id = make_lecture(sessions, directory)

    def respond(request):
        assert request.url.host == GEMINI_HOST
        return httpx.Response(status, headers={"x-should-retry": "false"}, json=[{
            "error": {"code": status, "message": GEMINI_KEY, "details": [{"reason": reason}]},
        }])

    mock_transport(monkeypatch, respond)
    assert post_settings(client, "gemini", GEMINI_MODEL, GEMINI_KEY).status_code == 200
    answer = client.post("/api/chat", json={"lecture_id": lecture_id, "question": "问题"})
    assert answer.status_code == http_status and detail in answer.json()["detail"]
    assert GEMINI_KEY not in answer.text
    response = client.post("/api/lecture", data={"prompt": "学习函数", "model": GEMINI_MODEL, "provider": "gemini"})
    task_id = response.json()["task_id"]
    events = client.get(f"/api/lecture/stream/{task_id}").text
    assert '"type": "error"' in events and detail in events and GEMINI_KEY not in events
    terminal = client.get(f"/api/lecture/tasks/{task_id}").json()
    assert terminal["status"] == "failed" and detail in terminal["error"]
