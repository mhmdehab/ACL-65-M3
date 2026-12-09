"""Capture QA facts once, or check frozen artifacts offline. No generation calls."""
import argparse
import json
from pathlib import Path

from neo4j import GraphDatabase
from f1_assistant.config import load_settings
from f1_assistant.evaluation.qa_gold import capture_gold, validate_capture, validate_dataset, file_hash, write_capture
from f1_assistant.retrieval.adapter import GraphRetriever

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--dataset', type=Path, default=ROOT/'evaluation/datasets/qa-integration-v1.json')
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--output', type=Path, help='New capture file; existing files are never overwritten')
    mode.add_argument('--check', type=Path, help='Validate existing capture offline, including code/source hashes')
    args = parser.parse_args()
    dataset = json.loads(args.dataset.read_text(encoding='utf-8'))
    validate_dataset(dataset)
    if args.check:
        capture = json.loads(args.check.read_text(encoding='utf-8'))
        validate_capture(dataset, capture)
        for name, expected in capture['provenance']['repository_sha256'].items():
            if file_hash(ROOT/name) != expected:
                raise SystemExit(f'Provenance file changed: {name}')
        print(f"Validated {len(dataset['cases'])} cases and {sum(e['snapshot'] is not None for e in capture['entries'])} frozen query snapshots offline.")
        return
    if args.output.exists():
        raise SystemExit('Output already exists; choose a new file to preserve frozen evidence')
    settings = load_settings(project_root=ROOT)
    s = settings.neo4j
    if s is None:
        raise SystemExit('Neo4j is not configured')
    files = ['src/f1_assistant/retrieval/templates.py','src/f1_assistant/retrieval/adapter.py',
             'src/f1_assistant/retrieval/extended_templates.py',
             'src/f1_assistant/contracts.py','src/f1_assistant/serialization.py',
             'src/f1_assistant/evaluation/qa_gold.py', 'scripts/capture_qa_gold.py']
    files += [f'Milestone 1/data/{name}.csv' for name in ('drivers','constructors','races','results','pit_stops','circuits','status')]
    provenance = dict(repository_sha256={name:file_hash(ROOT/name) for name in files},
        source_note='Facts come from live Neo4j templates. CSV hashes document the local source reference; they are not a full graph fingerprint.')
    with GraphDatabase.driver(s.uri, auth=(s.username,s.password), connection_timeout=10) as driver:
        def counts():
            with driver.session(database=s.database, default_access_mode='READ') as session:
                return session.execute_read(lambda tx: [tx.run('MATCH (n) RETURN count(n)').single()[0],
                    tx.run('MATCH ()-[r]->() RETURN count(r)').single()[0]])
        before = counts()
        capture = capture_gold(dataset, GraphRetriever(driver,database=s.database), provenance)
        if counts() != before:
            raise SystemExit('Graph counts changed during capture; no gold file written')
        provenance['graph_node_relationship_counts'] = before
    validate_capture(dataset,capture)
    write_capture(args.output,capture)
    print(f"Captured {sum(e['snapshot'] is not None for e in capture['entries'])} query snapshots from {len(dataset['cases'])} cases; conversation behavior is not yet executed.")


if __name__ == '__main__':
    main()
