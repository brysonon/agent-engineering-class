"""Evaluate retrieved passages with Jev relevance classifications."""

from __future__ import annotations

import argparse
import json
import statistics
import sys
from pathlib import Path

from jev_relevance import JEV_MODEL, LABELS, LABEL_SCORE, judge_candidates
from query_interpreter import interpret_query
from search import (
    SOURCES,
    build_lexical_index,
    embed_query,
    hybrid_hits,
    keyword_hits,
    load_indexes,
    vector_hits,
)
from settings import DATA_DIR, PROJECT_DIR


DEFAULT_PROMPTS = PROJECT_DIR / "jev_eval_prompts.json"
DEFAULT_OUTPUT = DATA_DIR / "jev_relevance_results.json"
DEFAULT_LIMITS = {"scripture": 5, "conference": 2, "byu": 2}


def load_prompts(path: Path, limit: int | None) -> list[dict]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    prompts = payload.get("prompts", [])
    if not prompts:
        raise ValueError(f"No prompts found in {path}")
    seen = set()
    for prompt in prompts:
        if prompt["id"] in seen:
            raise ValueError(f"Duplicate prompt id: {prompt['id']}")
        seen.add(prompt["id"])
        if not prompt.get("question", "").strip():
            raise ValueError(f"Prompt {prompt['id']} has no question")
        sources = prompt.get("sources", [])
        if not sources or any(source not in SOURCES for source in sources):
            raise ValueError(f"Prompt {prompt['id']} has invalid sources: {sources}")
    return prompts[:limit] if limit else prompts


def retrieve(query: str, indexes: dict, lexical_index: dict, sources: tuple[str, ...], mode: str) -> dict:
    query_vector = embed_query(query) if mode in {"vector", "hybrid"} else None
    results = {}
    for source in sources:
        limit = DEFAULT_LIMITS[source]
        ranking_limit = max(50, limit * 10)
        vector_ranked = vector_hits(query_vector, indexes, source, ranking_limit) if query_vector is not None else []
        keyword_ranked = keyword_hits(query, lexical_index, source, ranking_limit) if mode in {"keyword", "hybrid"} else []
        if mode == "vector":
            hits = vector_ranked[:limit]
        elif mode == "keyword":
            hits = keyword_ranked[:limit]
        else:
            hits = hybrid_hits(vector_ranked, keyword_ranked, limit)
        results[source] = hits
    return results


def flatten_results(results: dict, sources: tuple[str, ...]) -> list[dict]:
    candidates = []
    for source in sources:
        for rank, hit in enumerate(results[source], 1):
            candidates.append({**hit, "source_rank": rank})
    return candidates


def evaluate_prompt(prompt: dict, indexes: dict, lexical_index: dict, mode: str, model: str, raw_query: bool) -> dict:
    original_query = prompt["question"]
    interpreted_query = original_query if raw_query else interpret_query(original_query, [])
    sources = tuple(prompt["sources"])
    results = retrieve(interpreted_query, indexes, lexical_index, sources, mode)
    candidates = flatten_results(results, sources)
    judged, seconds, usage = judge_candidates(original_query, interpreted_query, candidates, model)
    return {
        "id": prompt["id"],
        "question": original_query,
        "interpreted_query": interpreted_query,
        "sources": list(sources),
        "mode": mode,
        "jev_seconds": seconds,
        "jev_usage": usage,
        "results": judged,
    }


def print_prompt(result: dict) -> None:
    print(f"\n[{result['id']}] {result['question']}")
    if result["interpreted_query"] != result["question"]:
        print(f"  interpreted: {result['interpreted_query']}")
    for hit in result["results"]:
        confidence = hit["jev_confidence"]
        confidence_text = f"{confidence:.2f}" if confidence is not None else "n/a"
        print(
            f"  {hit['source']:10} #{hit['source_rank']} {hit['jev_label']:17} "
            f"conf={confidence_text}  {hit['reference']}"
        )
    print(f"  Jev time: {result['jev_seconds']:.2f}s")


def summarize(results: list[dict]) -> dict:
    rows = [hit for result in results for hit in result["results"]]
    counts = {label: sum(hit["jev_label"] == label for hit in rows) for label in LABELS}
    useful = counts["directly_relevant"] + counts["supporting"]
    top_rows = [hit for hit in rows if hit["source_rank"] == 1]
    top_useful = sum(hit["jev_label"] != "irrelevant" for hit in top_rows)
    summary = {
        "prompts": len(results),
        "results": len(rows),
        "labels": counts,
        "useful_rate": useful / len(rows) if rows else 0.0,
        "top1_useful_rate": top_useful / len(top_rows) if top_rows else 0.0,
        "mean_relevance_score": statistics.mean(LABEL_SCORE[hit["jev_label"]] for hit in rows) if rows else 0.0,
        "median_jev_seconds": statistics.median(result["jev_seconds"] for result in results),
    }
    print("\n===== Jev relevance summary =====")
    print(f"  prompts: {summary['prompts']}")
    print(f"  judged results: {summary['results']}")
    for label, count in counts.items():
        print(f"  {label:17}: {count:3} ({count / len(rows):.1%})")
    print(f"  useful result rate: {summary['useful_rate']:.1%}")
    print(f"  top-1 useful rate: {summary['top1_useful_rate']:.1%}")
    print(f"  mean relevance score (0-2): {summary['mean_relevance_score']:.3f}")
    print(f"  median Jev time per prompt: {summary['median_jev_seconds']:.2f}s")
    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prompts", type=Path, default=DEFAULT_PROMPTS)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--mode", choices=["vector", "keyword", "hybrid"], default="hybrid")
    parser.add_argument("--model", default=JEV_MODEL)
    parser.add_argument("--question-limit", type=int)
    parser.add_argument("--raw-query", action="store_true", help="skip the model-based query interpreter")
    args = parser.parse_args()
    if args.question_limit is not None and args.question_limit < 1:
        parser.error("--question-limit must be at least 1")

    prompts = load_prompts(args.prompts, args.question_limit)
    selected_sources = tuple(source for source in SOURCES if any(source in prompt["sources"] for prompt in prompts))
    print(f"Loading indexes for: {', '.join(selected_sources)}", flush=True)
    indexes = load_indexes(selected_sources)
    lexical_index = build_lexical_index(indexes)

    results = []
    for prompt in prompts:
        result = evaluate_prompt(prompt, indexes, lexical_index, args.mode, args.model, args.raw_query)
        results.append(result)
        print_prompt(result)
    summary = summarize(results)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(
        json.dumps({"model": args.model, "mode": args.mode, "summary": summary, "prompts": results}, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(f"\nWrote {args.out}")
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())
