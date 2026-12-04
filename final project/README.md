# Semantic Search Across Church and BYU Texts

This project evaluates semantic retrieval for personal gospel study across three source types: the standard works, the general conference archive from 1971 through October 2026, and the published BYU devotional archive. It is intentionally a search system rather than a free-form answer generator. The goal is to return relevant passages, similarity scores, and source links so the user can inspect the evidence directly.

## Highlights

- Searches **41,995 scripture verses**, **4,305 general conference talks**, and **1,624 BYU devotionals**
- Uses one embedding model and a shared indexing pipeline across all corpora
- Compares **vector**, **keyword**, and **hybrid** retrieval on a labeled question set
- Returns source-aware results with canonical links back to the original text

## Data included in this version

- **Scriptures:** 41,995 verses from all five standard works. The project reuses the `hw2d/cache-verse` embeddings and text already created for class, so these verses do not need to be embedded again.
- **General conference:** 112 conferences from **April 1971 through October 2026**, downloaded into `conference_talks/` and listed in `conferences.json`. The importer validates talk order against the official conference pages, keeps one-line summaries when available, and now handles edge cases like video-only pages and duplicate talk titles across years.
- **BYU Speeches:** 1,624 published devotional transcripts discovered from 2,055 pages in the complete BYU Speeches devotional archive on November 30, 2026. The remaining 431 pages had no published transcript. `import_byu.py` snapshots discovered URLs in `byu_devotional_urls.json`, caches available transcripts in `byu_speeches/`, records unavailable pages in `byu_devotionals.json`, and supports resumable reruns.

Talks and speeches are split into overlapping passages of about 180 words. All three sources use OpenAI `text-embedding-3-small`, and search compares normalized vectors with cosine similarity. The generated indexes stay in `data/`, which Git ignores.

## Run locally

From `CS 301R/final project` in PowerShell:

```powershell
..\.venv\Scripts\python.exe -m pip install -r requirements.txt
..\.venv\Scripts\python.exe import_conferences.py --skip-existing
..\.venv\Scripts\python.exe import_byu.py
..\.venv\Scripts\python.exe build_index.py
..\.venv\Scripts\python.exe search.py "God knew me before I was born"
..\.venv\Scripts\python.exe search.py "God knew me before I was born" --per-source --limit 2
..\.venv\Scripts\python.exe search.py "grace helps us change" --source byu
..\.venv\Scripts\python.exe search.py "temple covenants" --source conference --limit 10
..\.venv\Scripts\python.exe search.py --stats
..\.venv\Scripts\python.exe evaluate.py
..\.venv\Scripts\python.exe evaluate.py --gold-source conference --show-misses 8
..\.venv\Scripts\python.exe evaluate.py --json
..\.venv\Scripts\python.exe evaluate_jev.py --question-limit 3
..\.venv\Scripts\python.exe -m streamlit run app.py
```

The Streamlit app provides the first interactive version of the project. Its sidebar offers Hybrid, Keyword, and Semantic search modes. Hybrid combines semantic and keyword rankings, Keyword searches exact terms without an embedding call, and Semantic searches by meaning without building the keyword index. A separate toggle controls whether a small language model first turns each conversational request into a focused retrieval query, using recent session context for follow-ups. The interpreter disables reasoning for this simple rewrite task and retries without conversation context if a response is incomplete; if both attempts fail, search continues with the original request. Turning it off allows focused phrases to go directly to retrieval. By default, the app retrieves a larger candidate pool and asks Jev to classify each passage as directly relevant, supporting, or irrelevant. Jev removes irrelevant matches and reranks useful passages within each selected source; if the service is unavailable, the app falls back to the selected search mode's normal ranking. The sidebar can also turn this check off. The app displays the query, source checkboxes, adjustable per-source result counts, separate result sections, clickable source links, Jev judgments, and per-request performance metrics. Result counts default to five scriptures, two General Conference passages, and two BYU devotional passages. The existing local indexes are loaded once and cached while the app is running.

The OpenAI key is read from the course root `.env` as `OPENAI_API_KEY`, and live relevance checking reads `TYPESAFE_API_KEY` from the same file. Building the conference and BYU indexes makes embedding API calls; each search embeds only the query. The existing scripture index was built with the same model. By default, results rank together across sources. Use `--per-source` to see the strongest matches from each collection, or `--json` for structured results.

## Evaluation

`evaluate.py` measures retrieval quality on a gold question set stored in `eval_questions_church.json`. The evaluator reports `hit@k` and `MRR`, comparing four retrieval views:

- `vector`: the default cross-source semantic search behavior
- `vector-per-source`: semantic search restricted to the gold source
- `keyword`: a BM25-style lexical baseline over the same indexed passages
- `hybrid`: a simple reciprocal-rank fusion of vector and keyword results

`evaluate_jev.py` runs realistic study prompts through the same retrieval and Jev classification logic used by the live app. It reports useful-result rate, top-result usefulness, a mean 0–2 relevance score, confidence probabilities, and Jev latency. Results are written to `data/jev_relevance_results.json`.

Useful options:

- `--gold-source scripture` or `--gold-source conference` to score one subset
- `--tag faith` or other repeated `--tag` filters to focus on a topic
- `--show-misses 10` to print hard failures for manual review
- `--question-limit 5` for a quick smoke test while iterating

To refresh BYU devotionals, run `import_byu.py`; cached transcripts and the URL snapshot are reused automatically. Use `--refresh-discovery` to check for newly listed devotionals and `--refresh` to force transcript downloads. Then run `build_index.py --source byu`. To refresh conference data, run `import_conferences.py --skip-existing` for the full archive or pass `--start-year` and `--end-year` for a smaller range, then run `build_index.py --source conference`. Folder paths in both manifests are relative to the manifest file.

The project keeps the scope at retrieval so results remain inspectable and grounded in the linked source text.
