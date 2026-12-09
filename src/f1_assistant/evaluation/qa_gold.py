"""QA fixtures and immutable query-derived gold capture (no LLM/classifier calls)."""
from collections import Counter
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import unicodedata

from f1_assistant.retrieval.templates import TEMPLATES, bind_template
from f1_assistant.serialization import to_json, to_json_value
from f1_assistant.contracts import IntentLabel


def digest(value):
    return hashlib.sha256(to_json(value).encode('utf-8')).hexdigest()


def file_hash(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def normalized_question(text):
    return re.sub(r'\W+', ' ', unicodedata.normalize('NFKC', text).casefold()).strip()


def validate_dataset(dataset):
    if dataset.get('schema_version') != 1 or not dataset.get('dataset_id'):
        raise ValueError('Unsupported QA dataset schema')
    cases = dataset['cases']
    if len(cases) < 40 or len({c['case_id'] for c in cases}) != len(cases):
        raise ValueError('Require at least 40 uniquely identified QA cases')
    direct = Counter()
    direct_questions = set()
    for case in cases:
        if case['kind'] not in ('direct', 'conversation') or not case['turns']:
            raise ValueError('Invalid QA case kind or empty turn sequence')
        state = case['starting_state']
        if set(state) != {'intent', 'parameters', 'pending'}:
            raise ValueError('Every case requires an explicit starting state')
        if state['intent'] is not None:
            bind_template(state['intent'], **state['parameters'])
        for turn in case['turns']:
            if not turn['message'].strip():
                raise ValueError('Empty QA message')
            expected = turn['expected']
            action = expected['action']
            if action == 'retrieve':
                bind_template(expected['template_id'], **expected['parameters'])
                if expected['retrieval_status'] not in ('success', 'no_data'):
                    raise ValueError('Gold capture cannot expect database errors')
            elif action not in ('clarify', 'refuse'):
                raise ValueError('Unsupported expected QA action')
        if case['kind'] == 'direct' and not case['tags']:
            if len(case['turns']) != 1 or case['turns'][0]['expected']['action'] != 'retrieve':
                raise ValueError('Direct benchmark case must have one retrieval turn')
            question = normalized_question(case['turns'][0]['message'])
            if question in direct_questions:
                raise ValueError('Duplicate direct benchmark question')
            direct_questions.add(question)
            template_id = case['turns'][0]['expected']['template_id']
            direct[str(IntentLabel(template_id)) if template_id != 'driver_statistics' else 'driver_season_summary'] += 1
    graph_intents = set(IntentLabel) - {IntentLabel.OUT_OF_SCOPE, IntentLabel.PODIUM_PREDICTION}
    if any(direct[t] < 4 for t in graph_intents):
        raise ValueError('Require four direct cases per retrieval intent')
    tags = {tag for case in cases for tag in case['tags']}
    if not {'ambiguity', 'missing_entity', 'followup', 'refusal', 'empty_data'} <= tags:
        raise ValueError('Missing required QA edge-case categories')
    if sum(bool(c['tags']) for c in cases) < 8:
        raise ValueError('Require at least eight additional edge cases')


def check_example_overlap(dataset, examples):
    """Exact normalized text guard; semantic overlap still requires review."""
    reserved = {normalized_question(t['message']) for c in dataset['cases'] for t in c['turns']}
    if reserved & {normalized_question(t) for t in examples}:
        raise ValueError('Reserved QA question overlaps development/prompt examples')


def capture_gold(dataset, retriever, provenance):
    validate_dataset(dataset)
    entries = []
    for case in dataset['cases']:
        for index, turn in enumerate(case['turns']):
            expected = turn['expected']
            entry = dict(case_id=case['case_id'], turn_index=index, expected_action=expected['action'],
                         behavioral_execution='not_run', snapshot=None, snapshot_sha256=None)
            if expected['action'] == 'retrieve':
                result = retriever.retrieve(expected['template_id'], **expected['parameters'])
                if result.status != expected['retrieval_status']:
                    # Never persist a failure as factual gold, and never echo provider exceptions.
                    raise ValueError(f"Unexpected retrieval status for {case['case_id']} turn {index}")
                snapshot = to_json_value(result)
                snapshot.pop('retrieval_id')  # Random run identity is not evidence content.
                entry.update(snapshot=snapshot, snapshot_sha256=digest(snapshot))
            entries.append(entry)
    return dict(schema_version=1, dataset_id=dataset['dataset_id'], dataset_sha256=digest(dataset),
        captured_at_utc=datetime.now(timezone.utc).isoformat(), provenance=provenance,
        execution_scope='Canonical retrieval only. Classification, entity resolution, conversation transitions and LLM answers were not executed.',
        entries=entries)


def validate_capture(dataset, capture):
    validate_dataset(dataset)
    if capture.get('schema_version') != 1 or capture.get('dataset_id') != dataset['dataset_id'] or capture['dataset_sha256'] != digest(dataset):
        raise ValueError('Gold dataset identity/hash mismatch')
    expected_keys = [(c['case_id'], i) for c in dataset['cases'] for i in range(len(c['turns']))]
    if [(e['case_id'], e['turn_index']) for e in capture['entries']] != expected_keys:
        raise ValueError('Gold entries missing, duplicated or reordered')
    turns = [t for c in dataset['cases'] for t in c['turns']]
    for entry, turn in zip(capture['entries'], turns, strict=True):
        expected = turn['expected']
        if entry['expected_action'] != expected['action'] or entry['behavioral_execution'] != 'not_run':
            raise ValueError('Invalid behavioral execution claim')
        snap = entry['snapshot']
        if expected['action'] != 'retrieve':
            if snap is not None or entry['snapshot_sha256'] is not None:
                raise ValueError('Clarification/refusal cannot have graph evidence')
            continue
        _, bound = bind_template(expected['template_id'], **expected['parameters'])
        if (snap is None or digest(snap) != entry['snapshot_sha256'] or
            snap['template_id'] != expected['template_id'] or snap['parameters'] != bound or
            snap['status'] != expected['retrieval_status']):
            raise ValueError('Invalid or altered gold evidence')


def write_capture(path, capture):
    """Exclusive creation protects frozen experiments from accidental overwrite."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('x', encoding='utf-8', newline='\n') as file:
        json.dump(capture, file, ensure_ascii=False, indent=2, allow_nan=False)
        file.write('\n')
