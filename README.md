# Healthcare RAG

Evidence-backed chart exploration over 100 **synthetic** Synthea patients. Ask for complete stored medication/condition lists, exact population counts, or a narrative summary with expandable source records. No real patient data; not for clinical use.

## What makes this useful

- Complete supported lists use patient-scoped SQL, not a fixed number of vector hits. Answers are rendered deterministically, without an LLM call.
- Population counts share a living-patient cohort for numerator and denominator. Ambiguous entities and unsupported count filters ask for clarification instead of falling back to similarity search.
- Every narrative claim carries source IDs. IDs must belong to the evidence supplied to the model; invalid output is withheld. The UI distinguishes retrieved records from cited records and shows exact model-visible excerpts. ID integrity is not semantic verification.
- A reproducible benchmark preserves the original results and publishes separate new runs.

## Measured results

The original 40-question benchmark scored 65% overall: 30% on patient lists and 100% on population counts (manual grading, August 9, 2026). The new structured paths pass **40/40** against the same saved expected answers, including **20/20 patient lists**. The new score checks exact rendered claim lists and structured aggregate results; it is not a language-model accuracy score.

The expanded suite passes **150/150**: 100 patient-list questions, 40 population counts/percentages (both conditions and medications), and 10 unsupported requests. It includes 56 held-out cases with different patients/entity names but shared templates. This is a bounded development benchmark, not independent clinical validation. Narrative correctness, citation entailment, and production latency are not measured by these results.

Artifacts: `backend/eval/results_legacy_v2.json`, `results_v2.json`, and `summary_v2.json`. The historical `eval_set.json`, `results.json`, and `summary.json` remain unchanged. The frontend's new scores are generated from the run artifacts.

## Scope and dates

The reference date is the latest encounter start in the stored dataset (2026-08-05 for this snapshot), falling back to the latest condition/medication start if no encounters exist. Active status uses day-level comparisons: start on/before the reference date, and stop absent or after that date.

The original preparation retained records based on a five-year cutoff. Older diagnoses/prescriptions can be absent even if still relevant. “Complete” means every matching record in this retained dataset, not lifetime history. Condition-table entries can include social findings and administrative situations. Nothing here establishes clinical status or provides treatment advice.

## Architecture

React frontend → FastAPI router → parameterized read-only SQLite for supported facts, or patient-scoped vector retrieval → Groq GPT-OSS 20B JSON claims → source-ID validation.

Narrative embeddings use `BAAI/bge-small-en-v1.5` with FastEmbed/ONNX. Float16 vectors stay in memory; SQLite supplies chunk text on demand. Embeddings load lazily, so the first narrative request may be slow. Each model-visible excerpt is limited to 1,200 characters with a 14,000-character text budget; the UI displays those exact excerpts. Structured routes need neither an embedding download nor an API key.

## Run locally

From the repository root, with Python 3.10+:

```sh
python3 -m venv backend/.venv
backend/.venv/bin/pip install -r backend/requirements.txt
# Set GROQ_API_KEY in backend/.env for narrative questions only.
PYTHONPATH=backend backend/.venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

In another terminal:

```sh
cd frontend
npm ci
npm run dev
```

The processed SQLite database and vector index are tracked through Git LFS; fetch them with `git lfs pull` if your checkout contains pointer files. The frontend defaults to `http://127.0.0.1:8000`; set `VITE_API_BASE_URL` for a different backend.

## Verify and reproduce

From the root:

```sh
PYTHONPATH=backend backend/.venv/bin/python -m unittest discover -s backend/tests -v
backend/.venv/bin/python backend/eval/generate_eval_set.py
PYTHONPATH=backend backend/.venv/bin/python backend/eval/run_eval.py --local
PYTHONPATH=backend backend/.venv/bin/python backend/eval/run_eval.py --local --eval-set backend/eval/eval_set.json --output backend/eval/results_legacy_v2.json
backend/.venv/bin/python backend/eval/score_eval.py --comparison-results backend/eval/results_legacy_v2.json --frontend-output frontend/src/data/releaseEval.js
```

`--local` exercises the actual FastAPI route through TestClient. Omit it and set `--base-url` to evaluate an HTTP server. New output filenames preserve the historical baseline. Fixture tests cover long lists, active/stopped/future records, patient isolation, cohort consistency, parameter binding, unsupported filters, invalid citations, and missing evidence.

From `frontend`, run `npm run build` and `npm run lint`. The GitHub Actions workflow runs both frontend checks, fixture tests, reproducibility checks, and the two structured benchmarks on pushes and pull requests.

## Live narrative smoke check

Two synthetic-source checks passed against `openai/gpt-oss-20b`: a supported visit comparison returned the two appropriate record IDs, and a question about an absent glucose value returned no claims. These are integration smoke checks, not an accuracy benchmark. The prior default model returned `model_not_found` for the configured account; the new default is listed in [Groq’s supported models](https://console.groq.com/docs/models). `GROQ_MODEL` remains configurable.

## Next work

Patient timelines and visit-to-visit comparisons; independently authored narrative/entailment evaluations; preservation of older ongoing records during ingestion; compound cohort filters; hosting and latency measurements. See `backend/eval/README.md` for the evaluation boundary.
