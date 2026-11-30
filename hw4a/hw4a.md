# HW4a Report

## How I completed the required tasks

I spent my three hours expanding my scripture study search project. I replaced the manual list of four BYU speeches with an importer that discovers the complete BYU devotional archive, downloads and caches published transcripts, records unavailable pages, and supports resumable updates.

The importer discovered 2,055 devotional pages. Of those, 1,624 had published transcripts and 431 did not. I divided the available transcripts into 46,456 overlapping passages and embedded them with `text-embedding-3-small`. The app can now search these devotionals alongside 41,995 scripture verses and 4,305 General Conference talks.

## Additional exploration

I tested the expanded library with hybrid semantic and keyword searches. A search about finding peace and trusting God returned relevant devotionals such as “Finding Peace Amidst Uncertainty,” “Peace and Rest—Even Now,” and “Comfort in Christ.” I also made the importer save a URL snapshot and individual transcript files so future updates do not require downloading the entire archive again.

## Obstacles I encountered

The BYU archive loads only six speeches at a time through a background endpoint. While discovering all 343 archive pages, the website closed a long-running connection. I added retries and session renewal so temporary network failures would not restart the process. I also stopped the running app before replacing its memory-mapped BYU index, then restarted it after verification.

## What I learned

I learned that expanding a retrieval system involves more than downloading text. A reliable data pipeline needs discovery, validation, caching, retries, progress reporting, unavailable-source handling, and atomic index updates. I also learned that a resumable importer is important when processing thousands of web pages.

## Why this matters in the context of agent engineering

An agent can only retrieve evidence that exists in its indexed knowledge base. Improving corpus coverage directly improves the usefulness of the agent, while careful source tracking and failure handling keep its results grounded and reproducible.

## How many hours I spent

I spent 3 hours on HW4a.
