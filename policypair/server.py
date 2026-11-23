"""HTTP API + single-page UI.

    .venv/bin/python -m policypair.server            # http://127.0.0.1:8000
    PP_BACKEND=offline .venv/bin/python -m policypair.server

Endpoints
  GET  /api/health     backend, models, corpus size
  GET  /api/examples   sample questions from the eval set (EN + FR)
  POST /api/ask        {question, lang: "auto"|"en"|"fr", compare: bool}
                       compare=true answers in BOTH official languages from the
                       same question and reports which provisions both cite.
"""
from __future__ import annotations

import logging
import os
import threading
import time
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import __version__, usage
from .backends import get_backend
from .config import EVAL_DIR, settings as load_settings
from .evaluate import load_questions
from .guard import BasicAuth, DailyBudget, RateLimiter, SecurityHeaders, client_ip, too_many
from .ingest import Chunk, load_chunks, load_sources
from .pipeline import Answer, PolicyPair, detect_lang

STATIC = Path(__file__).parent / "static"
MAX_QUESTION = 500
log = logging.getLogger("policypair")


def _env_int(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, default))
    except ValueError:
        return default


class AskRequest(BaseModel):
    question: str = Field(min_length=3, max_length=MAX_QUESTION)
    lang: str = Field(default="auto", pattern="^(auto|en|fr)$")
    compare: bool = False


def _chunk_view(c: Chunk | None) -> dict | None:
    if c is None:
        return None
    return {"chunk_id": c.chunk_id, "lang": c.lang, "label": c.label, "title": c.title,
            "heading_path": c.heading_path, "url": c.url, "text": c.text}


def answer_view(a: Answer, pp: PolicyPair) -> dict:
    """Serialisable answer: text + citation spans numbered in citation order."""
    n = {c.chunk_id: i + 1 for i, c in enumerate(a.cited)}
    other_lang = "fr" if a.lang == "en" else "en"
    sources = []
    for c in a.cited:
        hit = next((h for h in a.hits if h.chunk.chunk_id == c.chunk_id), None)
        other = pp.pairs.get(c.pair_id, {}).get(other_lang)
        sources.append({"n": n[c.chunk_id], "pair_id": c.pair_id, **_chunk_view(c),
                        "rerank_score": round(hit.rerank_score, 4) if hit else None,
                        "other": _chunk_view(other)})
    spans = [{"start": s, "end": e, "refs": sorted({n[i] for i in ids if i in n})}
             for s, e, ids in a.spans]
    return {
        "lang": a.lang, "text": a.text, "spans": [s for s in spans if s["refs"]],
        "sources": sources, "cached": a.cached, "rewrite": a.rewrite,
        "evidence": [{"label": h.chunk.label, "pair_id": h.pair_id,
                      "rerank_score": round(h.rerank_score, 4), "matched_lang": h.matched_lang}
                     for h in a.hits],
    }


def create_app(backend=None, chunks: list[Chunk] | None = None, *, limiter: RateLimiter | None = None,
               budget: DailyBudget | None = None) -> FastAPI:
    s = load_settings()
    be = backend or get_backend(os.getenv("PP_BACKEND", "auto"), s)
    chunks = chunks or load_chunks()
    pp = PolicyPair(chunks, be, s)
    lock = threading.Lock()          # one generation at a time keeps us under rate limits
    sources = load_sources()
    limiter = limiter or RateLimiter(_env_int("PP_RATE_PER_MIN", 8))
    budget = budget or DailyBudget(_env_int("PP_DAILY_BUDGET", 200))
    trust_proxy = os.getenv("PP_TRUST_PROXY", "0") == "1"
    expose_usage = os.getenv("PP_EXPOSE_USAGE", "0") == "1"

    app = FastAPI(title="PolicyPair", version=__version__, docs_url=None, redoc_url=None,
                  openapi_url=None)
    app.add_middleware(SecurityHeaders)
    user, pw = os.getenv("PP_DEMO_USER"), os.getenv("PP_DEMO_PASSWORD")
    if user and pw:
        app.add_middleware(BasicAuth, user=user, password=pw)

    @app.get("/api/health")
    def health():
        models = ({"embed": s.embed_model, "rerank": s.rerank_model, "chat": s.chat_model}
                  if be.name == "cohere" else {"embed": "offline", "rerank": "offline",
                                               "chat": "extractive"})
        return {"ok": True, "backend": be.name, "models": models,
                "chunks": len(chunks), "pairs": len(pp.pairs), "index": pp.index_source,
                "documents": [{"doc_id": d["doc_id"], "title": d["title"], "url": d["url"]}
                              for d in sources["documents"]],
                "licence": sources["licence"], "version": __version__}

    @app.get("/api/examples")
    def examples():
        path = EVAL_DIR / "questions.jsonl"
        qs = load_questions(path) if path.exists() else []
        pick = ["p09", "p08", "p22", "p19", "p27", "p21"]
        out = {"en": [], "fr": []}
        for q in qs:
            if q["pair"] in pick:
                out[q["lang"]].append({"pair": q["pair"], "question": q["question"]})
        return out

    @app.post("/api/ask")
    def ask(req: AskRequest, request: Request):
        q = req.question.strip()
        if len(q) < 3:
            raise HTTPException(422, "question too short")
        ok, retry = limiter.allow(client_ip(request, trust_proxy))
        if not ok:
            return too_many(retry, "Too many questions from this address; please wait a minute.")
        if not budget.available():
            return too_many(3600, "This demo has reached its daily question budget; "
                                  "please try again tomorrow.")
        t0 = time.monotonic()
        lang = detect_lang(q) if req.lang == "auto" else req.lang
        langs = [lang, "fr" if lang == "en" else "en"] if req.compare else [lang]
        try:
            with lock:
                answers = {L: pp.answer(q, L) for L in langs}
        except Exception as e:      # surface API errors (rate limit, auth) without stack traces
            status = getattr(e, "status_code", None)
            if status == 429:
                raise HTTPException(429, "Rate limit reached on the model API; try again in a minute.")
            raise HTTPException(502, f"Model backend error: {type(e).__name__}")
        billed = sum(1 for a in answers.values() if not a.cached)
        if billed:
            budget.spend(billed)
        # Log metadata only, never the question text (it may contain personal information).
        log.info("ask lang=%s compare=%s billed=%d sources=%s ms=%d", lang, req.compare, billed,
                 [len(a.cited) for a in answers.values()], (time.monotonic() - t0) * 1000)
        views = {L: answer_view(a, pp) for L, a in answers.items()}
        out = {"question": q, "detected_lang": lang, "answers": views}
        if req.compare:
            a, b = (set(src["pair_id"] for src in views[L]["sources"]) for L in langs)
            out["agreement"] = {"shared": sorted(a & b), "only_" + langs[0]: sorted(a - b),
                                "only_" + langs[1]: sorted(b - a),
                                "jaccard": round(len(a & b) / len(a | b), 3) if a | b else 1.0}
        return out

    @app.get("/api/usage")
    def usage_summary():
        if not expose_usage:
            raise HTTPException(404, "Not Found")
        return {**usage.summarize(s), "budget": budget.status()}

    @app.api_route("/", methods=["GET", "HEAD"])
    def index():
        return FileResponse(STATIC / "index.html")

    app.mount("/static", StaticFiles(directory=STATIC), name="static")
    return app


def main() -> None:
    import uvicorn
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    port = int(os.getenv("PORT", "8000"))
    uvicorn.run(create_app(), host=os.getenv("HOST", "127.0.0.1"), port=port,
                proxy_headers=os.getenv("PP_TRUST_PROXY", "0") == "1", forwarded_allow_ips="*")


if __name__ == "__main__":
    main()
