# HW3e Report

## How I completed the required tasks

I spent my three hours building the first interface for my scripture study search project. I created a Streamlit chat app with checkboxes for scriptures, General Conference, and BYU devotionals. Results are separated by source, include clickable links and short match notes, and default to five scripture results, two conference results, and two BYU results. The result counts can also be changed in the sidebar.

I connected the interface to hybrid semantic and keyword retrieval and added conversation memory for follow-up searches. I also added a `gpt-5.6-luna` query interpreter that turns conversational requests into focused search queries before retrieval.

## Additional exploration

I tested the app with natural questions such as asking for verses about love. I compared the original query with the model-interpreted query and checked the resulting scripture rankings.

## Obstacles I encountered

The keyword search initially treated the instruction word "find" as a topic, causing irrelevant exact-word matches. I solved this with the model-based query interpreter without permanently removing words that might sometimes be meaningful. The interpreter also once returned an empty query because its hidden reasoning used the full output limit. I disabled reasoning for this simple task, increased the limit, and added retry and fallback behavior.

## What I learned

I learned that good retrieval depends on understanding the user's intent before searching. Semantic search alone does not prevent instruction words from affecting a hybrid keyword ranking. I also learned that model calls need graceful fallback behavior because valid requests can still produce incomplete responses.

## Why this matters in the context of agent engineering

An agent system is a pipeline, so each stage needs to pass useful information to the next stage. Query interpretation, retrieval, interface design, transparency, and error handling all affect whether the final results are useful and trustworthy.

## How many hours I spent

I spent 3 hours on HW3e.
