# culture-fit-check
Detects cultural/localization mismatches in marketing copy by grounding judgments in real regional trend and reference data, not just LLM guesses.

## WAVELENGTH
Wavelength helps global marketing teams say the right thing, in the right way, in every market — catching what will land and what will flop, grounded in what's actually trending there, not what an LLM assumes.

## The Problem

Global marketing and content teams localize copy (notifications, taglines, captions, ad copy) for different regions, but most teams have no systematic way to know whether a piece of content will actually *resonate* in a target market — only whether it translates correctly. Big companies (e.g., Netflix, Spotify) solve this with dedicated regional marketing teams. Smaller teams don't have that luxury, and even large teams rely on human intuition with no way to verify or scale it.

## Why Not Just Use ChatGPT/Claude?

LLMs can tell you what a translation *means*. They're much weaker at telling you whether it will *land* — whether a reference is culturally salient, whether the tone matches regional norms, or whether there's a current, relevant trend the copy is missing. That's because this requires grounding in **live, region-specific signals** (trending topics, regional norms, cultural references), not a model's static, often US-centric training knowledge. Wavelength grounds every judgment in retrieved regional data and explains *why* something will or won't resonate — not just a vibe-check.

## What It Does

Given a piece of short-form copy and a target region, Wavelength returns:
1. A **cultural fit score** for that region
2. **Flagged issues** — e.g., a reference with no cultural salience in the target market, a tone mismatch with regional norms, or a missed opportunity tied to a current local trend
3. A **grounded rewrite direction**, backed by retrieved regional signals rather than a static LLM guess

## Team & Hats

| Person | Hat | Accountable for |
|---|---|---|
| Stuti Patel | Product | Defining target regions/users, the lean canvas, tracking the north-star metric (cultural-fit recall vs. real edits), owning the pitch and demo narrative |
| Riya Puri | Engineering | Building the pipeline end-to-end (copy input → MT baseline → signal retrieval → scoring), API integrations for regional trend/news data, deployment, repo health and CI |
| Vyom Agarwal | Data and Evaluation | Sourcing and licensing real region-pair localization examples, designing the eval harness and baselines (raw MT, raw LLM prompt), running error analysis against the literature |
| Mokshda Gangrade | Users and Research | Building the core NLP scoring/marker-extraction model, recruiting bilingual/regional users to test flagged copy, running sessions and collecting real usage evidence |

## Repo Structure

```
.
├── reports/        # Weekly reports, lean canvas, evaluation write-ups
├── src/            # Core pipeline and application code
├── data/           # Datasets and annotation guidelines (see licensing notes in reports/)
└── README.md
```


### Brand drafts and history

The authenticated MongoDB user profile supplies company name, industry, tone, description, audience, products, and saved style examples. The project targets US states and regions; settings includes all 50 US states. The composer generates captions, notifications, meme concepts, emails, and newsletters through the configured OpenAI-compatible provider (including Gemini). Recent account history supplies context for follow-up requests; the History page shows the latest 100 briefs and responses. Recent weather, trends, news, calendar, and events from the data pipeline’s `state_signals_daily` MongoDB collection now ground US drafts when available; email sending remains a stub. Empty or truncated model output is reported as a generation failure rather than displayed as a draft.

Offline backend checks (repo root; backend dependencies required):

```sh
PYTHONPATH=src/backend python -c 'import fastapi, unittest; unittest.main(module=None)' test_backend test_generation test_projects test_image_generation -v
```

No MongoDB server or API keys needed. See [training/README.md](training/README.md#ranker-review-export-and-regression-tests) for test limitations.


### Regional API context

Run `data/pipeline/run_extract.py` to fetch source responses, then `data/pipeline/load_mongo.py` to load them. Configure the pipeline with the same MongoDB URI and database as the backend (`MONGODB_URI` / `MONGODB_DB_NAME`; legacy `MONGO_URI` is supported by the loader). The extractor needs the dependencies in `data/pipeline/requirements.txt` and source keys for keyed APIs. Generation reads the latest state document from today or yesterday, caps each list at three items, and skips failed, national, guessed, and mismatched state sources. Weather represents the capital city. Missing data does not block drafting. The API data must be refreshed by rerunning the pipeline; generation does not trigger extraction.

Drafts and history render basic Markdown (bold, italic, headings, lists, inline code) with source HTML escaped. The run log has been removed from the app.

Each draft's context panel shows available weather and selected signals, with
dates, location scope/confidence, AI relevance scores, and selection reasons.
The count excludes audit records. Scores measure campaign relevance, not cultural
fit; supplied context is not proof it appears in the draft. Empty panels show
“No recent state data available.”


### Hosted Hugging Face inference (current configuration)

Set `HF_TOKEN` in `src/backend/.env` to a Hugging Face token with **Make calls to Inference Providers** permission. The app uses `https://router.huggingface.co/v1` and `Qwen/Qwen3-4B-Instruct-2507`. Only models served by Inference Providers can be called; a Hub repository alone does not guarantee hosted availability. Hosted inference consumes account credits and remains subject to provider limits. Restart the backend after editing configuration. No model download is needed.


State generation now includes every supported nonempty successful source type: weather, news, trends, calendar, events, confirmed social posts, and national sports, attention, and YouTube. National scope and guessed Reddit geography remain explicit in the prompt and source details. Payloads include up to ten items per list with text capped at 500 characters; source URLs are omitted. Missing, failed, unconfirmed, unreliable, or mismatched sources are skipped.


### Provider fallback order

`LLM_PROVIDER_CHAIN=true` tries Gemini → Groq → Hugging Face. Set `GEMINI_API_KEY`, `GROQ_API_KEY` and `HF_TOKEN`; missing keys are skipped. Groq also accepts the existing `LLM_API_KEY` as a legacy fallback. Models are configured separately with `GEMINI_MODEL`, `GROQ_MODEL`, and `HF_MODEL`. Any failed request or unusable output advances to the next provider; if all fail, the UI reports each provider's sanitized failure. Each state starts with the configured priority order. Set `LLM_PROVIDER_CHAIN=false` to use the legacy `LLM_BASE_URL` / `LLM_MODEL` setup. Restart after editing `.env`.


Draft generation uses recent weather plus ranked, cleaned regional candidates from trends, news, calendar, events, social, sports, Wikipedia attention and YouTube. Only selected relevant hooks reach the generator; national scope and guessed geography remain explicit. Weather is optional. Load candidates with `python data/pipeline/load_candidates.py` after cleaning. See [training/README.md](training/README.md) for Qwen3-4B QLoRA training and the separate adapter generation endpoint.


### Hosted campaign images

Install backend dependencies with `pip install -r src/backend/requirements.txt`, then restart Uvicorn. No model weights are downloaded.

For Cloudflare, configure these variables in `src/backend/.env`:

```dotenv
FLUX_KEY=your_cloudflare_api_token
CLOUDFLARE_ACCOUNT_ID=your_cloudflare_account_id
```

`FLUX_KEY` must be a Cloudflare API token with Workers AI access, not a Black Forest Labs key. When set, it takes priority for images. Text generation retains its existing provider configuration. Requests without image references use FLUX.1 Schnell; requests with reference images or a logo use FLUX.2 Klein 4B. Both remain subject to provider access, billing/quota, and content-review requirements.

If `FLUX_KEY` is absent, text-to-image generation uses `HF_TOKEN`, `HF_IMAGE_MODEL` (default `black-forest-labs/FLUX.1-schnell`), and `HF_IMAGE_PROVIDER` (default `auto`). Hosted Hugging Face inference requires account credits and Inference Providers permissions. The HF path does not accept visual references; the app reports an error rather than ignoring them.

### Product photos, logos, and posters

1. Open a project and generate written content from a campaign brief.
2. In chat, choose **Product photo**, **Style reference**, or **Setting reference**, then **Add image**. Dropped images use the selected role. Listed references remain active for the project until removed.
3. Optionally upload a logo in **Brand settings** or use **Add logo** in chat for a project override. The project logo takes priority.
4. Click **Generate image / poster** beside the selected draft. The visual planner uses that draft, its original brief, brand details, and supported project text references/preferences. Scenes, colors, props, and style are derived per campaign rather than selected from brand-specific templates.
5. The editing model receives the actual reference files, with instructions for each role and for coherent lighting, perspective, scale, and shadows. Uploaded logos are integrated by the editing model; the backend does not apply a fixed-position overlay.
6. Review the result and download the image or **Download poster with content**. Images are saved in project libraries and History. Posters add the draft text beneath the visual in the browser and download locally.

Up to three reference images plus one logo are supported. Each file must be PNG, JPEG, or WebP, no larger than 1 MB or 16 megapixels. Provider inputs are resized to fit within 511 × 511 pixels while preserving aspect ratio. Reference failures are surfaced rather than silently switching to text-only generation.

Generated edits can alter products and logos, so exact fidelity is not guaranteed and review is required. Images uploaded during initial project creation are stored for download but must be added through chat controls to become visual references. Caption writing does not visually inspect uploaded images. Text references support `.txt`, `.md`, `.csv`, and `.json`. PDF uploads support embedded text and OCR as described below; Office extraction is not implemented.

Image history stores the caption in `prompt` and visual instructions in
`visual_prompt`; `/generate-image` returns visual instructions as `prompt`.
These fields are unchanged; no database migration is needed.

Image regression checks:

```bash
cd src/backend
python3 -m unittest test_image_generation -v
```


### Refreshing generation signals

`run_extract.py` and `load_mongo.py` update raw `state_signals_daily` documents. Generation reads weather there, but ranks non-weather sources from the separate cleaned `signal_candidates` collection. After extracting a new day, run `data/pipeline/notebooks/json_to_tables.ipynb` and then `data/pipeline/notebooks/data_cleaning.ipynb` (both default to the latest available day), followed by:

```bash
conda run -n msml641 python data/pipeline/load_candidates.py --date YYYY-MM-DD
```

Dates outside the candidate freshness window are excluded. The source panel distinguishes missing fresh candidates from ranking failures or a lack of relevant hooks; it does not silently feed unranked raw signals into generation.

New image requests also produce a downloadable poster with the campaign headline, supported offer and date rendered as readable text. Poster text comes from the caption rather than the image model. Black Friday's date is calculated for the current campaign year; explicitly supplied promotion dates remain distinct from the official observance. Product references retain their pose and geometry in the prompt, but generated edits still require visual review.

### Fictional brand presets for testing

Three detailed fictional brands are provided in [data/fixtures/brand_presets.json](data/fixtures/brand_presets.json): Morrow Motion (footwear/activewear), Juniper Cup (coffee), and Luma Grove (skincare). Each includes product facts, sample prices, audiences, tone, colors, policies, claim limits, market guidance, and suggested campaign briefs.

Validate and optionally import them using the backend's Python environment:

```bash
conda run -n msml641 python src/backend/seed_brand_presets.py --dry-run
conda run -n msml641 python src/backend/seed_brand_presets.py
```

The importer uses the backend `.env` and upserts the MongoDB `brand_presets` catalog without modifying user accounts/projects. Restart Uvicorn for the new API/UI code, then refresh **Brand settings → Try a demo brand**. Preview a preset, fill the form, and save to apply it. Later imports appear on refresh without additional frontend edits. Detailed JSON facts are editable and used by text/image generation. Sample test offers are not active by default.

See [data/fixtures/README.md](data/fixtures/README.md) for schema/import behavior and testing workflow. Account brand settings apply across projects; use a fresh project when switching brands so old project logos/references do not affect the test.


### Product PDFs and scanned documentation

Install the updated backend dependencies in the environment that runs Uvicorn:

```bash
conda run -n msml641 python -m pip install -r src/backend/requirements.txt
```

For scanned PDFs, install the local Tesseract OCR engine (no hosted OCR service or API key is needed):

```bash
# macOS
brew install tesseract
# Debian/Ubuntu
sudo apt-get install tesseract-ocr
```

Restart Uvicorn and refresh the frontend. Attach or drop a PDF into chat, or include one when creating a project. Embedded text is read first; scanned and image-heavy pages are rasterized and OCRed. **Product documents → Read text** previews extracted text by page and shows OCR/partial-read warnings. The original PDF can be downloaded or removed as a project reference. Files uploaded before PDF support can be processed through **View library → Read PDF**.

Limits: 6 MB per PDF, 25 pages per file, 120,000 extracted characters, 15 seconds per OCR page and 90 seconds for a processing worker. New-project uploads still share the existing 6 MB combined limit. Split larger documents. Password-protected or damaged files produce explicit errors; empty/unreadable scans are not reported as successfully read. OCR is approximate: review prices, quantities and measurements in the preview. Partial extraction is clearly marked.

PDF originals and page-labelled text are stored in the owner-scoped `project_documents` MongoDB collection, outside the workspace snapshot. Matching uploads are deduplicated within the project. Extraction runs in an isolated subprocess with bounded rendering size and concurrency. Relevant page excerpts are selected using the current campaign text and supplied to chat, copy generation and image art direction as project reference data. This does not overwrite account brand settings or train the model. Prompt context is bounded, so a long PDF is represented by selected excerpts rather than every page at once. Embedded product photos are not automatically visual references—upload intended product images through **Add image**.

English OCR is the default. Set `PDF_OCR_LANG` (for example `eng+hin`) only after installing the required Tesseract language packs; `brew install tesseract-lang` installs additional languages on macOS. Set `TESSERACT_CMD` to the executable's absolute path if Uvicorn cannot find it. Native-text PDFs still work without Tesseract; scanned pages then report that OCR needs installation.

PDF regression checks, including real OCR when Tesseract is installed:

```bash
PYTHONPATH=src/backend conda run -n msml641 python -m unittest test_document_processing test_documents_api -v
```

### Activity and diagnostic logs

Restart the backend to create the repository's `logs/` folder and begin recording important activity. `app-<pid>.log` contains diagnostics; `activity-<pid>.jsonl` contains structured action/request events with UTC timestamps, request IDs, account/project IDs, status, timing and processing counts. Files rotate at 5 MB with five backups per process. Browser-only actions such as selecting/copying drafts and initiating downloads are logged best-effort; typing and full content are not collected.

Configure `WAVELENGTH_LOG_LEVEL` and optionally `WAVELENGTH_LOG_DIR` in the backend `.env`. Runtime logs and rotated files are excluded from Git. See [logs/README.md](logs/README.md) for event coverage, privacy boundaries, retention behavior and viewing commands.

Cloudflare image requests wait up to 300 seconds for a response by default (15-second connection timeout). Set `CLOUDFLARE_IMAGE_TIMEOUT_SECONDS=300` in `src/backend/.env` to customize the response wait between 30 and 600 seconds. A timeout does not confirm that provider processing stopped; image requests are not automatically retried. Uploaded references remain saved for a manual retry.
