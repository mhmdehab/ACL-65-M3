"""Evidence and results, rendered from the exact persisted turn."""
from html import escape
from base64 import b64encode
from io import BytesIO

import matplotlib
matplotlib.use("Agg")  # Streamlit renders PNGs on worker threads; never initialize Tk.
import matplotlib.pyplot as plt
import numpy as np
import networkx as nx
import streamlit as st
from markdown_it import MarkdownIt

from f1_assistant.serialization import to_json_value


_SLOTS = (("driver", "Driver"), ("driver_a", "Driver A"), ("driver_b", "Driver B"),
          ("constructor", "Team"), ("race", "Race"), ("circuit", "Circuit"))


def scope_label(scope):
    if scope is None:
        return None
    if scope.kind == "season":
        return str(scope.season)
    if scope.kind == "year_range":
        return f"{scope.start_year}–{scope.end_year}"
    if scope.kind == "before_date":
        return f"before {scope.cutoff_date.isoformat()}"
    return "career / all recorded"


def turn_context(turn, understanding=None):
    """Chips showing what this turn resolved and which slots came from the session cache."""
    provenance = understanding.slot_provenance if understanding else {}
    intent = understanding.effective_intent if understanding else None
    intent = intent or (turn.intent.label if turn.intent else None)
    chips = []
    if intent:
        value = getattr(intent, "value", intent)
        chips.append(('intent', "Intent", value, False))
    entities = turn.entities
    if entities:
        for slot, label in _SLOTS:
            ref = getattr(entities, slot)
            if ref:
                chips.append(("", label, ref.name, str(provenance.get(slot, ref.source)).startswith("cache")))
        scope = scope_label(entities.scope)
        if scope:
            chips.append(("", "Scope", scope, str(provenance.get("scope", entities.scope.source)).startswith("cache")))
    if not chips:
        return
    parts = []
    for css, label, value, cached in chips:
        classes = " ".join(c for c in (css, "cached" if cached else "") if c)
        suffix = " <i>· from cache</i>" if cached else ""
        parts.append(f'<span class="{classes}">{escape(label)}: <b>{escape(str(value))}</b>{suffix}</span>')
    st.markdown('<div class="turn-context">' + "".join(parts) + "</div>", unsafe_allow_html=True)


def answers(turn):
    if turn.llm_results:
        for column, result in zip(st.columns(len(turn.llm_results)), turn.llm_results):
            with column, st.container(border=True):
                st.caption(result.model_id.value)
                if result.error_message:
                    st.error(result.error_message)
                st.markdown(result.answer)
                usage = result.usage
                input_tokens = usage.input_tokens if usage else None
                output_tokens = usage.output_tokens if usage else None
                input_label = f"{input_tokens:,}" if input_tokens is not None else "unavailable"
                output_label = f"{output_tokens:,}" if output_tokens is not None else "unavailable"
                st.caption(f"Tokens · Input: {input_label} · Output: {output_label}")
                latency = f"{result.latency_ms:.0f} ms" if result.latency_ms is not None else "latency unavailable"
                st.caption(f"{result.status} · {latency}")
    elif turn.deterministic_answer:
        st.markdown(turn.deterministic_answer)
        st.caption("Tokens · Input: 0 · Output: 0 · No LLM call")


def trace(result, *, turn=None):
    with st.expander("Evidence & query"):
        if turn:
            st.json(to_json_value(dict(intent=turn.intent, entities=turn.entities)))
        st.caption(f"{result.status} · Evidence ID: {result.retrieval_id}")
        st.json(to_json_value(result.scope))
        st.code(result.query, language="cypher")
        st.json(to_json_value(result.parameters))
        st.dataframe(list(result.rows), width="stretch")
        if result.graph:
            graph = result.graph
            st.markdown("**Retrieved subgraph**")
            for note in result.scope.notes:
                if 'subgraph' in note.lower():
                    st.caption(note)
            drawing = nx.DiGraph()
            labels = {}
            for node in graph.nodes:
                drawing.add_node(node.key)
                name = next((str(v) for k, v in node.properties.items() if "name" in k), node.key.rsplit(":", 1)[-1])
                labels[node.key] = ":".join(node.labels) + "\n" + name
            for edge in graph.edges:
                drawing.add_edge(edge.source, edge.target)
            fig, ax = plt.subplots(figsize=(10, 6))
            fig.patch.set_facecolor("#202123")
            ax.set_facecolor("#202123")
            pos = nx.spring_layout(drawing, seed=7)
            nx.draw_networkx(drawing, pos, labels=labels, ax=ax, node_color="#572C2D",
                             edge_color="#A9ADB8", edgecolors="#FF625C", font_color="#F5F5F7",
                             node_size=1800, font_size=7, arrows=True)
            nx.draw_networkx_edge_labels(drawing, pos, ax=ax, font_size=6, font_color="#D5D7DE",
                bbox=dict(facecolor="#202123", edgecolor="none", alpha=0.9),
                edge_labels={(e.source, e.target): e.relationship for e in graph.edges})
            ax.axis("off")
            st.pyplot(fig)
            plt.close(fig)
            st.markdown("**Nodes**")
            st.dataframe([dict(key=n.key, labels=":".join(n.labels), **n.properties) for n in graph.nodes])
            st.markdown("**Edges**")
            st.dataframe(to_json_value(graph.edges))
            nodes = {n.key: ":".join(n.labels) for n in graph.nodes}
            st.code("\n".join(f"({nodes[e.source]} {e.source})-[:{e.relationship}]->({nodes[e.target]} {e.target})"
                              for e in graph.edges), language="text")


def waterfall(explanation):
    """All original contributions; cumulative bars reconstruct log-odds."""
    order = np.argsort(np.abs(explanation.contributions))[::-1]
    values = np.array(explanation.contributions)[order]
    starts = explanation.base_value + np.r_[0, np.cumsum(values)[:-1]]
    with plt.style.context("dark_background"):
        fig, ax = plt.subplots(figsize=(8, 9))
        fig.patch.set_facecolor("#202123")
        ax.set_facecolor("#202123")
        y = np.arange(len(values))
        ax.barh(y, np.abs(values), left=np.minimum(starts, starts + values),
                color=np.where(values >= 0, "#45C4B0", "#7AA7F7"))
        ax.set_yticks(y, [explanation.feature_names[i].replace("_", " ") for i in order], fontsize=8)
        ax.invert_yaxis()
        ax.axvline(explanation.base_value, color="#B0B0BA", linestyle="--", label="Base")
        ax.axvline(explanation.model_output_log_odds, color="#FFC857", label="Prediction")
        ax.set_xlabel("SHAP contribution (log-odds): teal + upward / blue − downward")
        ax.legend()
        fig.tight_layout()
    return fig


def prediction_result(turn):
    if turn.validation_issues:
        for issue in turn.validation_issues:
            st.error(f"{issue.field.replace('_', ' ')}: {issue.message}")
        return
    result = turn.prediction
    if result is None:
        answers(turn)
        return
    st.caption(f"{result.request.scenario.upper()} · {result.request.model_id.value}")
    probability_pct = max(0.0, min(100.0, result.probability * 100))
    threshold_pct = max(0.0, min(100.0, result.threshold * 100))
    gap = abs(result.probability - result.threshold) * 100
    position = "above" if result.probability >= result.threshold else "below"
    class_label = "Podium" if result.predicted_podium else "Not podium"
    class_style = "positive" if result.predicted_podium else "negative"
    actual_finish = f"P{turn.observed_outcome.actual_finish}" if turn.observed_outcome else "—"
    actual_detail = ("Original race result; not affected by input edits." if turn.observed_outcome
                     else "No recorded finish for this scenario.")
    summary_html = (
        '<div class="prediction-summary">'
        '<div class="prediction-summary-row">'
        '<div class="prediction-summary-label"><span aria-hidden="true">◉</span> Podium probability</div>'
        f'<div class="prediction-summary-main"><strong>{result.probability:.1%}</strong>'
        '<div class="prediction-progress" role="img" '
        f'aria-label="Probability {result.probability:.1%}; threshold {result.threshold:.1%}">'
        f'<span class="prediction-progress-fill" style="width:{probability_pct:.2f}%"></span>'
        f'<span class="prediction-progress-marker" style="left:{threshold_pct:.2f}%"></span>'
        '</div></div>'
        '<p class="prediction-summary-helper">Yellow tick marks the decision threshold</p></div>'
        '<div class="prediction-summary-row">'
        '<div class="prediction-summary-label"><span aria-hidden="true">●</span> Predicted class</div>'
        f'<div class="prediction-summary-main"><span class="prediction-class {class_style}">'
        f'<span class="prediction-class-dot" aria-hidden="true"></span>{class_label}</span></div>'
        f'<p class="prediction-summary-helper">{gap:.1f} percentage points {position} threshold</p></div>'
        '<div class="prediction-summary-row">'
        '<div class="prediction-summary-label"><span aria-hidden="true">│</span> Saved threshold</div>'
        f'<div class="prediction-summary-main"><strong>{result.threshold:.3f}</strong></div>'
        '<p class="prediction-summary-helper">Predict podium when probability ≥ threshold</p></div>'
        '<div class="prediction-summary-row">'
        '<div class="prediction-summary-label"><span aria-hidden="true">⚑</span> Actual finish</div>'
        f'<div class="prediction-summary-main"><strong>{actual_finish}</strong></div>'
        f'<p class="prediction-summary-helper">{actual_detail}</p></div>'
        '</div>')
    fig = waterfall(result.explanation)
    buffer = BytesIO()
    try:
        fig.savefig(buffer, format="png", dpi=130, facecolor=fig.get_facecolor())
    finally:
        plt.close(fig)
    chart = b64encode(buffer.getvalue()).decode("ascii")
    renderer = MarkdownIt("commonmark", {"html": False}).enable("table")
    if turn.llm_results:
        response = turn.llm_results[0]
        label = f'<div class="prediction-model">{escape(response.model_id.value)}</div>'
        error = (f'<div class="prediction-error">{escape(response.error_message)}</div>'
                 if response.error_message else "")
        body = renderer.render(response.answer)
        usage = response.usage
        input_tokens = f"{usage.input_tokens:,}" if usage and usage.input_tokens is not None else "unavailable"
        output_tokens = f"{usage.output_tokens:,}" if usage and usage.output_tokens is not None else "unavailable"
        latency = f"{response.latency_ms:.0f} ms" if response.latency_ms is not None else "latency unavailable"
        details = (f'<p class="prediction-meta">Tokens · Input: {input_tokens} · Output: {output_tokens}'
                   f'<br>{escape(response.status)} · {latency}</p>')
    else:
        label = error = ""
        body = renderer.render(turn.deterministic_answer or "")
        details = '<p class="prediction-meta">Tokens · Input: 0 · Output: 0 · No LLM call</p>'
    st.markdown(
        '<section class="prediction-flow">'
        '<div class="prediction-overview">'
        f'{summary_html}'
        '<a class="prediction-chart" href="#prediction-chart-modal" '
        'aria-label="Open SHAP chart in a larger view" title="Expand chart">'
        f'<img src="data:image/png;base64,{chart}" '
        'alt="SHAP contributions for the scored prediction"></a></div>'
        '<div id="prediction-chart-modal" class="prediction-chart-modal" role="dialog" '
        'aria-modal="true" aria-label="Expanded SHAP chart">'
        '<a class="prediction-modal-backdrop" href="#" aria-label="Close chart"></a>'
        '<div class="prediction-modal-panel"><a class="prediction-modal-close" href="#" '
        'aria-label="Close chart">Close ×</a>'
        f'<img src="data:image/png;base64,{chart}" '
        'alt="Expanded SHAP contributions for the scored prediction"></div></div>'
        '<h2>What the model relied on</h2>'
        f'<div class="prediction-answer">{label}{error}{body}{details}</div>'
        '<p class="prediction-note">Contributions describe model behavior, not causes. '
        'Units are log-odds, not percentage points.</p>'
        '</section>', unsafe_allow_html=True)
    if turn.supporting_retrievals:
        st.subheader("Pre-race supporting facts")
        for support in turn.supporting_retrievals:
            if support.status == "database_error":
                st.warning("Supporting graph facts unavailable: database connection failed.")
            elif support.status == "no_data":
                st.info("No recorded pre-race history for this supporting query.")
            trace(support)
    else:
        st.caption("Graph support omitted: reliable race/date and identity are required.")
    with st.expander("Exact scored inputs and provenance"):
        st.dataframe([dict(feature=f.name, value=f.value, source=f.provenance.source,
                           detail=f.provenance.detail) for f in result.request.features])
