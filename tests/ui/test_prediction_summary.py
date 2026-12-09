from streamlit.testing.v1 import AppTest
import pytest


@pytest.mark.parametrize('finish, scenario', [(2, 'historical'), (2, 'hypothetical'), (None, 'hypothetical')])
def test_actual_finish_is_fourth_summary_card(finish, scenario):
    def render(finish, scenario):
        from types import SimpleNamespace as NS
        from unittest.mock import patch
        import matplotlib.pyplot as plt
        from f1_assistant.ui.rendering import prediction_result

        request = NS(scenario=scenario, model_id=NS(value='test-model'), features=())
        result = NS(request=request, probability=.35, threshold=.235, predicted_podium=True, explanation=None)
        turn = NS(validation_issues=(), prediction=result, llm_results=None,
                  deterministic_answer='Explanation', supporting_retrievals=None,
                  observed_outcome=NS(actual_finish=finish) if finish else None)
        with patch('f1_assistant.ui.rendering.waterfall', return_value=plt.figure()):
            prediction_result(turn)

    app = AppTest.from_function(render, args=(finish, scenario)).run()
    assert not app.exception
    html = next(m.value for m in app.markdown if 'class="prediction-summary"' in m.value)
    assert html.count('class="prediction-summary-row"') == 4
    assert html.index('Saved threshold') < html.index('Actual finish') < html.index('class="prediction-chart"')
    if finish:
        assert '<strong>P2</strong>' in html
        assert 'Original race result; not affected by input edits.' in html
    else:
        assert '<strong>—</strong>' in html
        assert 'No recorded finish for this scenario.' in html
    assert not app.info  # The actual result is in the overview, without a duplicate below it.
