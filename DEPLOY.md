# Deploying PolicyPair

One container (`Dockerfile`): FastAPI plus the static UI, the processed corpus and a
**prebuilt embedding index**. A cold start makes no embedding calls, and only questions
cost money. The Cohere key is injected at runtime from a secret store. It is never in the
image, in the repo or in the logs.

## Build and run locally

```bash
python -m policypair.index            # refresh data/index/embeddings.npz after re-ingesting
docker build -t policypair:local .
docker run --rm -p 8080:8080 -e PP_TRUST_PROXY=0 policypair:local                   # keyless demo
docker run --rm -p 8080:8080 --env-file .env -e PP_TRUST_PROXY=0 policypair:local   # live
```

Smoke test (verified 2026-11-23): `/api/health` reports `"index": "prebuilt"`. A French
Level IV question returns "Le Conseil du Trésor…" cited to DADM Appendix C (6.3.14).
Repeats are served from cache in under 15 ms, and the 4th request in a minute from one IP
gets a 429.

## Configuration

| Variable | Default (container) | Purpose |
|---|---|---|
| `COHERE_API_KEY` | none (**secret**) | Model API key, from Secret Manager / Key Vault |
| `PP_DAILY_BUDGET` | `200` | Uncached answers per UTC day (`0` = unlimited). Caps spend. |
| `PP_RATE_PER_MIN` | `8` | `/api/ask` requests per client IP per minute |
| `PP_CALLS_PER_MIN` | unset | Outbound model-call pacing. Set `9` on a Cohere **trial** key. |
| `PP_DEMO_USER` / `PP_DEMO_PASSWORD` | unset | If both are set, HTTP Basic auth on everything except `/api/health` |
| `PP_TRUST_PROXY` | `1` | Use `X-Forwarded-For` for the client IP (behind Cloud Run / Azure ingress) |
| `PP_TRUSTED_HOPS` | `1` | Proxies in front of the app. The client IP is read from the trusted (right) end of `X-Forwarded-For`, so a forged prefix cannot dodge the limit. |
| `PP_BACKEND` | auto | `cohere` when a key is set, otherwise `demo`: recorded Cohere answers to the example questions, no key or spend |
| `PP_EXPOSE_USAGE` | `0` | `1` exposes `/api/usage` (spend and budget). Keep `0` on public URLs. |
| `PP_CACHE_DIR` | `/tmp/policypair-cache` | Answer cache (ephemeral per instance) |
| `PORT` | `8080` | Set by the platform |

The rate limiter and daily budget are **per instance and in memory**. Run a single
instance (`max-instances 1`) to make the budget a real cap. With more instances, move them
to Redis or the platform's API gateway.

**Spend on a public demo:** worst case is `PP_DAILY_BUDGET` answers per day. From this
project's usage ledger, an uncached answer costs about **$0.0065** at list prices: rerank
$0.002, plus Command A at ~1,400 input and ~90 output tokens, about $0.0045. The default
200/day therefore caps spend near **$1.30/day**. A compare-mode question counts as two
answers. Repeats are free while the instance's cache lasts; it starts empty on each new
instance.

## Option A: Google Cloud Run (Montréal, `northamerica-northeast1`)

```bash
gcloud services enable run.googleapis.com cloudbuild.googleapis.com secretmanager.googleapis.com
# paste the key on stdin, so it never appears in shell history or process lists
gcloud secrets create cohere-api-key --replication-policy=user-managed \
  --locations=northamerica-northeast1 --data-file=-
gcloud run deploy policypair --source . --region northamerica-northeast1 \
  --max-instances 1 --min-instances 0 --memory 1Gi --cpu 1 --concurrency 8 \
  --set-secrets COHERE_API_KEY=cohere-api-key:latest \
  --set-env-vars PP_DAILY_BUDGET=200,PP_RATE_PER_MIN=8,PP_CALLS_PER_MIN=9 \
  --allow-unauthenticated            # or omit, and grant roles/run.invoker to specific people
```

Grant the service's runtime service account `roles/secretmanager.secretAccessor` on the
secret. For a password-gated demo, add `PP_DEMO_USER`/`PP_DEMO_PASSWORD` from a second
secret.

## Option B: Azure Container Apps (Canada Central)

```bash
az group create -n policypair-rg -l canadacentral
az containerapp up -n policypair -g policypair-rg -l canadacentral --source . \
  --ingress external --target-port 8080
# store the key as a Container Apps secret (or a Key Vault reference) and map it to the env var
az containerapp secret set -n policypair -g policypair-rg --secrets cohere-api-key=<from Key Vault>
az containerapp update -n policypair -g policypair-rg --min-replicas 0 --max-replicas 1 \
  --set-env-vars COHERE_API_KEY=secretref:cohere-api-key PP_DAILY_BUDGET=200 PP_RATE_PER_MIN=8
```

## Data residency and privacy notes

- Hosting in a Canadian region keeps the app, its logs and its answer cache in Canada.
  **Questions are still sent to the model API.** If residency of the prompts matters,
  confirm where Cohere processes requests for your account, or use a Cohere deployment
  offered in a Canadian region by your cloud provider. Point the client at it via the SDK's
  base URL.
- The answer cache stores generated answers and hashed questions, not question text.
- The app logs request metadata only (language, latency, billed or not, citation count),
  **never the question text**, because analysts may paste personal information.
- The UI says it is an unofficial prototype and carries no Government of Canada branding.
  Keep it that way on any public URL.

## Before a real pilot

- Put the instance behind SSO (Cloud Run IAM / Entra ID) instead of a shared password.
- Move rate limits and budget to a shared store if you need more than one instance.
- Add an uptime check on `/api/health` and an alert on 429/5xx rates.
- Re-run `python -m policypair.evaluate --set main` and `--set hard` after any corpus or
  model change. Re-run `python -m policypair.index` after re-ingesting.
