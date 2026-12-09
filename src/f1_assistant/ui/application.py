"""Huksha's two Streamlit views. Mutable state belongs to this browser session."""
from uuid import uuid4
from html import escape

import streamlit as st

from f1_assistant.contracts import LLMModelId, MLModelId, EntityRef, RaceRef, INTEGER_FEATURES, BINARY_FEATURES
from f1_assistant.prediction.forms import build_draft
from f1_assistant.preprocessing.features import FEATURE_GROUPS
from f1_assistant.serialization import to_json_value
from f1_assistant.session.controller import Session, chat
from f1_assistant.session.logging import TurnStore
from f1_assistant.session.prediction import predict
from .composer import chat_composer
from .resources import load_runtime, load_prediction_resources, runtime_revision
from .rendering import answers, trace, prediction_result, scope_label, turn_context
from .style import CSS, brand_html, emblem_html, logo_svg

MODELS = [m.value for m in LLMModelId]
HELP = {
    "pit_lane_start": "0/1. M1's grid 0/unranked flag; not a verified pit-lane start. Grid 0 uses the race's field size.",
    "grid_penalty": "Signed places: grid position minus qualifying position. Negative values are allowed.",
    "q1_gap_to_fastest_pct": "Percent slower than the fastest recorded Q1 time (1 means 1%).",
    "q1_time_missing": "0/1. When 1, the Q1 gap must equal the selected model's saved imputation value.",
    "has_quali_record": "0/1. When 0, Q1 is missing and the grid penalty is 0 (M1 grid fallback).",
    "is_home": "0/1. M1's nationality-to-circuit-country mapping.",
}


def reset():
    for key in list(st.session_state):
        if key not in ("runtime", "runtime_revision", "prediction_resources"):
            del st.session_state[key]
    st.session_state["sidebar_mode"] = "Chat"
    st.session_state["view"] = "Chat"


def _context_card(label, value, detail):
    st.markdown(
        '<div class="sidebar-context-card">'
        f'<div class="sidebar-context-label">{escape(label)}</div>'
        f'<div class="sidebar-context-value">{escape(str(value))}</div>'
        f'<div class="sidebar-context-detail">{escape(detail)}</div>'
        '</div>', unsafe_allow_html=True)


def sidebar(state):
    with st.sidebar:
        st.markdown(brand_html(), unsafe_allow_html=True)
        if st.button("New chat", icon=":material/add:", key="new_chat", width="stretch", disabled=bool(state.unsaved)):
            reset()
            st.rerun()
        st.radio("Sidebar mode", ["Chat", "Context"], key="sidebar_mode",
                 horizontal=True, label_visibility="collapsed")
        with st.container(key="sidebar_middle"):
            if st.session_state["sidebar_mode"] == "Chat":
                st.radio("Workspace", ["Chat", "Podium Prediction"], key="view", label_visibility="collapsed")
                st.divider()
                with st.container(key="history"):
                    st.markdown('<p class="sidebar-heading">This conversation</p>', unsafe_allow_html=True)
                    if not state.turns:
                        st.caption("Your questions will appear here")
                    for turn in list(state.turns.values())[-12:]:
                        if st.button(turn.message, key=f"history_{turn.turn_id}", width="stretch"):
                            st.session_state["inspect_turn"] = turn.turn_id
            else:
                context = state.context
                intent = context.intent.value if context.intent else "None yet"
                st.markdown('<div class="sidebar-context-heading"><h2>Session context</h2>'
                            f'<span>{escape(intent)}</span></div>', unsafe_allow_html=True)
                entities = context.entities
                _context_card("Intent", intent, "Current session")
                for label, slot in (("Driver", "driver"), ("Race", "race"), ("Circuit", "circuit")):
                    ref = getattr(entities, slot) if entities else None
                    _context_card(label, ref.name if ref else "None yet",
                                  f"ID {ref.canonical_id} ? {ref.source}" if ref else "No value in session")
                scope = entities.scope if entities else None
                _context_card("Scope", scope_label(scope) if scope else "None yet",
                              scope.source if scope else "No value in session")
                latest = next(reversed(state.understanding.values())) if state.understanding else None
                reused = [k.replace("_", " ") for k, v in latest.slot_provenance.items() if v == "cache"] if latest else []
                _context_card("Reused fields", ", ".join(reused) or "None", "From latest turn")
                st.json(to_json_value(context), expanded=False)
                st.caption("Names from the source dataset. Answers query the race graph.")
        st.markdown('<div class="sidebar-footer"><span>&#9873;</span> Formula 1 assistant</div>', unsafe_allow_html=True)


def chat_view(state, runtime, store):
    with st.container(key="chat_messages"):
        welcome = st.empty()
        with welcome.container():
            if not state.turns:
                st.markdown('<div class="hero">' + emblem_html() + '<h1>What’s your race question?</h1></div>', unsafe_allow_html=True)
        for turn in state.turns.values():
            if turn.prediction is not None or turn.status == "validation_error":
                continue
            with st.chat_message("user"):
                st.write(turn.message)
            with st.chat_message("assistant", avatar=logo_svg()):
                st.markdown(f'<span class="chat-answer-start" data-turn-id="{turn.turn_id}"></span>',
                            unsafe_allow_html=True)
                turn_context(turn, state.understanding.get(turn.turn_id))
                answers(turn)
                if turn.retrieval:
                    trace(turn.retrieval, turn=turn)
                if turn.status == "prediction_handoff":
                    if st.button("Review prediction form →", key="open_" + turn.turn_id):
                        state.prediction_handoff = state.understanding[turn.turn_id].prediction
                        st.session_state["open_prediction"] = True
                        st.rerun()
        pending_message = st.container()
    with st.container(key="composer"):
        completed = [turn.turn_id for turn in state.turns.values()
                     if turn.prediction is None and turn.status != "validation_error"]
        message, model_a, model_b, prompt_style = chat_composer(
            latest_reply_id=completed[-1] if completed else None)
    if message:
        if not state.turns:
            welcome.empty()
        # Display the submitted message before retrieval and provider calls.
        # The persisted turn replaces this temporary pair on the next rerun.
        with pending_message:
            with st.chat_message("user"):
                st.write(message)
            with st.chat_message("assistant", avatar=logo_svg()):
                with st.spinner("Preparing your answers…", show_time=True):
                    turn = chat(state, message, str(uuid4()), (model_a, model_b),
                        understanding=runtime["understanding"], retriever=runtime["retriever"],
                        adapter=runtime["adapter"], store=store, style=prompt_style)
        if turn.status == "prediction_handoff":
            st.session_state["open_prediction"] = True
        st.rerun()


def prediction_view(state, runtime, store, root):
    st.title("Podium Prediction")
    st.caption("Explore a race scenario. Review the inputs, then see the prediction and what shaped it.")
    if "prediction_resources" not in st.session_state:
        with st.spinner("Loading saved models and pre-race records…"):
            st.session_state["prediction_resources"] = load_prediction_resources(runtime, root)
    resources = st.session_state["prediction_resources"]
    tables, metadata, catalog = resources["tables"], resources["metadata"], runtime["catalog"]
    population = tables.modeling
    handoff = state.prediction_handoff
    mentions = ()
    if handoff is not None:
        mentions = handoff.features
        eligible = (handoff.driver is not None and handoff.race is not None and
                    ((population.driverId == handoff.driver.canonical_id) &
                     (population.raceId == handoff.race.canonical_id)).any())
        st.session_state["mode"] = "Historical entry" if eligible else "Manual hypothetical"
        if eligible:
            st.session_state["race_id"] = handoff.race.canonical_id
            st.session_state["driver_id"] = handoff.driver.canonical_id
        st.session_state["handoff_note"] = handoff.note
        if not eligible:
            st.session_state["handoff_note"] += " No complete eligible M1 entry was resolved; select a historical entry or review the hypothetical values."
            st.session_state["manual_identity"] = (handoff.driver, handoff.race, handoff.constructor)
        else:
            st.session_state.pop("manual_identity", None)
        if handoff.unresolved:
            st.session_state["handoff_note"] += " Unresolved identities: " + ", ".join(u.mention for u in handoff.unresolved)
        state.prediction_handoff = None
        st.session_state.pop("draft_identity", None)
    with st.container(key="prediction_setup"):
        mode = st.radio("Input mode", ["Historical entry", "Manual hypothetical"], horizontal=True, key="mode")
        model_column, explanation_column = st.columns(2)
        model_id = MLModelId(model_column.selectbox("Podium model", [m.value for m in MLModelId], key="ml_model"))
        llm_model = explanation_column.selectbox("Explanation model", MODELS, key="explanation_model")
        prompt_style = st.selectbox("Explanation prompt style", ["zero_shot", "few_shot"], key="prediction_style",
                                   format_func=lambda s: {"zero_shot": "Zero-shot", "few_shot": "Few-shot"}[s])
    if st.session_state.get("handoff_note"):
        st.info(st.session_state["handoff_note"])
    row = driver = race = None
    race_id = driver_id = None
    if mode == "Historical entry":
        race_ids = sorted(map(int, population.raceId.unique()), key=lambda i: catalog.races[i].race_date, reverse=True)
        race_id = st.selectbox("Race", race_ids, key="race_id", format_func=lambda i:
            f"{catalog.races[i].year} · {catalog.races[i].name}")
        driver_ids = sorted(map(int, population.loc[population.raceId == race_id, "driverId"].unique()),
                            key=lambda i: catalog.drivers[i].name)
        if st.session_state.get("driver_id") not in driver_ids:
            st.session_state["driver_id"] = driver_ids[0]
        driver_id = st.selectbox("Driver", driver_ids, key="driver_id", format_func=lambda i: catalog.drivers[i].name)
        row = population.loc[(population.raceId == race_id) & (population.driverId == driver_id)].iloc[0]
        r = catalog.races[race_id]
        driver = EntityRef(canonical_id=driver_id, name=catalog.drivers[driver_id].name, source="message")
        race = RaceRef(canonical_id=race_id, name=r.name, race_date=r.race_date, source="message")
    elif st.session_state.get("manual_identity"):
        driver, race, constructor = st.session_state["manual_identity"]
        driver_id = driver.canonical_id if driver else None
        race_id = race.canonical_id if race else None
        st.caption("Hypothetical metadata: " + (driver.name if driver else "driver unspecified") +
                   " · " + (race.name if race else "race unspecified"))
    identity = (mode, race_id, driver_id, model_id.value)
    if identity != st.session_state.get("draft_identity"):
        previous = st.session_state.get("draft")
        old_identity = st.session_state.get("draft_identity")
        preserve = previous if old_identity and identity[:3] == old_identity[:3] else None
        draft = build_draft(metadata, model_id, row=row, driver=driver, race=race,
                            mentions=mentions, previous=preserve)
        if row is None and st.session_state.get("manual_identity"):
            constructor = st.session_state["manual_identity"][2]
            draft.constructor_id = constructor.canonical_id if constructor else None
            draft.circuit_id = catalog.races[race_id].circuit_id if race_id else None
        st.session_state["draft"] = draft
        st.session_state["draft_identity"] = identity
        for name, value in draft.values.items():
            st.session_state["feature_" + name] = int(value) if name in INTEGER_FEATURES and float(value).is_integer() else float(value)
        st.session_state.pop("prediction_turn", None)
        st.caption("Inputs refreshed for this entry/model. Explicit edits are retained when only the model changes.")
    draft = st.session_state["draft"]
    st.caption("Gray source labels mark automatic prefills. Defaults are hypothetical in manual mode. Bounds use the 7,893-row M1 modeling population.")
    specs = {r["name"]: r for r in metadata["feature_ranges"]["features"]}
    for group, names in FEATURE_GROUPS.items():
        with st.expander("Recent Form" if group == "form" else group.title(), expanded=True):
            columns = st.columns(2)
            for index, name in enumerate(names):
                spec = specs[name]
                unit = "fraction, 0–1" if spec["kind"] == "rate" else "0 or 1" if spec["kind"] == "binary" else "points" if name.endswith("points") else "races" if name.endswith("races") else "positions / count" if name in INTEGER_FEATURES else "numeric"
                help_text = HELP.get(name, "Previous races only. " + unit + ".")
                help_text += f" Observed range: {spec['min']}–{spec['max']}."
                with columns[index % 2], st.container(key="field_" + name):
                    key = "feature_" + name
                    if key not in st.session_state:
                        st.session_state[key] = draft.values[name]
                    if name in BINARY_FEATURES:
                        current = st.session_state[key]
                        options = [0, 1] if current in (0, 1) else [current, 0, 1]
                        value = st.selectbox(name.replace("_", " ").capitalize(), options, key=key, help=help_text)
                    else:
                        value = st.number_input(name.replace("_", " ").capitalize(),
                            step=1 if type(st.session_state[key]) is int else 0.01,
                            key=key, help=help_text)
                    draft.edit(name, value)
                    st.caption(draft.provenance[name].source.replace("_", " ") + " · " + draft.provenance[name].detail)
                    if draft.provenance[name].source in ("historical_pre_race", "training_default"):
                        st.markdown(f"<style>.st-key-field_{name} input,.st-key-field_{name} [data-baseweb='select'] {{color:#B0B0BA!important;}}</style>", unsafe_allow_html=True)
    signature = (draft.revision, llm_model, prompt_style)
    if st.session_state.get("prediction_signature") != signature:
        st.session_state.pop("prediction_turn", None)
    if st.button("Predict", type="primary", width="stretch"):
        request_id = str(uuid4())
        with st.spinner("Scoring the reviewed row and computing live SHAP…"):
            from f1_assistant.prediction.explain import ModelExplainer, fitting_rows
            from f1_assistant.prediction.forms import validate
            model = resources["models"][model_id]
            if not validate(draft, metadata) and model_id not in resources["explainers"]:
                resources["explainers"][model_id] = ModelExplainer(model, fitting_rows(model, population))
            turn = predict(state, draft, request_id, llm_model, metadata=metadata, model=model,
                explainer=resources["explainers"].get(model_id), support_retriever=runtime["support"],
                adapter=runtime["adapter"], store=store, outcomes=tables.outcomes, style=prompt_style)
        st.session_state["prediction_turn"] = turn.turn_id
        st.session_state["prediction_signature"] = signature
    if st.session_state.get("prediction_turn"):
        prediction_result(state.turns[st.session_state["prediction_turn"]])
    if state.persistence_error:
        st.error(state.persistence_error)


def main(root):
    st.set_page_config(page_title="Huksha · Formula 1 assistant", page_icon=logo_svg(), layout="wide", initial_sidebar_state="auto")
    st.markdown(CSS, unsafe_allow_html=True)
    # Detach values from Streamlit's cleanup when their view is not rendered.
    retained = {"mode", "view", "ml_model", "race_id", "driver_id", "model_a", "model_b",
                "explanation_model", "chat_style", "prediction_style"}
    for key in list(st.session_state):
        if key in retained or key.startswith("feature_"):
            st.session_state[key] = st.session_state[key]
    if "session" not in st.session_state:
        st.session_state["session"] = Session()
    state = st.session_state["session"]
    revision = runtime_revision(root)
    if "runtime" not in st.session_state or st.session_state.get('runtime_revision') != revision:
        try:
            previous = st.session_state.get('runtime')
            st.session_state["runtime"] = load_runtime(root)
            st.session_state['runtime_revision'] = revision
            if previous and previous.get('driver'):
                previous['driver'].close()
        except (ValueError, OSError, RuntimeError):
            st.error("Application resources unavailable. Check local configuration and M1 source files.")
            st.stop()
    runtime = st.session_state["runtime"]
    store = TurnStore(runtime["settings"].paths.log_dir, state.session_id)
    if st.session_state.pop("open_prediction", False):
        st.session_state["view"] = "Podium Prediction"
    sidebar(state)
    if state.persistence_error:
        st.error(state.persistence_error)
        if st.button("Retry saving"):
            state.save(store)
            st.rerun()
    if st.session_state.get("inspect_turn"):
        with st.expander("Selected session turn", expanded=True):
            turn = state.turns[st.session_state["inspect_turn"]]
            st.write(turn.message)
            if turn.prediction or turn.validation_issues:
                prediction_result(turn)
            else:
                answers(turn)
                if turn.retrieval:
                    trace(turn.retrieval, turn=turn)
            if st.button("Close selected turn"):
                del st.session_state["inspect_turn"]
                st.rerun()
    if st.session_state["view"] == "Chat":
        with st.container(key="chat_workspace"):
            chat_view(state, runtime, store)
    else:
        with st.container(key="prediction_workspace"):
            prediction_view(state, runtime, store, root)
