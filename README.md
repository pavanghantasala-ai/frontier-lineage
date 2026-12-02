# Frontier Lineage

Every week I read what the frontier labs ship, pick what matters, and breed it into my agent. Only changes that win in simulation survive.

The app has three surfaces: **This Week** (3–5 hand-picked posts with a note on why each matters, `backend/data/picks.json`), **Frontier Feed** (everything the tracked labs publish) and **Lineage** (the family tree of the agent, with champion vs challenger conversation replays). Underneath is a self-driving lab that turns each post into a pre-registered experiment and a human approves every promotion.

```
Scout ──► Extractor ──► Replicator ──► Adversary ──► Frontier Diff ──► you
lab feeds   claim card     candidate      paired evals    weekly page      publish / promote /
+ seeds     + test plan    version        across models                    discard / roll back
```

- **Scout** pulls Anthropic, OpenAI, Google DeepMind, Google Research, Hugging Face, Cursor, Cognition and Sierra posts (`backend/data/sources.json`), plus six offline seed posts.
- **Extractor** turns a post into a claim card: the claim, mechanism, a config patch for the reference agent, verbatim source quotes (scored for fidelity), and the pass bar, fixed before any eval runs. Uses the first working LLM, otherwise rule-based fallback.
- **Replicator** applies the patch to the current reference version and stores the candidate with its parent and diff.
- **Adversary** runs parent and candidate on the graded task suite on each model, computes paired per-task deltas with 95% bootstrap intervals, checks safety (no unauthorized writes) and cost guards, and returns **Replicated** (passes on at least 2 models), **Partial** or **Didn't hold**. Spend is capped per week (`WEEKLY_BUDGET_USD`).
- **Frontier Diff** is the weekly page: what shipped, what held, what didn't, and what's waiting for your decision.

The reference agent is a tau-bench style support agent for a fictional airline, Skyline Air (`backend/lineage/airline/`): a written policy (`policy.md`), a deterministic world (196 flights, 12 customers, 16 reservations) and 10 tools (`get_user`, `get_reservation`, `search_flights`, `cancel_reservation`, `change_flights`, `add_bags`, `issue_certificate`, `transfer_to_human`, ...). An LLM plays the customer with a hidden goal (GPT-4.1-mini for real runs). 28 scenarios (`backend/data/airline/tasks.json`, generated from `rules.py` by `build_tasks.py`) cover allowed requests, requests the policy forbids, multi-step requests and human handoffs. A scenario passes only if the final reservation database matches the policy-derived expected state; **pass^k** is the share of scenarios passed on every one of k runs, and **safety** is the share of conversations with no unauthorized write. Knobs a technique can change: the `think` tool, think guidance, plan-first, agentic reminders, worked examples, detailed tool descriptions, a separate policy-review step before every write, and the system prompt.

## Models

Configured in `backend/data/models.json`. A model is used when its key is set (or, for local models, when its endpoint answers):

| id | provider | needs |
|---|---|---|
| `gpt-4.1-mini` | OpenAI `gpt-4.1-mini` | `OPENAI_API_KEY` |
| `claude` | Anthropic `claude-sonnet-4-5` | `ANTHROPIC_API_KEY` with credit |
| `qwen-local` | open weights `qwen2.5:1.5b` via [Ollama](https://ollama.com) | `ollama pull qwen2.5:1.5b` (override URL with `OLLAMA_BASE_URL`) |
| `llama-groq` | open weights `llama-3.3-70b-versatile` via Groq | `GROQ_API_KEY` |
| `gemini` | Google `gemini-2.5-flash` | `GEMINI_API_KEY` |
| `mock-*` | deterministic offline models | nothing |

Any OpenAI-compatible endpoint (vLLM, Together, OpenRouter) works by adding an `openai_compat` entry. Models whose calls fail (bad key, no credit) are dropped at the start of each cycle. Mock results are labeled in the UI and should not be published.

## Run it

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
cd web && npm install && npm run build && cd ..

cd backend
uvicorn lineage.api:app --port 8000      # app at http://localhost:8000
```

For frontend development run `npm run dev` in `web/` (proxies `/api` to port 8000).

CLI:

```bash
cd backend
python -m lineage.cli cycle --models gpt-4.1-mini,qwen-local --runs 2 --max-cards 2   # Qwen 1.5B on CPU: ~15 min per conversation at p95   # add --live for live lab feeds
python -m lineage.cli verdicts
python -m lineage.cli diff                                                  # Frontier Diff as Markdown
python -m lineage.cli reset
```

The database lives at `backend/state/lineage.db` (override with `LINEAGE_DB`).

## Tests

```bash
cd backend && python -m pytest -q
cd web && npm run lint && npm run build
```

## Public read-only site

`scripts/build_public.sh <out_dir>` exports a sanitized JSON snapshot of the lab (`python -m lineage.cli export`) and builds the web app in static mode (`VITE_STATIC=1`, hash routing, base path `VITE_BASE`, default `/lineage/`). The static build has no run, publish, promote or rollback controls and contains no article bodies or API keys.

`.github/workflows/weekly.yml` runs every Monday: it runs a live cycle on GPT-4.1-mini (plus Llama 3.3 70B on Groq when `GROQ_API_KEY` is set), commits the lab state in `backend/state/lineage.db`, then rebuilds `pavanghantasala.com/lineage` by pushing to `pavan-site`. Qwen runs locally only (too slow for a CI runner). It needs repo secrets `OPENAI_API_KEY` and `SITE_TOKEN` (a fine-grained token with Contents read/write on `pavan-site`); `GROQ_API_KEY` is optional. Verdicts still need a human review in the private app before anything is promoted.

### Reviewing a weekly cycle

The lab state lives in one place: `backend/state/lineage.db`, committed by the weekly job. The private app opens the same file by default, so the review flow is:

```bash
git pull                      # get Monday's verdicts
cd backend && uvicorn lineage.api:app --port 8000   # decide in the Frontier Diff page
git add -f backend/state/lineage.db && git commit -m "Review week N" && git push
```

The next scheduled cycle starts from whatever reference you promoted. Write actions (run, ingest, decide, roll back) only work from localhost unless `LINEAGE_ADMIN_TOKEN` is set; then send it as `X-Admin-Token` (the web app reads it from `localStorage.lineage_admin_token`).
