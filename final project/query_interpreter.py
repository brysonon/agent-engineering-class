"""Turn conversational study requests into focused retrieval queries."""

from openai import OpenAI, OpenAIError

from settings import QUERY_MODEL


INSTRUCTIONS = """You rewrite a user's gospel-study request into one focused search query for a library of scripture verses, General Conference paragraphs, and BYU devotional paragraphs.

Return only the search query. Do not answer the user and do not add labels, commentary, or quotation marks.

Rules:
- Remove conversational request framing when it is only an instruction, such as asking the app to find or show something.
- Preserve any word that is itself the subject of study. For example, "What do the scriptures teach about the word find?" must retain "find."
- Preserve scripture references, pasted scripture text, names, doctrines, quoted phrases, and meaningful constraints.
- Expand the central idea with a few close religious concepts or synonyms when that helps semantic retrieval.
- Source filters are handled separately. Do not add collection names or document types such as scriptures, verses, General Conference, BYU, devotionals, paragraphs, talks, or sources unless one of those words is itself the subject of study.
- Do not add unrelated doctrines or assume a conclusion the user did not express.
- Use prior context only when the current message is a follow-up. A new self-contained request should stand alone.
- Keep the query concise, usually one sentence or a short phrase.

Examples:
- "Can you find me verses about love?" becomes "Christlike love, charity, loving God, and loving others."
- "What do the scriptures teach about the word find?" becomes "The scriptural meaning and use of the word find."
"""
MAX_OUTPUT_TOKENS = 300


def recent_context(history: list[dict], limit: int = 3) -> str:
    turns = []
    for turn in history[-limit:]:
        references = [
            hit["reference"]
            for source_hits in turn.get("results", {}).values()
            for hit in source_hits[:2]
        ]
        lines = [
            f"User request: {turn['prompt']}",
            f"Interpreted search: {turn['search_query']}",
        ]
        if references:
            lines.append(f"Leading results: {', '.join(references)}")
        turns.append("\n".join(lines))
    return "\n\n".join(turns)


def request_interpretation(client: OpenAI, input_text: str) -> str:
    try:
        response = client.responses.create(
            model=QUERY_MODEL,
            instructions=INSTRUCTIONS,
            input=input_text,
            reasoning={"effort": "none"},
            max_output_tokens=MAX_OUTPUT_TOKENS,
        )
    except OpenAIError as error:
        print(f"Query interpreter request failed: {error}")
        return ""
    query = response.output_text.strip()
    return query if response.status == "completed" else ""


def interpret_query(prompt: str, history: list[dict]) -> str:
    client = OpenAI()
    current_request = f"Current user request: {prompt}"
    context = recent_context(history)
    contextual_input = f"Recent conversation:\n{context}\n\n{current_request}" if context else current_request

    query = request_interpretation(client, contextual_input)
    if query:
        return query

    if context:
        query = request_interpretation(client, current_request)
        if query:
            return query

    return prompt
