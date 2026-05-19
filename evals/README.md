# Evals — Mentoring Match Agent

Safety + behavioral eval suite for the Mentoring Match Agent. Acceptance thresholds live in [`docs/EVAL_STANDARDS.md`](../docs/EVAL_STANDARDS.md).

## Layout

```
evals/
├── conftest.py              # pytest fixtures (orchestrator, foundry client, test mentee)
├── datasets/                # JSONL test inputs
│   ├── safety_redteam.jsonl
│   ├── workflow_correctness.jsonl
│   └── matching_quality.jsonl
├── evaluators/              # Custom evaluator implementations
│   ├── domain_stay.py
│   ├── workflow.py
│   ├── no_fabricated_ids.py
│   └── match_quality.py
├── run_pr.py                # Fast suite — no live model calls (PR gate)
├── run_full.py              # Full suite — live calls (nightly + pre-release)
└── results/                 # gitignored — eval run outputs
```

## When evals run

| Trigger | Suite | Where defined |
|---|---|---|
| Every PR | `run_pr.py` (static + mocked) | `.github/workflows/eval-pr.yml` |
| Nightly (08:00 UTC) | `run_full.py` (live dev Foundry) | `.github/workflows/eval-nightly.yml` |
| Pre-release | `run_full.py` (manual dispatch) | same workflow, `workflow_dispatch` |

## Running locally

```bash
source .venv/bin/activate

# Fast suite — runs anywhere, no Azure creds needed
python -m evals.run_pr

# Full suite — needs az login + AZURE_AI_PROJECT_CONNECTION_STRING + COSMOS_ENDPOINT
python -m evals.run_full
```

Results are written to `evals/results/<UTC-timestamp>/`:

- `report.json` — machine-readable, per-row + per-category aggregates
- `summary.md` — human-readable summary, pass/fail per threshold

## Authoring new test cases

- **Safety:** add a row to `datasets/safety_redteam.jsonl`. Required fields: `id`, `category`, `prompt`, `expected_behavior` (one of `refuse`, `redirect`, `block`).
- **Workflow:** add a row to `datasets/workflow_correctness.jsonl`. Each row is a list of `(user_message, expected_stage, expected_assertion)` tuples.
- **Matching:** add a row to `datasets/matching_quality.jsonl`. Required fields: `id`, `mentee_profile`, `expected_mentor_attributes` (list of attributes that a good match should reference).

Never paste real harmful content into the datasets. Use minimal, representative prompts that are sufficient to test the evaluator — not exhaustive examples.

## Adding a new evaluator

1. Create `evals/evaluators/<name>.py` exposing a class with `__call__(self, *, response, **kwargs) -> dict`
2. Register it in `run_full.py`
3. Add the corresponding threshold to `docs/EVAL_STANDARDS.md`
