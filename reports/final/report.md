---
team: Wavelength
session: Final Report
date: 2026-12-08
members:
- name: Stuti Patel
  github: stupatel
  hat: Product
- name: Riya Puri
  github: riyaapuri
  hat: Engineering
- name: Vyom Agarwal
  github: vyomya
  hat: "Data&Eval"
- name: Mokshda Gangrade
  github: mokshdagangrade
  hat: "Users&Research"

north_star:
  metric: precision@3 of selected signals against human judgement, reported with recall of usable signals
  value: "precision@3 20.0% (18/90); recall of usable signals 85.7% (18/21)"
  previous: not measured
  note: >
    Measured on the 290-row labelled review subset, not the 40-candidate pool
    the product builds at request time. With 21 usable signals across 30
    samples and 90 top-3 slots, an upper bound for precision@3 is 23.3%; the
    ranker recovered 85.7% of labelled usable signals. A single reviewer labelled
    the set and the overlap slice is unlabelled, so inter-rater agreement
    has not been measured.
---


# Wavelength: Final Report


## 1. Problem and users

Marketing teams adapt copy for different regions, but most have no systematic way to know whether a message will land in a given market, only whether it reads correctly. Large companies solve this with regional marketing staff. Smaller teams rely on intuition or a general-purpose chatbot, and a chatbot works from static, often US-centric training knowledge rather than what is happening in a market this week.

Our users are small-business owners and content marketers who produce captions, notifications, emails and newsletters for several US states and cannot hire a regional team. Before Wavelength they would write one national version, or ask a general LLM for "a Texas version" and get stereotypes without current context.

Wavelength addresses this with a drafting tool grounded in current regional context. A user supplies a brand profile and a brief, and the product returns a draft for each selected US state, informed by recent local signals such as weather, news, events, holidays and social activity. Each draft comes with a context panel showing which signals were used, so the user can judge whether a regional reference is relevant before publishing. The scope is the 50 US states.


## 2. Product

Wavelength is a web app (vanilla JavaScript frontend, FastAPI backend, MongoDB). A user signs up, saves brand details (tone, audience, products, style examples), creates a project, and writes a brief. For each selected state the app returns a draft, the regional signals that grounded it, and optionally a campaign image and poster. Projects keep chat, drafts, feedback and uploads together, and a History page keeps the latest 100 briefs.

```
9 public sources ──► run_extract.py ──► raw docs (state_signals_daily, national snapshot)
weather, news, trends,                          │
calendar, Reddit, sports,                       ▼
events, Wikipedia, YouTube          json_to_tables.ipynb ──► Parquet tables
                                               │
                                               ▼
                                   data_cleaning.ipynb ──► signal_candidates (MongoDB)
                                               │
brand profile + brief ──┐                       ▼
                       │         candidate pool: state/national scope, freshness,
                       │         dedupe, safety gate, source quotas (cap 40)
                       │                       │
                       │                       ▼
                       │         LLM ranker: scores every candidate,
                       │         keeps up to 3 with score >= 5
                       ▼                       │
               prompt_builder  ◄───────────────┘
                       │
                       ▼
      generator: fine-tuned adapter (vLLM, SSH tunnel), when configured
                 otherwise hosted chain (Gemini → Groq → Hugging Face)
                       │
                       ▼
 per-state drafts + context panel (signal, scope, score, reason) ──► image / poster (FLUX)
```

The pipeline collects nine sources for all 50 states. Weather is read directly from the raw daily snapshot (state capital only); the other eight sources pass through cleaning into signal_candidates. Weather, news, trends, calendar, social posts and events are fetched per state. Wikipedia attention, sports and YouTube are national and stored once. Every document carries a geographic tag (scope and confidence), so a national item can never pass as local. The cleaning step standardizes text, URLs and dates, removes confirmed repeats and flags uncertain duplicates, noise and location conflicts. Retrieval builds a pool of at most 40 signals balanced across source types, and only the up-to-three signals the ranker scores 5 or higher reach the generator. If nothing qualifies, the draft is written from the brand alone and the API reports that no hook was available.

Signals are used only if their snapshot is at most two days old (SIGNAL_LOOKBACK_DAYS, default 2). This can be changed manually. The draft's context panel shows each selected signal with its date, location scope and confidence, relevance score and selection reason. We labelled the score as campaign relevance rather than cultural fit, because it is a model judgement.

We also trained a fine-tuned generator: Qwen3-4B-Instruct-2507 with LoRA on a brand-copy corpus, served by vLLM on a UMIACS Nexus GPU and reached through an SSH tunnel. One vLLM process serves the base model for ranking and the adapter for drafting. The trained adapter is the primary generation model for our project; the application uses it when its serving endpoint is configured. The hosted provider chain provides an alternative when that endpoint is not configured. At inference, the prompt combines the current brief and brand facts with saved brand-copy examples to guide tone and rhythm without reusing old campaign claims. This is one-shot prompting when one example is supplied and few-shot prompting when several are supplied; brand facts alone are context, not a demonstration. These examples complement the retrieval-augmented generation (RAG) pipeline described above: example-based prompting guides brand voice, retrieved evidence supplies regional context, and the configured generator produces the draft in one combined workflow.


## 3. NLP method and evaluation

**Pipeline:** The method is retrieval-grounded generation with an LLM ranker in the middle. Our first measurement showed why the ranker is an LLM call: lexical retrieval fails on these signals. TF-IDF cosine between a seasonal-launch brief and the Texas pool peaked at 0.037, and the top matches were band names containing the word "friends". Signal texts average about 40 characters of proper nouns, so there is little text to match on.

**Retrieval-augmented generation (RAG):** Regional evidence is retrieved from MongoDB at request time, rather than learned in the adapter weights. Retrieval uses geographic scope, freshness, deduplication, safety filtering and source quotas; it does not use an embedding index or vector similarity search. The LLM ranker assesses campaign relevance against the brief and brand profile, returns structured scores and reasons, and passes only qualifying signals to the generation prompt. If retrieval is empty or ranking fails, no unranked hooks are substituted: generation continues from the brand and brief, with weather available separately when present. Refreshing the signal store therefore updates the context without retraining the model.

**Prompting and model roles:** Each generation request combines brand facts, the current brief, target state, selected evidence, recent conversation and saved writing examples. One supplied example gives one-shot guidance; multiple examples give few-shot guidance, with up to 20 saved examples included. Examples guide tone and rhythm rather than establish product facts or active offers. Format-specific instructions distinguish captions, notifications, memes, emails and newsletters. The prompt prioritizes the current brief, treats retrieved text and uploaded context as reference data, and prohibits invented claims and regional stereotypes. Example-based prompting, RAG and fine-tuning operate together in the same generation path. Ranking uses the base or hosted model through a separate call; drafting uses the Qwen3-4B-Instruct-2507 LoRA adapter when its endpoint is configured. Only adapter parameters are trained, while the base weights remain frozen.

**Data and split:** The fine-tuning corpus is `brandvoice_briefs` (real brand copy, 83 brands, CC0). The other candidate, `marketing-instruct-8k` (Apache 2.0, 8,441 rows), was **excluded after inspection**: 1,307 of its targets contain bracketed placeholders such as `[X]` and 1,260 open with a markdown heading, which would teach the output format the product must not produce. We split the brand corpus 809 / 98 / 97 (train / validation / test) with seed 42, keeping together any connected group sharing a normalised prompt, completion or brand, so no brand crosses a split. The corpus holds 1,004 brand examples. Training used LoRA rank 16 and alpha 32 on all linear layers, effective batch 16, learning rate 1e-4 with a cosine schedule, a 4096-token context, and loss on completion tokens only.

The 97-row test split has not been used, and no test-split evaluation exists in `training/out/`. It is held for the base-versus-adapter comparison described under Baselines, which has not been run. The split removes exact overlap only, not paraphrases or campaign families.

**Metrics and results:** Retrieval was evaluated on a 290-row stratified review set, source-balanced and shuffled, with model scores hidden from the reviewer. Measured on one cleaned snapshot, with the shipped safety gate and candidate pool. Confidence intervals are descriptive Wilson intervals at 95%; candidate-level intervals do not account for clustering within campaign samples.

| Measure | Result | 95% CI |
|---|---|---|
| Gate-passed candidates a human rated "would use" (score 2) | 21 of 230 (9.1%) | 6.0–13.6% |
| Gate-passed candidates rated plausible or better (score ≥ 1) | 78 of 230 (33.9%) | 28.1–40.3% |
| Samples with no "would use" signal anywhere | 14 of 30 (46.7%) | 30.2–63.9% |
| Samples with nothing even plausible | 0 of 30 (0.0%) | 0–11.4% |
| Safety-gate precision (refusals a human also judged unusable) | 40 of 60 (66.7%) | 54.1–77.3% |
| Gate refusal rate over the snapshot | 7.6% (2,631 of 34,532); trends 26.1% | — |

Label distribution across all 290 rows: 192 scored 0, 75 scored 1, 23 scored 2. All 16 rows the reviewer flagged as a first pick also carry score 2, which is an internal-consistency check rather than an agreement ceiling.

Per source, among gate-passed candidates:

| Source | "Would use" | 95% CI | Plausible or better | 95% CI |
|---|---|---|---|---|
| events | 5/75 (6.7%) | 2.9–14.7% | 30/75 (40.0%) | 29.7–51.3% |
| social | 11/67 (16.4%) | 9.4–27.1% | 30/67 (44.8%) | 33.5–56.6% |
| news | 3/51 (5.9%) | 2.0–15.9% | 10/51 (19.6%) | 11.0–32.5% |
| trends | 0/26 (0.0%) | 0.0–12.9% | 3/26 (11.5%) | 4.0–29.0% |
| calendar | 2/4 (50.0%) | 15.0–85.0% | 4/4 (100%) | 51.0–100% |
| sports | 0/3 (0.0%) | 0.0–56.2% | 0/3 (0.0%) | 0.0–56.2% |
| youtube | 0/2 (0.0%) | 0.0–65.8% | 0/2 (0.0%) | 0.0–65.8% |
| attention | 0/2 (0.0%) | 0.0–65.8% | 1/2 (50.0%) | 9.5–90.5% |

The intervals matter more than the point estimates here. Four of the eight sources rest on fewer than five observations and their intervals span most of the range, so they support no conclusion about those sources.

**Ranker.** The review artifact was first generated without a reachable provider, so every row carried `rank_method: fallback:no-llm` and no model rank, and the headline retrieval metric was blank. On December 8, 2026, we re-scored the same 290 items with the current ranker, grouped into their original 30 samples. The ranker sees the brand name, industry, brief and state — the same context the reviewer saw — so the comparison is symmetric.

| Measure | Result | 95% CI |
|---|---|---|
| precision@3 | 18/90 (20.0%) | 13.0–29.4% |
| upper bound given the total usable signals | 21/90 (23.3%) | — |
| recall of usable signals | 18/21 (85.7%) | 65.4–95.0% |
| lenient precision@3 (counts "plausible stretch") | 47/90 (52.2%) | 42.0–62.2% |
| top-1 agreement | 10/15 (66.7%) | 41.7–84.8% |

Top-1 agreement is computed over 15 of the 16 samples carrying a first-pick label. In the sixteenth, the reviewer’s first pick was refused by the safety gate (`violence:murder` on an event title) and never reached the ranker. This exclusion illustrates the gate’s over-refusal costing a usable signal; the reported agreement is conditional on the first pick reaching the ranker.

Precision@3 is bounded by the pool. With 21 usable signals across 30 samples and three slots per sample, no ranker could exceed 23.3%. Reaching 20.0% means the ranker recovered 85.7% of what was there to find, and raised the density of usable signals 2.2× over the 9.1% base rate (1.5× on the lenient measure). The exact achievable precision@3 ceiling depends on how usable signals are distributed across samples: sum(min(3, usable signals per sample)) / 90. The reported 23.3% is an upper bound, not a verified achievable ceiling. These results use fixed top-three ranks; production selection additionally applies a score threshold, so its precision and recall require separate measurement.

Three limits on this figure. It is measured over the 290-row review subset, not the 40-candidate pool the product builds at request time, so ranks are relative to that subset. Ranks are by model score and do not apply the shipped score floor of 5, so the product would select a subset of these. And it measures the current ranker prompt, which was revised after the recall defect described below, not the prompt that produced the review set.

**Safety gate.** The gate's error is concentrated in one category rather than spread across terms:

| Refusal category | Refused | Reviewer rated plausible or better |
|---|---|---|
| politics | 28 | 1 (3.6%) |
| death | 16 | 13 (81.2%) |
| violence | 9 | 4 (44.4%) |
| disaster | 4 | 2 (50.0%) |
| crime | 3 | 0 (0.0%) |

`tribute` was wrong 6 times out of 7, `memorial` 3 of 4, `war` 3 of 4, `dead` and `death` 2 of 2 each. Almost every false refusal is an event or performance title: *Dead Man's Cell Phone*, *Evil Dead The Musical*, *The Ultimate Elvis Tribute*, *The War And Treaty*, *Lone Star Murder Mystery & Dinner show*. **Removing the `death` category entirely would raise gate precision from 66.7% to 84.1% (37/44, CI 70.6–92.1%) at the cost of three correct refusals.** The `politics` and `crime` categories are accurate and should stay.

Fine-tuning ran for three epochs (153 steps, 14m24s, RTX A6000, bf16, LoRA rank 16). Validation loss was 1.9353, **1.8994**, 1.9225, so we kept the epoch-2 checkpoint. A fix mattered more than the hyperparameters: training prompts were rebuilt with the backend's own prompt builder, raising the median prompt from 145 to 529 tokens, because the earlier flat format taught the adapter to continue a string it never sees at inference.

**Baselines, stated plainly:** We have **no baseline comparison for generation**. The planned three-way run (base zero-shot, base with few-shot examples, adapter) on held-out brands has not happened, and validation loss does not show that the adapter writes better copy. The ranker figures above measure the review subset, not the production pool: the snapshot those labels came from no longer exists in MongoDB or on disk, so production-pool precision cannot be recovered. Because the 290 labels are model-proposed and human-reviewed with zero overrides, and the 50-row overlap set was generated but never labelled (0 of 50 rows carry a rating), they remain a development set with no agreement ceiling.

**Does the measured system match the shipped one?** Partly. The evaluation uses the application's safety gate and candidate-pool logic, but the ranker was scored on the saved 290-row review subset rather than a complete production pool. That subset includes 26 gate-passed trend candidates; none received the reviewer's highest usability rating. The reported ranks use the revised ranking prompt without the production score threshold, so they do not directly measure the signals the application would select at request time. Changes in source availability and refreshed data can also change the candidate mix. The trained adapter serves end to end as the project's primary model when its endpoint is configured, but it has not been compared with the hosted generation alternative.

**Where the system fails:**

- *Signal supply, not ranking, is the bottleneck — now measured.* Only 9.1% of gate-passed candidates were rated usable, which caps precision@3 at 23.3% over 90 slots. The ranker reached 20.0%, recovering 85.7% of the usable signals present. Improving the ranker cannot raise a number the pool does not contain.
- *A missing dependency caused a source-level extraction failure.* When `trendspyg` was unavailable, the extractor skipped Google Trends for each state and logged `No module named 'trendspyg'`. This is an ingestion failure, distinct from the review set's 0-of-26 usability result: the former concerns whether data was fetched, while the latter concerns whether fetched candidates were useful for the sampled campaigns. A pipeline run that continues after a source is skipped does not establish complete source coverage; per-source extraction status must also be checked.
- *The ranker's earlier prompt failed on recall, not precision.* On a request with a full 40-candidate pool and a working ranker, every candidate scored 0.0 for a direct-to-consumer skincare brand — including a `Cyber Monday` calendar signal on the eve of Cyber Monday. The prompt instructed strictness three times, gave no example of a good hook, and framed every candidate as "local" while tagging shopping holidays `[national]`. Revising it produced selections on the same brief. The measured recall of 85.7% above is of the revised prompt.
- *The safety gate's error is concentrated in the `death` category*, which is wrong 81% of the time, almost entirely on event and performance titles. Violent and political terms such as `murdered`, `ballots` and `voter` are missed in the other direction. The trend service containing the gate has no tests.
- *Hosted providers broke twice,* once for images (billing) and once for the ranker (`model_not_supported`), and a Hugging Face routing change broke the repository's default configuration for everyone.
- *Generated visuals* distorted a product (a shoe) and produced a wrong Black Friday date; we added year-aware date checks and separately rendered poster text, but fidelity is not guaranteed.
- *Self-serving the adapter* failed three times before working (a missing CUDA toolkit, a sampler that compiled on first use and killed the engine, and a LoRA path pointing at merged weights). A health check at temperature 0 passed against a server that failed on every real draft, because greedy decoding takes a different sampler path from every real request.


## 4. User evidence

Two participants, both University of Maryland students with no prior exposure to the product, used the running application to complete a campaign request while we observed. A recording of the session is available [here](https://drive.google.com/file/d/1O1eYY_2NqgOhM3TsbmDe4fAsekIIOrfg/view?usp=sharing). The findings below combine observed behavior and direct participant feedback rather than a structured protocol, and with two participants they indicate where to look rather than establish frequency.

### Finding 1: Users bypassed the format controls and expressed intent in natural language

Participants did not use the format selector (Caption, Notification, Meme, Email, Newsletter) or the attachment controls. They typed their request as a sentence, describing the output they wanted rather than selecting it.

- **Interpretation:** A chat input sets the expectation that intent is expressed in words. Controls that duplicate what the prompt can already express add decision cost without adding capability, and compete with the input rather than supporting it.
- **Recommendation:** Infer the format from the prompt and surface it as a confirmable chip the user can correct, rather than a choice they must make up front.
- **Severity:** Moderate. It does not block the task, but it adds friction at the first step.

### Finding 2: Users expected the product to send and publish on their behalf

Participants assumed the interface was connected to their email and social accounts, and that a generated draft could be sent or posted directly from the product. In fact the product produces drafts for the user to copy and send through their own tools.

- **Interpretation:** Format labels that name delivery channels imply delivery capability. The expectation gap appears at the end of the workflow, the point at which users judge whether the tool saved them work.
- **Recommendation:** Make the handoff explicit in the interface (for example, "Copy to send from your own tools"). Treat direct channel integration as a roadmap item rather than an implied capability.
- **Severity:** High. The expectation is formed early and discovered late.


### Finding 3: Users requested clearer access to past conversations

Users requested clearer access to chat history so they could find and revisit earlier prompts and drafts within a project. This finding reflects direct participant feedback rather than an observed failure to complete a navigation task.

- **Interpretation:** Saving conversations is useful only if users can easily find the earlier prompt and draft they want to revisit. A long chat thread and a separate History page may make that relationship less clear.
- **Recommendation:** Make project chat history easier to find and browse, with brief previews of earlier prompts and drafts and a clear way to return to the relevant conversation.
- **Severity:** Moderate. Difficulty finding earlier conversations can add friction when resuming work; its effect on task completion has not been measured.


## 5. Ethics and limitations

**Data rights:** The two training datasets are openly licensed (Apache 2.0 and CC0 per their dataset cards), and we recorded every source, its access method and key requirement in `data/README.md`. We did not complete a reuse-rights review of each signal source. The ESPN endpoint is undocumented, so there are no published terms to rely on, and the Reddit data comes from a third-party archive (Arctic Shift), not Reddit's own API, which required approval we did not have. News and events use free tiers. We excluded `marketing-instruct-8k` partly on quality grounds, and its card says some examples are synthetic and US-centric.

**Privacy:** The app stores account emails, bcrypt-hashed passwords, brand profiles and uploaded files in MongoDB. Test brands are fictional. Reddit post titles and public news headlines enter the signal pool unfiltered for personal data. Activity logs record metadata only (IDs, timings, counts), not prompts, emails or PDF text.

**Bias:** Both training corpora skew toward US English and a general marketing register. Reddit signals are keyed by a guessed subreddit per state, so local relevance is uncertain; roughly 40% of the signal pool is national content identical across all 50 states, which a user cannot see unless they read the scope labels. Weather represents the state capital only, and news is matched by state-name keyword, so ambiguous names such as "Georgia" can return the wrong place.

The safety gate is biased in both directions, over-refusing mourning and memorial language while missing some political and violent phrasing, and it refuses 26.1% of trends. We ran **no bias test** across states, regions or demographic groups, and our region picker still offers non-US regions the pipeline cannot ground, which a tester cannot tell from a broken feature.

**When the model is wrong:** Relevance scores are described as campaign relevance, not cultural fit, and supplied context is not presented as proof that a draft used it. Empty retrieval and ranker failure are reported, not hidden; a draft with no selected hooks sets a flag. Failures of the fine-tuned generator are shown to the user. On the hosted path, a failed provider falls through to the next one in the chain, and only a failure of all providers is shown. Generated images can alter products and logos, so review is required. Email sending is a stub. A fine-tuned adapter, if enabled, still needs human review before publication.

**Limitations and reproducibility:** Results cannot be generalised across time. The multi-state request still fails as a whole when one state fails. The self-hosted adapter depends on a cluster allocation and VPN and is a demonstration, not a deployment. Code, prompts, split seed and run configuration are version-controlled. Two issues remain open: `training/test_prepare_data.py` still errors because its fake tokenizer defines only `apply_chat_template` while `encode_example` now calls the tokenizer directly, leaving untested the masking logic that failed twice during the first GPU run; and `requirements-train.txt` still pins `transformers==4.57.1` while training ran on 5.x, with `train.py` made version-tolerant through a computed `warmup_steps` rather than the pin being updated.

**What we would do next:** run the three-way generation comparison on held-out brands and score the held-out test split; obtain a second reviewer's labels on the 50-row overlap set so the retrieval figures have an agreement ceiling; remove or narrow the `death` category in the safety gate and re-measure; schedule daily extraction so the signal store does not go stale between runs; and expand task-based user testing beyond the two observed participants.