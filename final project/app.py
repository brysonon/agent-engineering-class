"""Streamlit interface for the scripture study search project."""

import streamlit as st

from query_interpreter import interpret_query
from search import SOURCE_LABELS, SOURCES, build_lexical_index, hybrid_search_by_source, load_indexes


DEFAULT_RESULT_LIMITS = {
    "scripture": 5,
    "conference": 2,
    "byu": 2,
}


@st.cache_resource(show_spinner="Loading the study library...")
def study_library() -> tuple[dict, dict]:
    indexes = load_indexes()
    return indexes, build_lexical_index(indexes)


def render_results(results: dict[str, list[dict]], selected_sources: tuple[str, ...]) -> None:
    for source in selected_sources:
        st.subheader(SOURCE_LABELS[source])
        hits = results.get(source, [])
        if not hits:
            st.caption("No matching sources found in this collection.")
            continue
        for hit in hits:
            byline = " · ".join(part for part in [hit["speaker"], hit["date"]] if part)
            st.markdown(f"**[{hit['reference']}]({hit['url']})**")
            if byline:
                st.caption(byline)
            st.write(hit["text"])
            st.caption(hit["note"])
            st.divider()


st.set_page_config(page_title="Study Source Finder", page_icon="📖", layout="wide")
st.title("Study Source Finder")
st.caption("Find related scriptures, General Conference talks, and BYU devotionals.")

if "history" not in st.session_state:
    st.session_state.history = []

with st.sidebar:
    st.header("Search sources")
    selected = []
    result_limits = {}
    for source in SOURCES:
        source_column, count_column = st.columns([3, 1], vertical_alignment="center")
        is_selected = source_column.checkbox(SOURCE_LABELS[source], value=True, key=f"source_{source}")
        result_limits[source] = count_column.number_input(
            f"{SOURCE_LABELS[source]} results",
            min_value=1,
            max_value=10,
            value=DEFAULT_RESULT_LIMITS[source],
            key=f"limit_{source}",
            label_visibility="collapsed",
            disabled=not is_selected,
        )
        if is_selected:
            selected.append(source)
    selected_sources = tuple(selected)
    st.caption("Choose 1–10 results for each selected collection.")
    if st.button("Clear conversation", use_container_width=True):
        st.session_state.history = []
        st.rerun()

for turn in st.session_state.history:
    with st.chat_message("user"):
        st.write(turn["prompt"])
    with st.chat_message("assistant"):
        st.caption(f"Searched for: {turn['search_query']}")
        render_results(turn["results"], turn["selected_sources"])

prompt = st.chat_input("Ask about a topic, paste a verse, or describe what you are studying...")
if prompt:
    if not selected_sources:
        st.warning("Select at least one source collection before searching.")
        st.stop()
    with st.chat_message("user"):
        st.write(prompt)
    with st.chat_message("assistant"):
        try:
            with st.spinner("Understanding your study question..."):
                search_query = interpret_query(prompt, st.session_state.history)
            st.caption(f"Searching for: {search_query}")
            with st.spinner("Searching the library..."):
                indexes, lexical_index = study_library()
                largest_limit = max(result_limits[source] for source in selected_sources)
                results = hybrid_search_by_source(
                    search_query,
                    indexes,
                    lexical_index,
                    selected_sources,
                    largest_limit,
                )
                results = {
                    source: hits[: result_limits[source]]
                    for source, hits in results.items()
                }
            render_results(results, selected_sources)
        except Exception as error:
            st.error(f"Search could not run: {error}")
            st.stop()
    st.session_state.history.append(
        {
            "prompt": prompt,
            "search_query": search_query,
            "selected_sources": selected_sources,
            "results": results,
        }
    )
