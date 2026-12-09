# Wavelength

Wavelength drafts marketing copy for individual US states, grounded in what is
actually happening in each one this week. A user saves a brand profile, writes a
brief, and gets one draft per selected state — each with a context panel showing
which regional signals were used, so they can judge a local reference before
publishing.

Small marketing teams localize captions, notifications, emails and newsletters
without regional staff. A general-purpose chatbot asked for "a Texas version"
answers from static training knowledge and produces stereotypes. Wavelength
retrieves live regional signals — weather, news, trending topics, events,
holidays, social posts, sports — ranks them against the brand and brief, and
passes only the few that earn their place into the generation prompt.

## Demo

There is no hosted deployment. The app runs locally against a local MongoDB; the
fine-tuned generator runs on a university GPU reached over an SSH tunnel, which
needs a cluster allocation and VPN.

**User-testing recording:** [Watch the session](https://drive.google.com/file/d/1O1eYY_2NqgOhM3TsbmDe4fAsekIIOrfg/view?usp=sharing)

**Application demo:** [demo.mov](demo.mov)

## Quickstart

Three terminals. MongoDB must be running before the backend starts — `db.py`
creates indexes at import, so Uvicorn exits if it cannot connect.

**1. MongoDB**

```bash
brew services start mongodb-community     # or: docker run -d -p 27017:27017 mongo
```

Run each terminal from the repository root. The commands below create a new local environment; preserve an existing `.env` rather than overwriting it.

**2. Backend**

```bash
cd src/backend
python3 -m venv venv && source venv/bin/activate
pip install -r requirements.txt
test -f .env || cp .sample.env .env
```

For scanned-PDF OCR on macOS, also install the system engine with `brew install tesseract`.

Set `JWT_SECRET` to any long random string (`openssl rand -hex 32`) and one
provider key. Verify the provider answers before using the UI:

```bash
python check_llm.py
uvicorn main:app --reload --port 8000
```

**3. Frontend**

```bash
python3 -m http.server 5500 --directory src/frontend
```

Open `http://localhost:5500`. Serve it rather than opening `index.html` from
disk: `common.js` calls `http://localhost:8000`, and from a `file://` origin the
session token and the cross-origin fetch are both unreliable.

**4. Signal data** — drafts are ungrounded until the pipeline has run:

```bash
source src/backend/venv/bin/activate
python -m pip install -r data/pipeline/requirements.txt nbconvert ipykernel
python -m ipykernel install --user --name wavelength --display-name "Wavelength"
# Configure source API keys and WIKIMEDIA_CONTACT in data/pipeline/.env.
# Use the same MongoDB URI and database as the backend.
python data/pipeline/run_extract.py
python data/pipeline/load_mongo.py
python3 -m nbconvert --to notebook --execute --ExecutePreprocessor.kernel_name=wavelength --ExecutePreprocessor.timeout=600 --output-dir /tmp/wl \
  data/pipeline/notebooks/json_to_tables.ipynb
python3 -m nbconvert --to notebook --execute --ExecutePreprocessor.kernel_name=wavelength --ExecutePreprocessor.timeout=600 --output-dir /tmp/wl \
  data/pipeline/notebooks/data_cleaning.ipynb
python3 data/pipeline/load_candidates.py
```

A snapshot older than `SIGNAL_LOOKBACK_DAYS` (default 2) yields an empty
candidate pool and drafts written from the brand alone. There is no scheduler;
re-run the pipeline before a demo.

**5. Demo brands** — three fictional brands with full product facts:

```bash
python src/backend/seed_brand_presets.py --dry-run
python src/backend/seed_brand_presets.py
```

They appear under **Brand settings → Try a demo brand**. Brand settings are
account-wide, so use a fresh project when switching brands.

## Configuration

All in `src/backend/.env`. See `.sample.env` for the full list.

| Variable | Purpose |
|---|---|
| `MONGODB_URI`, `MONGODB_DB_NAME` | Database connection |
| `JWT_SECRET` | Signs login sessions |
| `LLM_BASE_URL`, `LLM_MODEL`, `LLM_API_KEY` | Ranker and chat provider. Change all three together — `api_key()` returns `HF_TOKEN` whenever the base URL is the Hugging Face router |
| `LLM_PROVIDER_CHAIN` | `true` tries Gemini → Groq → Hugging Face, skipping missing keys |
| `GENERATION_BASE_URL`, `GENERATION_MODEL` | The fine-tuned adapter endpoint. Both or neither; blank falls back to the chain |
| `SIGNAL_LOOKBACK_DAYS` | How stale a snapshot may be. Default 2 |
| `FLUX_KEY`, `CLOUDFLARE_ACCOUNT_ID` | Image generation through Cloudflare Workers AI |

`.env` is read at import, so restart Uvicorn after editing it — `--reload` does
not pick it up.

## Tests

No MongoDB server, API keys or GPU needed:

```bash
cd src/backend && python3 -m unittest test_backend test_generation test_projects test_image_generation
cd ../.. && python3 -m unittest discover -s training -p 'test_*.py'
```

One training test errors on a stale fake tokenizer; see `training/README.md`.

## Repo structure

```
.
├── src/backend/      FastAPI app: auth, profile, retrieval, ranking, generation, images
├── src/frontend/     Vanilla JS, no build step
├── data/pipeline/    Nine-source extraction, cleaning notebooks, MongoDB loaders
├── data/fixtures/    Fictional brand presets for testing
├── training/         Dataset preparation, LoRA fine-tuning, the retrieval review harness
├── serving/          Slurm job and SSH tunnel for the fine-tuned adapter
├── reports/          Weekly reports and the final write-up
└── logs/             Rotating diagnostics and structured activity events
```

## Documentation

| Document | Covers |
|---|---|
| [SETUP.md](../../SETUP.md) | Detailed first-run setup |
| [data/README.md](../../data/README.md) | The nine signal sources, keys, cleaning and loading |
| [data/fixtures/README.md](../../data/fixtures/README.md) | Brand preset schema and import |
| [training/README.md](../../training/README.md) | Dataset preparation, LoRA training, the review harness |
| [serving/README.md](../../serving/README.md) | Serving the adapter on Slurm, the SSH tunnel, failure modes |
| [logs/README.md](../../logs/README.md) | Event coverage, privacy boundaries, retention |
| [reports/](../../reports/) | Weekly reports and the final evaluation write-up |

## Team

| Person | Hat | Accountable for |
|---|---|---|
| Stuti Patel | Product | Target users and regions, lean canvas, north-star metric, pitch and demo narrative |
| Riya Puri | Engineering | Pipeline and application end to end, API integrations, deployment, repo health |
| Vyom Agarwal | Data and Evaluation | Signal data and licensing, the evaluation harness and baselines, the safety gate, error analysis |
| Mokshda Gangrade | Users and Research | Retrieval and ranking models, brand presets, recruiting users and running sessions |

## Status

The product works end to end: signal extraction, retrieval with a safety gate
and source quotas, LLM ranking, per-state generation with an inspectable
evidence trail, and campaign images.

Measured so far: precision@3 of 20.0% and recall of usable signals of 85.7% on a
290-row human-labelled review subset, against a total-supply upper bound of 23.3%; safety-gate
precision of 66.7%, with the error concentrated in one refusal category.

Not yet measured: the fine-tuned adapter has no baseline comparison against the
base model, the held-out test split is unscored, and a second reviewer has not
labelled the overlap set, so the retrieval figures have no agreement ceiling.
See [report.md](report.md) for the full account.