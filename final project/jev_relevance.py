"""Shared Jev relevance judging for offline evaluation and live search."""

from __future__ import annotations

import json
import os
from time import perf_counter
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


JEV_URL = "https://api.typesafe.ai/v1/systemone"
JEV_MODEL = "jev-latest"
LABELS = {
    "directly_relevant": (
        "Directly addresses the central study request, clearly answers it, or is the exact source requested. "
        "A reasonable user would consider this a strong search result."
    ),
    "supporting": (
        "Meaningfully relates to the request and provides useful context, but does not directly address the "
        "central idea or requires some inference from the user."
    ),
    "irrelevant": (
        "Does not meaningfully help with the request, addresses a different topic, or matches only because of "
        "incidental words."
    ),
}
LABEL_SCORE = {"directly_relevant": 2, "supporting": 1, "irrelevant": 0}


def candidate_state(original_query: str, interpreted_query: str, candidates: list[dict]) -> str:
    sections = [
        f"ORIGINAL USER REQUEST\n{original_query}",
        f"INTERPRETED RETRIEVAL QUERY\n{interpreted_query}",
    ]
    for index, candidate in enumerate(candidates, 1):
        metadata = " | ".join(
            part
            for part in [candidate["source"], candidate["reference"], candidate.get("speaker", ""), candidate.get("date", "")]
            if part
        )
        sections.append(f"CANDIDATE {index}\n{metadata}\n{candidate['text']}")
    return "\n\n".join(sections)


def call_jev(
    original_query: str,
    interpreted_query: str,
    candidates: list[dict],
    model: str = JEV_MODEL,
) -> tuple[dict, float, dict]:
    api_key = os.environ.get("TYPESAFE_API_KEY")
    if not api_key:
        raise RuntimeError("TYPESAFE_API_KEY is not set in the course .env file")
    if not candidates:
        return {}, 0.0, {}

    questions = {
        f"candidate_{index}": {
            "type": "choice",
            "instructions": (
                f"Classify CANDIDATE {index} only. Judge whether its passage is useful evidence for the "
                "original request, using the interpreted query only as clarification. Do not reward a result "
                "for sharing words when it discusses a different idea."
            ),
            "criteria": LABELS,
        }
        for index in range(1, len(candidates) + 1)
    }
    payload = {
        "model": model,
        "state": candidate_state(original_query, interpreted_query, candidates),
        "questions": questions,
    }
    request = Request(
        JEV_URL,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
        method="POST",
    )
    started = perf_counter()
    try:
        with urlopen(request, timeout=60) as response:
            result = json.load(response)
    except HTTPError as error:
        detail = error.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"Jev returned HTTP {error.code}: {detail}") from error
    except URLError as error:
        raise RuntimeError(f"Could not reach Jev: {error.reason}") from error
    return result.get("answers", result), perf_counter() - started, result.get("usage", {})


def judge_candidates(
    original_query: str,
    interpreted_query: str,
    candidates: list[dict],
    model: str = JEV_MODEL,
) -> tuple[list[dict], float, dict]:
    answers, seconds, usage = call_jev(original_query, interpreted_query, candidates, model)
    judged = []
    for index, candidate in enumerate(candidates, 1):
        answer = answers.get(f"candidate_{index}", {})
        label = answer.get("choice")
        probabilities = answer.get("probabilities") or {}
        if label not in LABEL_SCORE:
            raise ValueError(f"Jev returned an invalid label for candidate {index}: {label}")
        judged.append(
            {
                **candidate,
                "jev_label": label,
                "jev_confidence": probabilities.get(label),
                "jev_probabilities": probabilities,
            }
        )
    return judged, seconds, usage


def relevance_score(hit: dict) -> float:
    probabilities = hit.get("jev_probabilities") or {}
    return 2 * probabilities.get("directly_relevant", 0.0) + probabilities.get("supporting", 0.0)


def rerank_results(
    original_query: str,
    interpreted_query: str,
    results: dict[str, list[dict]],
    selected_sources: tuple[str, ...],
    result_limits: dict[str, int],
    model: str = JEV_MODEL,
) -> tuple[dict[str, list[dict]], float, dict]:
    candidates = []
    for source in selected_sources:
        for source_rank, hit in enumerate(results.get(source, []), 1):
            candidates.append({**hit, "source_rank": source_rank})

    judged, seconds, usage = judge_candidates(original_query, interpreted_query, candidates, model)
    reranked = {}
    for source in selected_sources:
        useful = [hit for hit in judged if hit["source"] == source and hit["jev_label"] != "irrelevant"]
        useful.sort(
            key=lambda hit: (
                LABEL_SCORE[hit["jev_label"]],
                relevance_score(hit),
                -hit["source_rank"],
            ),
            reverse=True,
        )
        reranked[source] = useful[: result_limits[source]]
    return reranked, seconds, usage
