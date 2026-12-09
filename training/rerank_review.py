"""
Score the already-labelled review set with the live ranker, so precision@3,
recall of usable signals and top-1 agreement can be computed.

    python training/rerank_review.py                      # writes training/out/review-02
    python training/score_retrieval_review.py training/out/review-02

Why this exists: training/out/review-01/model.jsonl was generated without a
reachable provider -- every row carries rank_method "fallback:no-llm" and no
model_rank, so the human labels have nothing to be scored against. The
2026-10-20 snapshot those rows came from no longer exists in Mongo or on disk,
so the pool cannot be rebuilt.

What this measures, and what it does not: the ranker scores the SAME items the
reviewer scored -- the sampled subset -- not the 40-candidate pool production
builds. Ranks are therefore relative to that subset. Report it as "precision@3
over the 290-row review subset", never as production precision@3.

Brand fields beyond name and industry are not in review.csv, so the ranker sees
the same brand context the reviewer saw and no more. That is the point: it keeps
the comparison symmetric.
"""

import argparse
import csv
import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "src" / "backend"


def pool_row(row):
    """Map a review.csv row onto the shape build_ranking_prompt expects."""
    geo = (row.get("geo") or "").lower()
    return {
        "source": row["source"],
        "text": row["signal_text"],
        "context": row.get("signal_context") or "",
        "is_national": "national" in geo,
        "geo_confidence": "guessed" if "guess" in geo else "exact",
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--source", type=Path, default=ROOT / "training" / "out" / "review-01")
    parser.add_argument("--output", type=Path, default=ROOT / "training" / "out" / "review-02")
    parser.add_argument("--temperature", type=float, default=0.0,
                        help="0 for a reproducible measurement")
    parser.add_argument("--max-tokens", type=int, default=2000)
    args = parser.parse_args()

    sys.path.insert(0, str(BACKEND))
    from dotenv import load_dotenv
    load_dotenv(BACKEND / ".env")
    import llm
    from services import ranker_service

    if not llm.is_configured() and not llm.chain_enabled():
        raise SystemExit(
            "No provider configured. Set LLM_BASE_URL / LLM_MODEL / LLM_API_KEY in\n"
            "src/backend/.env (all three together), or LLM_PROVIDER_CHAIN=true with a\n"
            "GROQ_API_KEY, then run `python src/backend/check_llm.py` to confirm.")

    rows = list(csv.DictReader(open(args.source / "review.csv", encoding="utf-8-sig")))
    old = {}
    for line in open(args.source / "model.jsonl"):
        if line.strip():
            entry = json.loads(line)
            old[entry["row_id"]] = entry

    samples = {}
    for row in rows:
        samples.setdefault(row["sample_id"], []).append(row)

    ranked, failures = {}, []
    for number, (sample_id, group) in enumerate(sorted(samples.items()), start=1):
        passed = [r for r in group if r["gate"] == "passed"]
        if not passed:
            continue
        company = {"name": passed[0].get("brand"), "industry": passed[0].get("industry")}
        prompt = ranker_service.build_ranking_prompt(
            passed[0].get("brief", ""), company, passed[0].get("state", ""),
            [pool_row(r) for r in passed])
        try:
            raw = llm.call_llm(prompt, system=ranker_service.RANKER_SYSTEM,
                               temperature=args.temperature, max_tokens=args.max_tokens)
            assessments = ranker_service.parse_assessments(raw, [pool_row(r) for r in passed])
        except Exception as exc:                      # provider or parse failure
            failures.append((sample_id, f"{type(exc).__name__}: {exc}"))
            print(f"[{number}/{len(samples)}] {sample_id}: FAILED -- {type(exc).__name__}", flush=True)
            continue

        scored = [(a["score"], i) for i, a in enumerate(assessments) if a["score"] is not None]
        scored.sort(key=lambda pair: -pair[0])
        for rank, (score, index) in enumerate(scored, start=1):
            ranked[passed[index]["row_id"]] = {"model_rank": rank, "score": score,
                                               "why": assessments[index].get("why", "")}
        print(f"[{number}/{len(samples)}] {sample_id}: {len(scored)}/{len(passed)} assessed, "
              f"top score {scored[0][0] if scored else 'n/a'}", flush=True)

    args.output.mkdir(parents=True, exist_ok=True)
    shutil.copy(args.source / "review.csv", args.output / "review.csv")
    if (args.source / "overlap.csv").exists():
        shutil.copy(args.source / "overlap.csv", args.output / "overlap.csv")

    with open(args.output / "model.jsonl", "w") as handle:
        for row in rows:
            entry = dict(old.get(row["row_id"], {}))
            entry.update({"row_id": row["row_id"], "sample_id": row["sample_id"],
                          "gate": row["gate"], "stale_days": entry.get("stale_days", 0)})
            hit = ranked.get(row["row_id"])
            if hit:
                entry.update({"model_rank": hit["model_rank"], "model_score": hit["score"],
                              "model_why": hit["why"], "rank_method": "llm"})
            else:
                entry["model_rank"] = None
                entry["rank_method"] = "llm" if row["gate"] == "passed" else entry.get("rank_method", "gate-refused")
            handle.write(json.dumps(entry) + "\n")

    print(f"\nwrote {args.output}/model.jsonl -- {len(ranked)} of "
          f"{sum(1 for r in rows if r['gate'] == 'passed')} gate-passed rows ranked")
    if failures:
        print(f"{len(failures)} samples failed; their rows carry no rank:")
        for sample_id, why in failures[:5]:
            print(f"  {sample_id}: {why}")
    print(f"\nNext: python training/score_retrieval_review.py {args.output}")


if __name__ == "__main__":
    main()