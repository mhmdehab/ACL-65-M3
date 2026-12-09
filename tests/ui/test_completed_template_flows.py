"""The two reported UI failures now render verified graph-backed answers."""
import json
from pathlib import Path
from unittest.mock import MagicMock, patch

from streamlit.testing.v1 import AppTest

from f1_assistant.classification.rules import RuleClassifier
from f1_assistant.classification.understanding import InputUnderstanding
from f1_assistant.config import load_settings
from f1_assistant.contracts import RetrievalResult, RetrievalScope
from f1_assistant.entities.catalog import load_catalog_from_source_csv
from f1_assistant.entities.index import CatalogIndex, load_alias_config
from f1_assistant.llm.groq_adapter import GroqAdapter
from f1_assistant.retrieval.adapter import requested_scope
from f1_assistant.retrieval.templates import TEMPLATES, bind_template

ROOT = Path(__file__).resolve().parents[2]


class VerifiedRetriever:
    def retrieve(self, template_id, **parameters):
        query, bound = bind_template(template_id, **parameters)
        report = json.loads((ROOT/'evaluation/results/template-completion-live-oracle.json').read_text(encoding='utf-8'))
        case = next(c for c in report['cases'] if c['template_id']==template_id and c['parameters']==bound)
        return RetrievalResult(retrieval_id='ui-'+case['id'], template_id=template_id, query=query,
            parameters=bound,status=case['status'],rows=tuple(case['rows']),scope=RetrievalScope(
                requested=requested_scope(bound),description='Frozen live-verified regression rows',
                coverage_start=None,coverage_end=None,observation_count=len(case['rows']),notes=TEMPLATES[template_id].notes))


def resources(tmp_path):
    catalog = load_catalog_from_source_csv(ROOT/'Milestone 1/data')
    index = CatalogIndex(catalog,load_alias_config(ROOT/'config/entity-aliases.json'))
    return dict(settings=load_settings(project_root=ROOT,environ={'F1_LOG_DIR':str(tmp_path)}),
        index=index,catalog=catalog,understanding=InputUnderstanding(index,RuleClassifier()),
        retriever=VerifiedRetriever(),adapter=GroqAdapter(),driver=None)


def submit(app, text):
    messages = iter([text])
    with patch('f1_assistant.ui.application.chat_composer',side_effect=lambda **kw:(next(messages,None),'openai/gpt-oss-20b','openai/gpt-oss-120b','zero_shot')):
        app.run()


def test_reported_team_change_and_reliability_questions_render_answers(tmp_path):
    with patch('f1_assistant.ui.application.load_runtime',return_value=resources(tmp_path)):
        app = AppTest.from_file(str(ROOT/'app.py'),default_timeout=60).run()
        for text, template, expected in [
            ('Which drivers changed teams between 2020 and 2021?','season_team_changes','6 drivers changed'),
            ('How reliable was Williams between 2014 and 2021?','constructor_reliability','83.125%'),
        ]:
            submit(app,text)
            assert not app.exception
            turn = next(reversed(app.session_state['session'].turns.values()))
            assert turn.retrieval.template_id == template and turn.retrieval.status == 'success'
            markdown = ' '.join(item.value for item in app.markdown)
            assert expected in markdown and 'not implemented yet' not in markdown


def test_runtime_revision_refresh_preserves_conversation(tmp_path):
    revision = {'value':'before'}
    old, new = resources(tmp_path), resources(tmp_path)
    old['driver'] = MagicMock()
    with patch('f1_assistant.ui.application.runtime_revision',side_effect=lambda root:revision['value']), \
         patch('f1_assistant.ui.application.load_runtime',side_effect=[old,new]) as load:
        app = AppTest.from_file(str(ROOT/'app.py'),default_timeout=60).run()
        submit(app,'What is the weather forecast?')
        session = app.session_state['session']
        turn_ids = tuple(session.turns)
        revision['value']='after'
        app.run()
        assert not app.exception and load.call_count==2
        assert app.session_state['session'] is session and tuple(session.turns)==turn_ids
        old['driver'].close.assert_called_once()
