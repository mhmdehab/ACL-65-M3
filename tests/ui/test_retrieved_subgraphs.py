"""The evidence expander exposes graphs as a drawing, tables and statements."""
from streamlit.testing.v1 import AppTest
import pytest


@pytest.mark.parametrize('event_label', ['Result', 'Qualifying', 'PitStop'])
def test_trace_displays_retrieved_graph_in_all_required_formats(event_label):
    def render(event_label):
        from f1_assistant.contracts import (
            EvidenceNode, EvidenceEdge, EvidenceGraph, RetrievalResult, RetrievalScope,
        )
        from f1_assistant.ui.rendering import trace
        graph = EvidenceGraph(nodes=(
            EvidenceNode(key='event:1', labels=(event_label,), properties={'position': 1}),
            EvidenceNode(key='driver:1', labels=('Driver',), properties={'surname': 'Example'}),
        ), edges=(EvidenceEdge(key='edge:1', source='event:1', target='driver:1', relationship='BY_DRIVER'),))
        result = RetrievalResult(retrieval_id='test', template_id='test', query='RETURN $value',
            parameters={'value': 1}, status='success', rows=({'Driver': 'Example'},), graph=graph,
            scope=RetrievalScope(requested=None, description='Test scope', coverage_start=None,
                coverage_end=None, observation_count=1,
                notes=('The subgraph shows one representative entry.',)))
        trace(result)

    app = AppTest.from_function(render, args=(event_label,)).run()
    assert not app.exception
    assert app.expander[0].label == 'Evidence & query'
    assert len(app.get('image')) == 1
    assert len(app.dataframe) == 3  # Raw rows, nodes, edges.
    assert any('representative entry' in c.value for c in app.caption)
    assert any(f'({event_label} event:1)-[:BY_DRIVER]->(Driver driver:1)' in c.value for c in app.code)
    assert any(c.language == 'cypher' for c in app.code)
