import pytest
from fastapi.testclient import TestClient

from policypair.backends import OfflineBackend
from policypair.server import create_app


@pytest.fixture(scope="module")
def client(chunks):
    from policypair.guard import RateLimiter
    return TestClient(create_app(backend=OfflineBackend(), chunks=chunks, limiter=RateLimiter(0)))


def test_health_and_examples(client):
    h = client.get("/api/health").json()
    assert h["ok"] and h["backend"] == "offline" and h["pairs"] > 300
    assert "Open Government Licence" in h["licence"]["name"]
    ex = client.get("/api/examples").json()
    assert len(ex["en"]) == len(ex["fr"]) > 0
    assert {e["pair"] for e in ex["en"]} == {e["pair"] for e in ex["fr"]}


def test_index_and_static_served(client):
    r = client.get("/")
    assert r.status_code == 200 and "PolicyPair" in r.text and "Unofficial prototype" in r.text
    assert client.get("/static/app.js").status_code == 200


def test_ask_detects_language_and_returns_numbered_sources(client):
    r = client.post("/api/ask", json={"question": "Les fonctionnaires peuvent-ils saisir des renseignements personnels dans des outils d’IA générative publics?"})
    assert r.status_code == 200
    d = r.json()
    assert d["detected_lang"] == "fr" and list(d["answers"]) == ["fr"]
    a = d["answers"]["fr"]
    assert a["sources"] and [s["n"] for s in a["sources"]] == list(range(1, len(a["sources"]) + 1))
    for s in a["sources"]:
        assert s["lang"] == "fr" and s["other"]["lang"] == "en"
        assert s["other"]["chunk_id"].replace(":en:", ":fr:") == s["chunk_id"]
    ns = {s["n"] for s in a["sources"]}
    for sp in a["spans"]:
        assert set(sp["refs"]) <= ns and 0 <= sp["start"] < sp["end"] <= len(a["text"])


def test_compare_returns_both_languages_and_agreement(client):
    d = client.post("/api/ask", json={"question": "When should legal services be consulted on an automation project?",
                                      "lang": "en", "compare": True}).json()
    assert list(d["answers"]) == ["en", "fr"]
    g = d["agreement"]
    assert set(g) == {"shared", "only_en", "only_fr", "jaccard"} and 0 <= g["jaccard"] <= 1


@pytest.mark.parametrize("body", [{"question": "hi"}, {"question": "x" * 501},
                                  {"question": "valid question", "lang": "de"}])
def test_bad_requests_rejected(client, body):
    assert client.post("/api/ask", json=body).status_code == 422


def test_backend_errors_are_mapped_not_leaked(chunks):
    class Boom(OfflineBackend):
        def generate(self, *a, **k):
            e = RuntimeError("secret internals")
            e.status_code = 429
            raise e
    c = TestClient(create_app(backend=Boom(), chunks=chunks))
    r = c.post("/api/ask", json={"question": "Who approves a Level IV system?"})
    assert r.status_code == 429 and "secret" not in r.text
