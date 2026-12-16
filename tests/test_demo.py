"""Keyless demo mode: recorded Cohere answers, no network, nothing faked."""
import pytest
from fastapi.testclient import TestClient

from policypair.backends import CohereBackend, get_backend
from policypair.cache import KVCache
from policypair.config import Settings
from policypair.demo import EXAMPLES, example_questions
from policypair.guard import RateLimiter
from policypair.server import create_app


@pytest.fixture(scope="module")
def client(chunks):
    return TestClient(create_app(backend=get_backend("demo", Settings()), chunks=chunks,
                                 limiter=RateLimiter(0)))


def test_every_example_has_a_recorded_answer(client):
    assert client.get("/api/health").json()["backend"] == "demo"
    ex = client.get("/api/examples").json()
    assert ex == example_questions() and len(ex["en"]) == len(ex["fr"]) == len(EXAMPLES)
    for lang, qs in ex.items():
        for q in qs:
            r = client.post("/api/ask", json={"question": q["question"], "lang": lang})
            assert r.status_code == 200, (q["pair"], lang, "re-record: python -m policypair.demo")
            a = r.json()["answers"][lang]
            assert a["cached"] and bool(a["sources"]) == (q["pair"] != "h16")


def test_recorded_answers_state_the_key_facts(client):
    for lang, pair, want in [("en", "p09", "Treasury Board"), ("fr", "p09", "Conseil du Trésor"),
                             ("en", "h21", "Treasury Board"), ("fr", "h21", "Conseil du Trésor")]:
        q = next(x["question"] for x in example_questions()[lang] if x["pair"] == pair)
        assert want in client.post("/api/ask", json={"question": q, "lang": lang}).json()["answers"][lang]["text"]


def test_unrecorded_question_is_refused_not_faked(client):
    r = client.post("/api/ask", json={"question": "Something nobody recorded an answer for?"})
    assert r.status_code == 503 and r.json()["code"] == "demo_only"


def test_monthly_quota_fails_fast(chunks, tmp_path):
    class Quota(Exception):
        status_code = 429
        body = {"message": "You are using a Trial key, which is limited to 1000 API calls / month."}

    class Client:
        def embed(self, **_):
            raise Quota()

    be = CohereBackend(Settings(), cache=KVCache(tmp_path / "c.sqlite"), client=Client())
    slept = []
    be.sleep = slept.append
    r = TestClient(create_app(backend=be, chunks=chunks)).post(
        "/api/ask", json={"question": "Who approves a Level IV system?"})
    assert r.status_code == 503 and r.json()["code"] == "quota" and slept == []
