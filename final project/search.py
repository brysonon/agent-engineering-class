"""Semantic search across scriptures, general conference, and BYU Speeches."""

import argparse
import json
import math
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
from openai import OpenAI

from settings import COURSE_DIR, DATA_DIR, MODEL


SCRIPTURE_CACHE = COURSE_DIR / "hw2d" / "cache-verse"
SOURCES = ("scripture", "conference", "byu")
SOURCE_LABELS = {
    "scripture": "Scriptures",
    "conference": "General Conference",
    "byu": "BYU Devotionals",
}
KEYWORD_K1 = 1.5
KEYWORD_B = 0.75
RRF_K = 60
TOKEN_RE = re.compile(r"[a-z0-9]+(?:'[a-z0-9]+)?")
STOPWORDS = {
    "a", "about", "all", "am", "an", "and", "are", "as", "at", "be", "because",
    "can", "conference", "does", "for", "from", "general", "he", "her", "his", "how",
    "i", "in", "into", "is", "it", "its", "me", "of", "on", "or", "our", "scripture",
    "scriptures", "should", "so", "talk", "that", "the", "their", "them", "they", "this",
    "through", "to", "us", "verse", "what", "when", "which", "who", "with", "you", "your",
}
VOLUME_SLUGS = {
    "old_testament": "ot",
    "new_testament": "nt",
    "book_of_mormon": "bofm",
    "doctrine_and_covenants": "dc-testament",
    "pearl_of_great_price": "pgp",
}
BOOK_SLUGS = {
    "Abraham": "abr", "Moses": "moses", "JS-History": "js-h",
    "JS-Matthew": "js-m", "Articles of Faith": "a-of-f",
    "D&C": "dc", "Alma": "alma", "Ether": "ether",
    "Helaman": "hel", "Mormon": "morm", "Moroni": "moro",
    "Mosiah": "mosiah", "Jacob": "jacob", "Enos": "enos",
    "Jarom": "jarom", "Omni": "omni", "1 Nephi": "1-ne",
    "2 Nephi": "2-ne", "3 Nephi": "3-ne", "4 Nephi": "4-ne",
    "Words of Mormon": "w-of-m", "Jeremiah": "jer", "Job": "job",
    "Isaiah": "isa", "Genesis": "gen", "Psalms": "ps",
    "Proverbs": "prov", "Ecclesiastes": "eccl", "Matthew": "matt",
    "Mark": "mark", "Luke": "luke", "John": "john",
    "Acts": "acts", "Romans": "rom", "Ephesians": "eph",
    "Hebrews": "heb", "Revelation": "rev", "1 Corinthians": "1-cor",
    "2 Corinthians": "2-cor", "1 Peter": "1-pet",
    "2 Peter": "2-pet", "1 Timothy": "1-tim",
    "2 Timothy": "2-tim",
}


def scripture_url(record: dict) -> str:
    reference = record["ref"]
    book, location = reference.rsplit(" ", 1)
    chapter, verse = location.split(":", 1)
    volume = VOLUME_SLUGS[record["volume"]]
    slug = BOOK_SLUGS.get(book, re.sub(r"[^a-z0-9]+", "-", book.lower()).strip("-"))
    return f"https://www.churchofjesuschrist.org/study/scriptures/{volume}/{slug}/{chapter}?lang=eng#p{verse}"


def tokenize(text: str) -> list[str]:
    return [token for token in TOKEN_RE.findall(text.lower()) if token not in STOPWORDS]


def record_hit(source: str, record: dict, score: float) -> dict:
    return {
        "source": source,
        "score": float(score),
        "reference": record["ref"] if source == "scripture" else record["title"],
        "speaker": record.get("speaker", ""),
        "date": record.get("date", ""),
        "url": scripture_url(record) if source == "scripture" else record["url"],
        "text": record["text"],
        "document_id": record["ref"] if source == "scripture" else record["document_id"],
    }


def lexical_text(source: str, record: dict) -> str:
    if source == "scripture":
        return f"{record['ref']}\n{record['text']}"
    return "\n".join(
        part
        for part in [record["title"], record.get("speaker", ""), record.get("summary", ""), record["text"]]
        if part
    )


def load_index(source: str, scripture_cache: Path) -> tuple[np.ndarray, list[dict]]:
    stem = scripture_cache if source == "scripture" else DATA_DIR / source
    vector_path = stem.with_suffix(".npy")
    metadata_path = stem.with_suffix(".json")
    if not vector_path.exists() or not metadata_path.exists():
        if source == "scripture":
            raise FileNotFoundError(f"Missing scripture cache at {stem}; see README.md")
        raise FileNotFoundError(f"Missing {source} index; run build_index.py first")

    vectors = np.load(vector_path, mmap_mode="r")
    metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
    if source == "scripture":
        records = metadata
    else:
        if metadata["model"] != MODEL:
            raise ValueError(f"{source} index uses {metadata['model']}; rebuild it with {MODEL}")
        records = metadata["records"]
    if vectors.ndim != 2 or vectors.shape[0] != len(records):
        raise ValueError(f"{source} index has mismatched vectors and records; rebuild it")
    return vectors, records


def load_indexes(selected_sources: tuple[str, ...] = SOURCES, scripture_cache: Path = SCRIPTURE_CACHE) -> dict:
    return {source: load_index(source, scripture_cache) for source in selected_sources}


def build_lexical_index(indexes: dict) -> dict:
    documents = []
    postings = defaultdict(list)
    lengths = []
    for source, (_, records) in indexes.items():
        for record in records:
            document = record_hit(source, record, 0.0)
            counts = Counter(tokenize(lexical_text(source, record)))
            document_index = len(documents)
            documents.append(document)
            lengths.append(sum(counts.values()))
            for term, frequency in counts.items():
                postings[term].append((document_index, frequency))

    total_documents = len(documents)
    if not total_documents:
        raise ValueError("Cannot build a lexical index without documents")
    return {
        "documents": documents,
        "postings": postings,
        "lengths": np.asarray(lengths, dtype=np.float32),
        "average_length": float(sum(lengths) / total_documents),
        "idf": {
            term: math.log(1 + (total_documents - len(entries) + 0.5) / (len(entries) + 0.5))
            for term, entries in postings.items()
        },
    }


def embed_query(query: str) -> np.ndarray:
    embedding = OpenAI().embeddings.create(model=MODEL, input=[query]).data[0].embedding
    query_vector = np.asarray(embedding, dtype=np.float32)
    query_vector /= np.linalg.norm(query_vector)
    return query_vector


def dedupe_hits(candidates: list[dict], limit: int) -> list[dict]:
    hits = []
    seen = set()
    for hit in sorted(candidates, key=lambda item: item["score"], reverse=True):
        key = (hit["source"], hit["document_id"])
        if key in seen:
            continue
        hits.append(hit)
        seen.add(key)
        if len(hits) >= limit:
            break
    return hits


def vector_hits(query_vector: np.ndarray, indexes: dict, source: str, limit: int) -> list[dict]:
    vectors, records = indexes[source]
    if vectors.shape[1] != len(query_vector):
        raise ValueError(f"{source} index has a different embedding dimension")
    scores = vectors @ query_vector
    count = min(len(records), max(100, limit * 30))
    top = np.argpartition(-scores, count - 1)[:count]
    candidates = [record_hit(source, records[int(index)], scores[index]) for index in top]
    return dedupe_hits(candidates, limit)


def keyword_hits(query: str, lexical_index: dict, source: str, limit: int) -> list[dict]:
    query_terms = Counter(tokenize(query))
    if not query_terms:
        return []
    scores = defaultdict(float)
    for term, query_frequency in query_terms.items():
        for document_index, term_frequency in lexical_index["postings"].get(term, []):
            document = lexical_index["documents"][document_index]
            if document["source"] != source:
                continue
            document_length = lexical_index["lengths"][document_index]
            denominator = term_frequency + KEYWORD_K1 * (
                1 - KEYWORD_B + KEYWORD_B * document_length / lexical_index["average_length"]
            )
            scores[document_index] += (
                query_frequency
                * lexical_index["idf"][term]
                * term_frequency
                * (KEYWORD_K1 + 1)
                / denominator
            )
    candidates = [
        {**lexical_index["documents"][document_index], "score": float(score)}
        for document_index, score in scores.items()
    ]
    return dedupe_hits(candidates, limit)


def hybrid_hits(vector_ranked: list[dict], keyword_ranked: list[dict], limit: int) -> list[dict]:
    scores = defaultdict(float)
    metadata = {}
    for ranked_hits in (vector_ranked, keyword_ranked):
        for rank, hit in enumerate(ranked_hits, 1):
            key = (hit["source"], hit["document_id"])
            scores[key] += 1 / (RRF_K + rank)
            metadata[key] = hit
    ordered = sorted(scores, key=scores.get, reverse=True)
    return [{**metadata[key], "score": float(scores[key])} for key in ordered[:limit]]


def match_note(query: str, hit: dict) -> str:
    query_terms = list(dict.fromkeys(tokenize(query)))
    hit_terms = set(tokenize(f"{hit['reference']} {hit['text']}"))
    shared = [term for term in query_terms if term in hit_terms][:3]
    if shared:
        return f"Shares key terms: {', '.join(shared)}."
    return "Related by meaning to your study question."


def hybrid_search_by_source(
    query: str,
    indexes: dict,
    lexical_index: dict,
    selected_sources: tuple[str, ...],
    limit: int | dict[str, int] = 5,
) -> dict[str, list[dict]]:
    return search_by_source(query, indexes, lexical_index, selected_sources, limit, "hybrid")


def search_by_source(
    query: str,
    indexes: dict,
    lexical_index: dict | None,
    selected_sources: tuple[str, ...],
    limit: int | dict[str, int] = 5,
    mode: str = "hybrid",
) -> dict[str, list[dict]]:
    if mode not in {"hybrid", "keyword", "semantic"}:
        raise ValueError(f"Unknown search mode: {mode}")
    if mode in {"hybrid", "keyword"} and lexical_index is None:
        raise ValueError(f"{mode.title()} search requires the keyword index")

    query_vector = embed_query(query) if mode in {"hybrid", "semantic"} else None
    results = {}
    for source in selected_sources:
        source_limit = limit[source] if isinstance(limit, dict) else limit
        ranking_limit = max(50, source_limit * 10)
        vector_ranked = (
            vector_hits(query_vector, indexes, source, ranking_limit)
            if query_vector is not None
            else []
        )
        keyword_ranked = (
            keyword_hits(query, lexical_index, source, ranking_limit)
            if lexical_index is not None and mode in {"hybrid", "keyword"}
            else []
        )
        if mode == "semantic":
            hits = vector_ranked[:source_limit]
        elif mode == "keyword":
            hits = keyword_ranked[:source_limit]
        else:
            hits = hybrid_hits(vector_ranked, keyword_ranked, source_limit)
        for hit in hits:
            hit["note"] = match_note(query, hit)
            hit.pop("document_id", None)
        results[source] = hits
    return results


def search(query: str, indexes: dict, limit: int, per_source: bool = False) -> list[dict]:
    query_vector = embed_query(query)
    candidates = []
    for source, (vectors, records) in indexes.items():
        if vectors.shape[1] != len(query_vector):
            raise ValueError(f"{source} index has a different embedding dimension")
        scores = vectors @ query_vector
        count = min(len(records), max(50, limit * 30))
        top = np.argpartition(-scores, count - 1)[:count]
        for index in top:
            candidates.append(record_hit(source, records[int(index)], scores[index]))

    hits = []
    seen = set()
    source_counts = {source: 0 for source in indexes}
    for hit in sorted(candidates, key=lambda item: item["score"], reverse=True):
        key = (hit["source"], hit["document_id"])
        if key in seen or (per_source and source_counts[hit["source"]] >= limit):
            continue
        hits.append(hit)
        seen.add(key)
        source_counts[hit["source"]] += 1
        if len(hits) >= limit * (len(indexes) if per_source else 1):
            break
    for hit in hits:
        del hit["document_id"]
    return hits


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("query", nargs="*")
    parser.add_argument("--source", choices=("all",) + SOURCES, default="all")
    parser.add_argument("--limit", type=int, default=5)
    parser.add_argument("--scripture-cache", type=Path, default=SCRIPTURE_CACHE)
    parser.add_argument("--stats", action="store_true")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--per-source", action="store_true", help="show --limit results from each source")
    args = parser.parse_args()
    if args.limit < 1:
        parser.error("--limit must be at least 1")
    if args.per_source and args.source != "all":
        parser.error("--per-source requires --source all")
    selected = SOURCES if args.source == "all" else (args.source,)
    indexes = {source: load_index(source, args.scripture_cache) for source in selected}
    if args.stats:
        for source, (_, records) in indexes.items():
            documents = len({record.get("document_id", record.get("ref")) for record in records})
            print(f"{source}: {documents} documents, {len(records)} searchable passages")
        return
    query = " ".join(args.query).strip()
    if not query:
        parser.error("provide a search query or use --stats")
    hits = search(query, indexes, args.limit, args.per_source)
    if args.json:
        print(json.dumps(hits, ensure_ascii=False, indent=2))
        return
    for rank, hit in enumerate(hits, 1):
        label = f"{hit['reference']} — {hit['speaker']}" if hit["speaker"] else hit["reference"]
        date = f" ({hit['date']})" if hit["date"] else ""
        excerpt = hit["text"].replace("\n", " ")[:360].strip()
        print(f"{rank}. [{hit['source']}] {label}{date}  cosine={hit['score']:.3f}")
        print(f"   {excerpt}{'…' if len(hit['text']) > 360 else ''}")
        print(f"   {hit['url']}\n")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
