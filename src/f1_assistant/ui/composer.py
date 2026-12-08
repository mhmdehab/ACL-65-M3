"""Native Streamlit component bridge; submissions use the existing chat controller."""
from pathlib import Path
from uuid import uuid4

import streamlit as st
from streamlit.components.v2 import component

from f1_assistant.contracts import LLMModelId

ASSETS = Path(__file__).with_name('assets')


def chat_composer(*, latest_reply_id=None):
    # Read assets on reruns so a running server does not retain import-time JS.
    _composer = component(
        'race_composer',
        html='<div class="composer-root"></div>',
        css=(ASSETS / 'composer.css').read_text(encoding='utf-8'),
        js=(ASSETS / 'composer-template.js').read_text(encoding='utf-8').replace('export function', 'function')
           + (ASSETS / 'composer.js').read_text(encoding='utf-8'),
    )
    models = [m.value for m in LLMModelId]
    result = _composer(key='race_input', data={
        'instance': st.session_state.setdefault('composer_instance', str(uuid4())),
        'latest_reply_id': latest_reply_id,
        'a': st.session_state.get('model_a', models[0]),
        'b': st.session_state.get('model_b', models[1]),
        'mode': st.session_state.get('chat_style', 'zero_shot'),
        'models': [dict(id=m, name=m.split('/', 1)[-1]) for m in models],
    }, on_submission_change=lambda: None)
    submission = result.submission
    settings = submission
    if settings and settings.get('a') in models and settings.get('b') in models and settings['a'] != settings['b'] and settings.get('mode') in ('zero_shot', 'few_shot'):
        st.session_state.update(model_a=settings['a'], model_b=settings['b'], chat_style=settings['mode'])
    else:
        submission = None
    return (submission.get('text') if submission and isinstance(submission.get('text'), str) and submission['text'].strip() else None,
            st.session_state.get('model_a', models[0]), st.session_state.get('model_b', models[1]),
            st.session_state.get('chat_style', 'zero_shot'))
