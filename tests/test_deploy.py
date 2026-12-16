"""Deployment hardening: rate limits, daily budget, optional auth, headers, index."""
import base64
from datetime import date

import numpy as np
import pytest
from fastapi.testclient import TestClient

from policypair.backends import OfflineBackend
from policypair.guard import DailyBudget, RateLimiter
from policypair.index import corpus_hash, load_index, save_index
from policypair.server import create_app

Q = {"question": "Who approves a Level IV automated decision system?"}


class Clock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t


def test_rate_limiter_sliding_window():
    clk = Clock()
    rl = RateLimiter(2, clock=clk)
    assert rl.allow("a")[0] and rl.allow("a")[0]
    ok, retry = rl.allow("a")
    assert not ok and 1 <= retry <= 61
    assert rl.allow("b")[0]                     # per key
    clk.t = 61
    assert rl.allow("a")[0]                     # window slid
    assert RateLimiter(0).allow("x") == (True, 0)   # 0 = unlimited


def test_daily_budget_rolls_over():
    day = {"d": date(2026, 11, 23)}
    b = DailyBudget(2, today=lambda: day["d"])
    assert b.available()
    b.spend(2)
    assert not b.available() and b.status()["used"] == 2
    day["d"] = date(2026, 11, 24)
    assert b.available() and b.status()["used"] == 0
    assert DailyBudget(0).available()            # 0 = unlimited


@pytest.fixture
def app_factory(chunks, monkeypatch):
    def make(**env):
        for k in ("PP_DEMO_USER", "PP_DEMO_PASSWORD", "PP_EXPOSE_USAGE", "PP_TRUST_PROXY"):
            monkeypatch.delenv(k, raising=False)
        for k, v in env.items():
            monkeypatch.setenv(k, v)
        return create_app
    return make


def test_rate_limit_and_budget_on_ask(chunks, app_factory):
    mk = app_factory()
    c = TestClient(mk(backend=OfflineBackend(), chunks=chunks, limiter=RateLimiter(2)))
    assert c.post("/api/ask", json=Q).status_code == 200
    assert c.post("/api/ask", json=Q).status_code == 200
    r = c.post("/api/ask", json=Q)
    assert r.status_code == 429 and "Retry-After" in r.headers

    spent = DailyBudget(1)
    spent.spend(1)
    c2 = TestClient(mk(backend=OfflineBackend(), chunks=chunks, budget=spent))
    r = c2.post("/api/ask", json=Q)
    assert r.status_code == 429 and "daily" in r.json()["detail"]


def test_budget_counts_only_billed_answers(chunks, app_factory):
    b = DailyBudget(100)
    c = TestClient(app_factory()(backend=OfflineBackend(), chunks=chunks, budget=b))
    c.post("/api/ask", json={**Q, "compare": True})
    assert b.status()["used"] == 2              # offline answers are never "cached"


def test_trust_proxy_uses_forwarded_ip(chunks, app_factory):
    c = TestClient(app_factory(PP_TRUST_PROXY="1")(backend=OfflineBackend(), chunks=chunks,
                                                   limiter=RateLimiter(1)))
    assert c.post("/api/ask", json=Q, headers={"X-Forwarded-For": "203.0.113.5"}).status_code == 200
    assert c.post("/api/ask", json=Q, headers={"X-Forwarded-For": "203.0.113.6"}).status_code == 200
    assert c.post("/api/ask", json=Q, headers={"X-Forwarded-For": "203.0.113.5"}).status_code == 429
    # A client-supplied prefix must not buy a fresh allowance: the proxy appends the real IP last.
    forged = {"X-Forwarded-For": "198.51.100.77, 203.0.113.5"}
    assert c.post("/api/ask", json=Q, headers=forged).status_code == 429


def test_rate_limiter_forgets_idle_addresses():
    clk = Clock()
    rl = RateLimiter(5, clock=clk)
    rl.max_keys = 3
    for ip in "abc":
        rl.allow(ip)
    clk.t = 120
    rl.allow("d")
    assert set(rl.hits) == {"d"}


def test_compare_needs_budget_for_both_answers(chunks, app_factory):
    b = DailyBudget(1)
    c = TestClient(app_factory()(backend=OfflineBackend(), chunks=chunks, budget=b))
    assert c.post("/api/ask", json={**Q, "compare": True}).status_code == 429
    assert b.status()["used"] == 0
    assert c.post("/api/ask", json=Q).status_code == 200


def test_basic_auth_gate_keeps_health_open(chunks, app_factory):
    c = TestClient(app_factory(PP_DEMO_USER="analyst", PP_DEMO_PASSWORD="s3cret")(
        backend=OfflineBackend(), chunks=chunks))
    assert c.get("/api/health").status_code == 200
    r = c.get("/")
    assert r.status_code == 401 and "Basic" in r.headers["WWW-Authenticate"]
    bad = base64.b64encode(b"analyst:nope").decode()
    assert c.get("/", headers={"Authorization": f"Basic {bad}"}).status_code == 401
    good = base64.b64encode(b"analyst:s3cret").decode()
    assert c.get("/", headers={"Authorization": f"Basic {good}"}).status_code == 200


def test_security_headers_and_hidden_endpoints(chunks, app_factory):
    c = TestClient(app_factory()(backend=OfflineBackend(), chunks=chunks))
    r = c.get("/")
    assert "frame-ancestors 'none'" in r.headers["Content-Security-Policy"]
    assert c.head("/").status_code == 200                  # uptime checkers use HEAD
    assert r.headers["X-Content-Type-Options"] == "nosniff"
    assert c.get("/api/health").headers["Cache-Control"] == "no-store"
    assert c.get("/api/usage").status_code == 404          # spend data hidden by default
    assert c.get("/docs").status_code == 404 and c.get("/openapi.json").status_code == 404
    c2 = TestClient(app_factory(PP_EXPOSE_USAGE="1")(backend=OfflineBackend(), chunks=chunks))
    assert "budget" in c2.get("/api/usage").json()


def test_ui_has_no_inline_script_or_style():
    """The CSP forbids inline code; keep the page compatible."""
    from policypair.server import STATIC
    html = (STATIC / "index.html").read_text()
    assert "<script>" not in html and "<style" not in html and " style=" not in html
    assert "onclick=" not in html


def test_index_roundtrip_and_mismatch(chunks, tmp_path):
    m = np.random.default_rng(0).normal(size=(len(chunks), 8)).astype(np.float32)
    p = tmp_path / "idx.npz"
    save_index(m, chunks, "embed-v4.0", path=p)
    assert np.allclose(load_index(chunks, "embed-v4.0", path=p), m)
    assert load_index(chunks, "other-model", path=p) is None
    assert load_index(chunks[:-1], "embed-v4.0", path=p) is None      # corpus changed
    assert load_index(chunks, "embed-v4.0", path=tmp_path / "missing.npz") is None
    assert corpus_hash(chunks) != corpus_hash(chunks[::-1])


def test_committed_index_matches_corpus(chunks):
    from policypair.config import settings
    m = load_index(chunks, settings().embed_model)
    assert m is not None and m.shape[0] == len(chunks), "run: python -m policypair.index"
