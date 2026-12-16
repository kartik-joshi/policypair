# PolicyPair: bilingual GC policy assistant (FastAPI + static UI).
# The Cohere key is supplied at runtime (COHERE_API_KEY); nothing secret is in the image.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    HOST=0.0.0.0 \
    PORT=8080 \
    PP_CACHE_DIR=/tmp/policypair-cache \
    PP_TRUST_PROXY=1

WORKDIR /app

# Dependencies first (layer cache), pinned to the versions the test suite ran against.
COPY pyproject.toml constraints.txt ./
# (no RUN heredoc: it is unsupported by Docker's legacy builder)
RUN python -c "import tomllib; p = tomllib.load(open('pyproject.toml', 'rb'))['project']; print(chr(10).join(p['dependencies'] + p['optional-dependencies']['ui']))" > /tmp/req.txt \
 && cat /tmp/req.txt \
 && pip install -r /tmp/req.txt -c constraints.txt \
 && python -c "import fastapi, uvicorn, cohere, numpy, bs4, lxml, dotenv"

# App code and the data it serves: processed chunks, sources/licence, glossary
# alignment, the prebuilt embedding index and the example questions.
COPY policypair ./policypair
COPY data/sources.json ./data/sources.json
COPY data/processed ./data/processed
COPY data/index ./data/index
COPY data/demo ./data/demo
COPY eval/questions.jsonl eval/hard_questions.jsonl ./eval/

RUN useradd --create-home --uid 10001 app && chown -R app /app
USER app

EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
  CMD python -c "import os,urllib.request; urllib.request.urlopen(f'http://127.0.0.1:{os.environ.get(\"PORT\",\"8080\")}/api/health', timeout=4)"

CMD ["python", "-m", "policypair.server"]
