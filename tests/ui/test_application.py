from pathlib import Path
from unittest.mock import patch
import json
import pytest

from streamlit.testing.v1 import AppTest


def submit(app, message):
    messages = iter([message])
    def composer(**kwargs):
        return next(messages, None), "openai/gpt-oss-20b", "openai/gpt-oss-120b", "zero_shot"
    with patch("f1_assistant.ui.application.chat_composer", side_effect=composer):
        app.run()
    return app

from f1_assistant.classification.rules import RuleClassifier
from f1_assistant.classification.understanding import InputUnderstanding
from f1_assistant.config import load_settings
from f1_assistant.entities.catalog import load_catalog_from_source_csv
from f1_assistant.entities.index import CatalogIndex, load_alias_config
from f1_assistant.llm.groq_adapter import GroqAdapter
from f1_assistant.retrieval.adapter import GraphRetriever
from f1_assistant.retrieval.support import PredictionSupportRetriever

ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.parametrize("counts, expected", [
    ((1234, 56), "Tokens · Input: 1,234 · Output: 56"),
    ((0, 0), "Tokens · Input: 0 · Output: 0"),
    ((12, None), "Tokens · Input: 12 · Output: unavailable"),
    (None, "Tokens · Input: unavailable · Output: unavailable"),
])
def test_answer_token_usage_visible_and_preserved_on_rerun(counts, expected):
    def render(counts):
        from types import SimpleNamespace as NS
        from f1_assistant.ui.rendering import answers
        usage = NS(input_tokens=counts[0], output_tokens=counts[1]) if counts else None
        result = NS(model_id=NS(value="test-model"), error_message=None,
                    answer="Answer", latency_ms=10, status="generated", usage=usage)
        answers(NS(llm_results=(result, result), deterministic_answer=None))

    app = AppTest.from_function(render, args=(counts,)).run()
    assert not app.exception
    assert [c.value for c in app.caption].count(expected) == 2
    app.run()
    assert not app.exception
    assert [c.value for c in app.caption].count(expected) == 2


def test_deterministic_answer_shows_no_llm_usage():
    def render():
        from types import SimpleNamespace as NS
        from f1_assistant.ui.rendering import answers
        answers(NS(llm_results=None, deterministic_answer="Which driver?"))

    app = AppTest.from_function(render).run()
    assert not app.exception
    assert app.caption[0].value == "Tokens · Input: 0 · Output: 0 · No LLM call"


def runtime(tmp_path):
    catalog = load_catalog_from_source_csv(ROOT / "Milestone 1/data")
    index = CatalogIndex(catalog, load_alias_config(ROOT / "config/entity-aliases.json"))
    return dict(settings=load_settings(project_root=ROOT, environ={"F1_LOG_DIR": str(tmp_path)}), catalog=catalog,
        index=index, understanding=InputUnderstanding(index, RuleClassifier()),
        retriever=GraphRetriever(None), support=PredictionSupportRetriever(None), adapter=GroqAdapter())


def test_sidebar_modes_keep_view_and_show_live_context(tmp_path):
    with patch("f1_assistant.ui.application.load_runtime", return_value=runtime(tmp_path)):
        app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=90).run()
        assert app.radio(key="sidebar_mode").value == "Chat"
        submit(app, "Predict Norris at the 2024 Miami Grand Prix.")
        assert app.radio(key="view").value == "Podium Prediction"
        app.radio(key="sidebar_mode").set_value("Context").run()
        assert not app.exception and app.session_state["view"] == "Podium Prediction"
        context_html = " ".join(item.value for item in app.markdown)
        assert "Session context" in context_html and "podium_prediction" in context_html
        assert "Lando Norris" in context_html and "Miami Grand Prix" in context_html
        assert "Names from the source dataset" in " ".join(item.value for item in app.caption)
        app.run()
        assert app.radio(key="sidebar_mode").value == "Context"
        app.radio(key="sidebar_mode").set_value("Chat").run()
        assert not app.exception and app.radio(key="view").value == "Podium Prediction"


def test_chat_handoff_edit_invalidation_reset(tmp_path):
    with patch("f1_assistant.ui.application.load_runtime", return_value=runtime(tmp_path)):
        app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=90).run()
        assert not app.exception
        submit(app, "Predict Norris at the 2024 Miami Grand Prix.")
        assert not app.exception
        assert app.radio(key="view").value == "Podium Prediction"
        assert len(app.number_input) == 17
        assert not app.session_state["session"].turns[next(reversed(app.session_state["session"].turns))].prediction
        next(b for b in app.button if b.label == "Predict").click().run()
        assert not app.exception
        assert any('class="prediction-summary"' in item.value for item in app.markdown)
        probability = app.session_state["session"].turns[app.session_state["prediction_turn"]].prediction.probability
        app.run()
        assert app.session_state["session"].turns[app.session_state["prediction_turn"]].prediction.probability == probability
        count = len(app.session_state["session"].turns)
        app.number_input(key="feature_grid_position").set_value(999).run()
        assert not any('class="prediction-summary"' in item.value for item in app.markdown)
        app.radio(key="view").set_value("Chat").run()
        app.radio(key="view").set_value("Podium Prediction").run()
        assert not app.exception and app.number_input(key="feature_grid_position").value == 999
        next(b for b in app.button if b.label == "Predict").click().run()
        assert not app.exception and app.error
        assert not any('class="prediction-summary"' in item.value for item in app.markdown)
        assert len(app.session_state["session"].turns) == count + 1
        app.radio(key="sidebar_mode").set_value("Context").run()
        app.button(key="new_chat").click().run()
        assert not app.exception and not app.session_state["session"].turns
        assert app.radio(key="sidebar_mode").value == "Chat"
        assert app.radio(key="view").value == "Chat"


def test_refusal_and_database_outage_are_distinct(tmp_path):
    with patch("f1_assistant.ui.application.load_runtime", return_value=runtime(tmp_path)):
        app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=60).run()
        submit(app, "What is the weather forecast?")
        assert not app.exception
        assert next(reversed(app.session_state["session"].turns.values())).status == "refused"
        submit(app, "How many points did Lewis Hamilton score in 2021?")
        assert not app.exception
        assert next(reversed(app.session_state["session"].turns.values())).status == "database_error"


def test_two_columns_and_actual_graph_survive_selector_changes(tmp_path):
    from f1_assistant.contracts import LLMModelId
    from f1_assistant.session.controller import Session, chat
    from f1_assistant.session.logging import TurnStore
    import importlib.util
    spec = importlib.util.spec_from_file_location("check_stage6", ROOT / "scripts/check_stage6.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    data = runtime(tmp_path)
    data["retriever"] = module.SnapshotRetriever(json.loads((ROOT / "evaluation/results/qa-gold-v1.json").read_text()))
    case = json.loads((ROOT / "evaluation/datasets/qa-integration-v1.json").read_text(encoding="utf-8"))["cases"]
    message = next(c["turns"][0]["message"] for c in case if c["case_id"] == "race_podium-01")
    with patch("f1_assistant.ui.application.load_runtime", return_value=data):
        app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=60).run()
        submit(app, message)
        assert not app.exception
        turn = next(reversed(app.session_state["session"].turns.values()))
        assert turn.retrieval.graph and len(turn.llm_results) == 2
        assert len(app.error) == 2 and all(e.value == "API connection error" for e in app.error)
        assert len(app.dataframe) >= 3
        original = turn.llm_results
        app.session_state["model_a"] = LLMModelId.QWEN.value
        app.run()
        assert not app.exception
        assert next(reversed(app.session_state["session"].turns.values())).llm_results == original
        assert data["retriever"].calls == 1


def test_huksha_logo_is_the_supplied_artwork():
    import re
    from f1_assistant.ui.style import LOGO_PATH, brand_html, emblem_html, logo_svg
    supplied = (ROOT / "huksha.svg").read_text(encoding="utf-8")
    assert LOGO_PATH.read_text(encoding="utf-8") == supplied
    svg = logo_svg()
    paths = re.findall(r'<path d="([^"]+)"', svg)
    assert paths == re.findall(r'<path d="([^"]+)"', supplied) and len(paths) == 6
    assert 'viewBox="330 330 594 594"' in svg and "<title>" not in svg and 'aria-hidden="true"' in svg
    assert svg in brand_html() and "Huksha" in brand_html() and svg in emblem_html()


def test_turn_context_marks_cached_slots_and_escapes_names():
    from types import SimpleNamespace
    from f1_assistant.contracts import EntityRef, ResolvedEntities, TimeScope
    from f1_assistant.ui import rendering
    entities = ResolvedEntities(driver=EntityRef(canonical_id=1, name="Lewis <Hamilton>", source="cache"),
                                scope=TimeScope(kind="season", source="message", season=2020))
    turn = SimpleNamespace(intent=None, entities=entities)
    understanding = SimpleNamespace(effective_intent="driver_season_summary",
                                    slot_provenance={"driver": "cache", "scope": "message"})
    with patch.object(rendering.st, "markdown") as markdown:
        rendering.turn_context(turn, understanding)
    html = markdown.call_args.args[0]
    assert "driver_season_summary" in html and "&lt;Hamilton&gt;" in html and "<Hamilton>" not in html
    assert html.count("from cache") == 1 and 'class="cached"' in html and "<b>2020</b>" in html
