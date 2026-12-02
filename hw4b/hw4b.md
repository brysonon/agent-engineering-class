# HW4b Report

## How I completed the required tasks

I spent my three hours evaluating and improving the relevance of my scripture study search project. I built an offline JEV evaluator with 12 realistic study prompts covering scriptures, General Conference talks, and BYU devotionals. It sends the passages returned by the existing hybrid search to JEV, which classifies each passage as directly relevant, supporting, or irrelevant.

I then moved the same relevance logic into the live Streamlit app. The app now retrieves a larger candidate pool, removes results JEV considers irrelevant, and reranks the useful passages inside each source section. The sidebar includes an option to turn JEV checking on or off, and the app displays each result's relevance label and confidence.

## Additional exploration

The full offline test evaluated 101 passages. Overall, 81.2% were directly relevant or supporting, and 91.2% of the top-ranked results were useful. General Conference results were 100% useful, BYU results were 95.8% useful, and scripture results were 67.3% useful. Median JEV evaluation time was 0.11 seconds per prompt.

I also added performance measurements for the first library load, query interpretation, hybrid search, JEV relevance checking, and total request time. A live test about Christlike love returned five directly relevant scriptures, two directly relevant conference talks, and two directly relevant BYU devotionals.

## Obstacles I encountered

The evaluation showed that scripture retrieval is weaker than talk retrieval, especially when a broad topic is rewritten into a longer semantic query. For example, the interpreted premortality query missed a highly relevant verse that the original shorter query found. This showed that query interpretation can sometimes reduce retrieval quality even when the rewritten query sounds reasonable.

Adding an external model to live search also creates a possible failure point. I added fallback behavior so the app still displays its normal hybrid rankings if JEV or its API key is unavailable. JEV only judges passages already retrieved from the local library, so it cannot invent a source or replace the stored quote and link.

## What I learned

I learned that retrieval quality should be measured with varied, realistic prompts instead of only checking a few successful examples. I also learned that a second-stage relevance model can catch passages that match keywords but discuss a different idea. Separating retrieval from relevance judgment made it easier to identify whether a problem came from the query interpreter, the vector search, or the final ranking.

## Why this matters in the context of agent engineering

Agent systems need evaluation, observability, and graceful failure handling in addition to a working interface. The offline evaluator gives me repeatable evidence about changes to the retrieval pipeline, while the live JEV reranker improves results without allowing the model to generate unsupported sources. The performance panel also makes the time cost of each stage visible.

## How many hours I spent

I spent 3 hours on HW4b.
