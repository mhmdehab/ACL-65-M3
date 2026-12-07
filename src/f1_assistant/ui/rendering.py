"""Evidence and results, rendered from the exact persisted turn."""
from html import escape

import matplotlib
matplotlib.use("Agg")  # Streamlit renders PNGs on worker threads; never initialize Tk.
import matplotlib.pyplot as plt
import numpy as np
import networkx as nx
import streamlit as st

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
                latency = f"{result.latency_ms:.0f} ms" if result.latency_ms is not None else "latency unavailable"
                st.caption(f"{result.status} · {latency}")
    elif turn.deterministic_answer:
        st.markdown(turn.deterministic_answer)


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
    a, b, c = st.columns(3)
    a.metric("Podium probability", f"{result.probability:.1%}")
    b.metric("Predicted class", "Podium" if result.predicted_podium else "Not podium")
    c.metric("Saved threshold", f"{result.threshold:.3f}")
    plot, explanation = st.columns(2)
    with plot:
        fig = waterfall(result.explanation)
        st.pyplot(fig)
        plt.close(fig)
    with explanation:
        st.subheader("What the model relied on")
        answers(turn)
        st.caption("Contributions describe model behavior, not causes. Units are log-odds, not percentage points.")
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
    if turn.observed_outcome:
        st.info(f"Observed historical outcome: finish {turn.observed_outcome.actual_finish}. This belongs to the original event, including when these inputs are hypothetical.")
    with st.expander("Exact scored inputs and provenance"):
        st.dataframe([dict(feature=f.name, value=f.value, source=f.provenance.source,
                           detail=f.provenance.detail) for f in result.request.features])
