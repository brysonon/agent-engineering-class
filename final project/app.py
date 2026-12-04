"""Streamlit interface for the scripture study search project."""

from time import perf_counter

import streamlit as st

from jev_relevance import rerank_results
from query_interpreter import interpret_query
from search import SOURCE_LABELS, SOURCES, build_lexical_index, load_indexes, search_by_source


DEFAULT_RESULT_LIMITS = {
    "scripture": 5,
    "conference": 2,
    "byu": 2,
}
JEV_CANDIDATE_MULTIPLIER = 2
JEV_MINIMUM_CANDIDATES = 5
JEV_MAXIMUM_CANDIDATES = 12
SEARCH_MODE_LABELS = {
    "hybrid": "Hybrid",
    "keyword": "Keyword",
    "semantic": "Semantic",
}


@st.cache_resource(show_spinner="Loading the study library...")
def study_indexes() -> tuple[dict, float]:
    started = perf_counter()
    indexes = load_indexes()
    return indexes, perf_counter() - started


@st.cache_resource(show_spinner="Preparing keyword search...")
def study_keyword_index() -> tuple[dict, float]:
    indexes, _ = study_indexes()
    started = perf_counter()
    lexical_index = build_lexical_index(indexes)
    return lexical_index, perf_counter() - started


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
            if hit.get("jev_label"):
                label = "Direct match" if hit["jev_label"] == "directly_relevant" else "Supporting source"
                confidence = hit.get("jev_confidence")
                confidence_text = f" · {confidence:.0%} confidence" if confidence is not None else ""
                st.caption(f"JEV relevance: {label}{confidence_text}")
            st.divider()


def render_performance(metrics: dict) -> None:
    with st.expander("Performance"):
        columns = st.columns(5)
        columns[0].metric("First library load", f"{metrics['library_load']:.2f} s")
        interpretation_text = (
            f"{metrics['interpretation']:.2f} s" if metrics.get("interpretation") is not None else "Off"
        )
        columns[1].metric("Query interpreter", interpretation_text)
        columns[2].metric("Search", f"{metrics['search']:.2f} s")
        jev_text = f"{metrics['jev']:.2f} s" if metrics.get("jev") is not None else "Off"
        columns[3].metric("JEV relevance", jev_text)
        columns[4].metric("Total request", f"{metrics['total']:.2f} s")
        st.caption("First library load is a one-time server initialization and is cached for later searches.")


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
    st.header("Search method")
    search_mode = st.radio(
        "Search method",
        options=tuple(SEARCH_MODE_LABELS),
        format_func=SEARCH_MODE_LABELS.get,
        horizontal=True,
        label_visibility="collapsed",
        help="Hybrid combines keyword and semantic rankings. Keyword uses exact terms. Semantic searches by meaning.",
    )
    interpret_requests = st.toggle(
        "Interpret conversational requests",
        value=True,
        help="Turn this off when your input is already a focused keyword or phrase query.",
    )
    use_jev = st.toggle(
        "Use JEV relevance checking",
        value=True,
        help="JEV checks retrieved passages, removes irrelevant matches, and reranks the useful results.",
    )
    st.caption("JEV may return fewer results when the candidate passages are not useful for your question.")
    if st.button("Clear conversation", use_container_width=True):
        st.session_state.history = []
        st.rerun()

for turn in st.session_state.history:
    with st.chat_message("user"):
        st.write(turn["prompt"])
    with st.chat_message("assistant"):
        mode_label = SEARCH_MODE_LABELS.get(turn.get("search_mode", "hybrid"), "Hybrid")
        st.caption(f"{mode_label} search for: {turn['search_query']}")
        render_results(turn["results"], turn["selected_sources"])
        if turn.get("metrics"):
            render_performance(turn["metrics"])

prompt = st.chat_input("Ask about a topic, paste a verse, or describe what you are studying...")
if prompt:
    if not selected_sources:
        st.warning("Select at least one source collection before searching.")
        st.stop()
    with st.chat_message("user"):
        st.write(prompt)
    with st.chat_message("assistant"):
        try:
            request_started = perf_counter()
            interpretation_seconds = None
            if interpret_requests:
                interpretation_started = perf_counter()
                with st.spinner("Understanding your study question..."):
                    search_query = interpret_query(prompt, st.session_state.history)
                interpretation_seconds = perf_counter() - interpretation_started
            else:
                search_query = prompt
            st.caption(f"Searching for: {search_query}")
            with st.spinner("Searching the library..."):
                indexes, vector_load_seconds = study_indexes()
                lexical_index = None
                keyword_load_seconds = 0.0
                if search_mode in {"hybrid", "keyword"}:
                    lexical_index, keyword_load_seconds = study_keyword_index()
                library_load_seconds = vector_load_seconds + keyword_load_seconds
                candidate_limits = {
                    source: min(
                        JEV_MAXIMUM_CANDIDATES,
                        max(
                            result_limits[source] * JEV_CANDIDATE_MULTIPLIER,
                            result_limits[source] + JEV_MINIMUM_CANDIDATES,
                        ),
                    )
                    if use_jev
                    else result_limits[source]
                    for source in selected_sources
                }
                search_started = perf_counter()
                results = search_by_source(
                    search_query,
                    indexes,
                    lexical_index,
                    selected_sources,
                    candidate_limits,
                    search_mode,
                )
                search_seconds = perf_counter() - search_started
            jev_seconds = None
            if use_jev:
                try:
                    with st.spinner("Checking result relevance..."):
                        results, jev_seconds, _ = rerank_results(
                            prompt,
                            search_query,
                            results,
                            selected_sources,
                            result_limits,
                        )
                except Exception as jev_error:
                    st.warning("JEV relevance checking was unavailable, so these use the normal hybrid ranking.")
                    st.caption(str(jev_error))
                    results = {
                        source: hits[: result_limits[source]]
                        for source, hits in results.items()
                    }
            else:
                results = {
                    source: hits[: result_limits[source]]
                    for source, hits in results.items()
                }
            metrics = {
                "library_load": library_load_seconds,
                "interpretation": interpretation_seconds,
                "search": search_seconds,
                "jev": jev_seconds,
                "total": perf_counter() - request_started,
            }
            render_results(results, selected_sources)
            render_performance(metrics)
        except Exception as error:
            st.error(f"Search could not run: {error}")
            st.stop()
    st.session_state.history.append(
        {
            "prompt": prompt,
            "search_query": search_query,
            "search_mode": search_mode,
            "interpreter_enabled": interpret_requests,
            "selected_sources": selected_sources,
            "results": results,
            "metrics": metrics,
        }
    )
