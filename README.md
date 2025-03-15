# Champion/Challenger Structured Extraction — the full MLOps loop

Invoice field extraction with **eval-gated deploys**, **canary rollout**,
**production drift monitoring**, an **automatic retrain trigger**, and a
**human-in-the-loop correction UI** that feeds fixes back into the golden set.

The point of this project is the loop closing, end to end:

```
        train / tune                track                 serve
  ┌──────────────────────┐   ┌───────────────┐   ┌──────────────────────┐
  │ champion + challenger│──▶│    MLflow     │──▶│ FastAPI + canary     │
  │ extraction strategies│   │  (all runs)   │   │ split (registry.json)│
  └──────────────────────┘   └───────────────┘   └──────────┬───────────┘
             ▲                                              │ every request logged
             │ retrain trigger                              ▼
  ┌──────────┴───────────┐   ┌───────────────┐   ┌──────────────────────┐
  │ golden set grows via │◀──│ correction UI │◀──│ monitor: LLM-judge   │
  │ human corrections    │   │ (React)       │   │ scores + embedding   │
  └──────────────────────┘   └───────────────┘   │ drift vs golden ref  │
             ▲                                   └──────────┬───────────┘
             └───────── CI eval gate: challenger ◀──────────┘
                        must beat champion to promote
```

## What's in the loop

| Stage | Where | What happens |
|---|---|---|
| Model layer | `extraction/` | A **champion** and a **challenger** strategy. Ships with two rule-based mock engines (run offline, genuinely different quality) and an Anthropic-API backend (`engine: "llm"`) — zero-shot vs few-shot prompting — when `ANTHROPIC_API_KEY` is set. |
| Tracking | MLflow (`mlruns/`) + SQLite | Every eval run logs params, per-field accuracy, F1, judge scores. |
| Eval gating | `evals/gate.py` + `.github/workflows/eval-gate.yml` | Golden set + LLM-generated edge cases. Field-level **F1** + **exact match** for structured fields, **LLM-as-judge** (offline similarity fallback) for fuzzy ones. Every PR runs the gate: the challenger must beat the champion by ≥0.01 overall or the build fails. |
| Serving | `serving/app.py` | FastAPI; each request is routed champion vs challenger by the **canary fraction**. Promotion requires the eval gate *and* live canary metrics to hold. |
| Monitoring | `monitoring/drift.py` | Every input is embedded (hashed bag-of-tokens); cosine distance of the rolling production window vs the golden-set centroid is the drift metric. Above threshold → alert → **retrain trigger** (artifact + event + optional GitHub workflow dispatch). Judge scores are tracked over time as the quality signal. |
| Orchestration | `flows/monitor_flow.py` | Prefect flow (or plain loop) running the drift check on a schedule. |
| Human-in-the-loop | Dashboard → Corrections tab | Fix a bad extraction; it is appended to `data/golden/corrections.jsonl` and becomes part of the eval set for the next run. |
| AI in the eval infra | `datagen/edge_cases.py`, `evals/judge.py` | An LLM generates adversarial eval cases and judges production quality — the AI isn't just the served model. |

## Quickstart (fully offline — no key, no GPU)

```bash
pip install -r requirements.txt
python -m scripts.seed          # golden set + edge cases + drift reference + initial evals
python -m evals.gate            # champion vs challenger verdict (exit code = CI gate)

uvicorn serving.app:app --port 8000              # serve
cd dashboard && npm install && npm run dev       # dashboard on :5173 (proxies /api)
```

Optional extras:

```bash
mlflow ui --backend-store-uri sqlite:///mlflow.db   # browse tracked runs
python -m flows.monitor_flow --interval 60  # scheduled drift checks (Prefect if installed)
docker compose up --build                   # api + mlflow + monitor, containerized
```

Set `ANTHROPIC_API_KEY` (and flip `"engine": "mock"` → `"llm"` in
`models/registry.json`) to serve real LLM extraction, LLM-as-judge scoring,
and LLM-generated edge cases.

## Demo script (the loop, in ~2 minutes)

1. **Evals tab** — champion vs challenger scores on the golden set; every run
   is in MLflow too.
2. **Live traffic tab** — *Send 30 normal docs*: judge scores are healthy for
   both models. Traffic splits by the canary slider on the Overview tab.
3. *Send 30 drifted docs* (EU invoices: decimal commas, `dd.mm.yyyy`, VAT
   wording) — judge scores visibly decay.
4. **Drift tab** — *Run drift check*: the embedding-distance metric crosses
   the threshold, a **drift alert** and a **retrain trigger** appear
   (`data/triggers/retrain-*.json`).
5. **Corrections tab** — pick a low-scoring extraction, fix the fields, save:
   the golden set grows (`data/golden/corrections.jsonl`).
6. **Overview tab** — *Promote challenger*: allowed only because the eval gate
   passed **and** live canary metrics hold; promotion history updates and the
   open retrain trigger is resolved. Run `python -m evals.gate` again — the
   gate now *fails* (the new challenger, the old champion, is worse), which is
   exactly what CI enforces on every PR.

## Scope guard

One extraction task (invoices), one champion + one challenger, one drift
metric that actually fires. No feature store, no multi-tenant platform —
the story is the loop closing.
