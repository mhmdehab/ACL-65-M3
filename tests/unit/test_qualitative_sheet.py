"""Validation uses fictional fixture ratings, never the real review packets."""
import csv
import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("qualitative_sheet", ROOT/"scripts/qualitative_sheet.py")
sheet = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sheet)


def packet():
    return [dict(item_id="TEST-1", question="Read a fictional test card.",
                 answer="The model raises its estimate.\nA feature causes a real outcome.",
                 **{field:"" for field in sheet.RATING_FIELDS})]


def completed():
    return [dict(packet()[0], fluency_score="4",causal_language_flag="1",
                 fluency_reason="Fictional validation fixture.",
                 causal_quote="A feature causes a real outcome.")]


def test_valid_exact_quote_and_source_text():
    result=sheet.validate_ratings(packet(),completed())
    assert result["TEST-1"]["fluency_score"]=="4"


def test_compact_browser_ratings_recover_original_answers():
    compact=[{field:row[field] for field in sheet.COMPACT_FIELDS} for row in completed()]
    result=sheet.validate_ratings(packet(),compact)
    assert result["TEST-1"]["answer"]==packet()[0]["answer"]
    assert result["TEST-1"]["question"]==packet()[0]["question"]
    compact[0]["causal_quote"]="A statement not in the answer."
    with pytest.raises(ValueError,match="exact answer excerpt"):
        sheet.validate_ratings(packet(),compact)


def test_browser_prompt_is_self_contained():
    prompt=sheet.agent_prompt(2)
    assert "agent-2-ratings.csv" in prompt and "R2-" in prompt
    assert "fenced csv block" in prompt and "20 answers per reply" in prompt
    assert ".venv" not in prompt and "scripts/" not in prompt and "evaluation/" not in prompt
    assert ','.join(sheet.COMPACT_FIELDS) in prompt


def test_combining_browser_batches_restores_packet_order(tmp_path):
    issued=packet()+[dict(packet()[0],item_id="TEST-2",answer="A second fictional answer.")]
    packet_path=tmp_path/"packet.csv"
    sheet.write_csv(packet_path,sheet.PACKET_FIELDS,issued)
    first={field:completed()[0][field] for field in sheet.COMPACT_FIELDS}
    second=dict(first,item_id="TEST-2",causal_language_flag="0",causal_quote="")
    a,b=tmp_path/"part-a.csv",tmp_path/"part-b.csv"
    sheet.write_csv(a,sheet.COMPACT_FIELDS,[second])
    sheet.write_csv(b,sheet.COMPACT_FIELDS,[first])
    output=tmp_path/"ratings.csv"
    sheet.combine(packet_path,[a,b],output)
    result=sheet.load_ratings(output)
    assert [row['item_id'] for row in result]==['TEST-1','TEST-2']
    with pytest.raises(ValueError,match="duplicate"):
        sheet.combine(packet_path,[a,b,b],tmp_path/"duplicate.csv")
    with pytest.raises(ValueError,match="missing"):
        sheet.combine(packet_path,[a],tmp_path/"partial.csv")


@pytest.mark.parametrize("value",["", "0", "6", "4.5", "5 "])
def test_invalid_fluency_is_rejected(value):
    rows=completed();rows[0]["fluency_score"]=value
    with pytest.raises(ValueError,match="fluency"):
        sheet.validate_ratings(packet(),rows)


@pytest.mark.parametrize("value",["", "2", "yes"])
def test_invalid_causal_flag_is_rejected(value):
    rows=completed();rows[0]["causal_language_flag"]=value
    with pytest.raises(ValueError,match="causal flag"):
        sheet.validate_ratings(packet(),rows)


def test_missing_duplicate_and_foreign_ids_are_rejected():
    with pytest.raises(ValueError,match="missing"):
        sheet.validate_ratings(packet(),[])
    with pytest.raises(ValueError,match="duplicate"):
        sheet.validate_ratings(packet(),completed()*2)
    rows=completed();rows[0]["item_id"]="OTHER-RATER"
    with pytest.raises(ValueError,match="unexpected"):
        sheet.validate_ratings(packet(),rows)


@pytest.mark.parametrize("column",["question","answer"])
def test_rewriting_the_source_is_rejected(column):
    rows=completed();rows[0][column]+=" edited"
    with pytest.raises(ValueError,match="changed"):
        sheet.validate_ratings(packet(),rows)


def test_causal_quotes_cannot_be_fabricated_or_attached_to_zero():
    rows=completed();rows[0]["causal_quote"]="A fabricated causal statement."
    with pytest.raises(ValueError,match="exact answer excerpt"):
        sheet.validate_ratings(packet(),rows)
    rows=completed();rows[0]["causal_language_flag"]="0"
    with pytest.raises(ValueError,match="empty causal quote"):
        sheet.validate_ratings(packet(),rows)


def test_printing_an_inclusive_range():
    rows=packet()+[dict(packet()[0],item_id="TEST-2",answer="Second fictional answer.")]
    text=sheet.print_items(rows,start=2,stop=2)
    assert "ITEM 2/2 | TEST-2" in text and "Second fictional answer." in text
    assert "ITEM 1/2" not in text
    with pytest.raises(ValueError):sheet.print_items(rows,start=0)


def test_summary_preserves_disagreements():
    rows=[dict(rater1_fluency="3",rater2_fluency="5",rater1_causal="1",rater2_causal="0")]
    result=sheet.summarize(rows)
    assert result["rater1_mean_fluency"]==3 and result["rater2_mean_fluency"]==5
    assert result["paired_mean_fluency"]==4
    assert result["mean_absolute_fluency_difference"]==2
    assert result["causal_disagreements"]==1


def test_prepare_and_merge_complete_fictional_bundle(tmp_path):
    fields=["response_id","case_id","task","intent","question","model","style","status",
            "evidence_id","prompt_hash","answer","rubric","rater1_fluency","rater2_fluency",
            "rater1_causal","rater2_causal"]
    rows=[]
    for intent in range(10):
        for question in range(4):
            for model in range(3):
                for style in range(2):
                    row={field:"" for field in fields}
                    row.update(response_id=f"fixture-{intent}-{question}-{model}-{style}",
                               case_id=f"fixture-{intent}-{question}",task="qa",intent=f"fixture-{intent}",
                               question=f"Fictional question {intent}/{question}?",model=f"fictional-{model}",
                               style=f"style-{style}",status="generated",evidence_id="fictional-evidence",
                               prompt_hash="fictional-prompt",answer='Fictional answer with a comma, a quote " and a newline.\nSecond line.')
                    rows.append(row)
    source=tmp_path/"fictional-source.csv"
    sheet.write_csv(source,fields,rows)
    source_hash=sheet.file_digest(source)
    bundle=tmp_path/"fixture-bundle"
    sheet.prepare(source,bundle)
    packets=[]
    for rater in [1,2]:
        packet_path=bundle/f"agent-{rater}/packet.csv"
        issued=sheet.load_packet(packet_path)
        packets.append(issued)
        assert len(issued)==240 and all(not row[field] for row in issued for field in sheet.RATING_FIELDS)
        returned=[dict(row,fluency_score=str(rater+3),causal_language_flag="0",
                       fluency_reason="Fictional test rating.") for row in issued]
        if rater==2:
            returned=[{field:row[field] for field in sheet.COMPACT_FIELDS} for row in returned]
        sheet.write_csv(bundle/f"agent-{rater}/ratings.csv",sheet.PACKET_FIELDS if rater==1 else sheet.COMPACT_FIELDS,returned)
        upload_fields,upload=sheet.read_csv(bundle/f"agent-{rater}/browser-packet.csv")
        assert upload_fields==sheet.PACKET_FIELDS[:3] and len(upload)==240
        batch_paths=sorted((bundle/f"agent-{rater}/browser-batches").glob('*.txt'))
        assert len(batch_paths)==12
        for path in batch_paths:
            assert path.read_text(encoding='utf-8').count('ITEM ')==20
    assert {row["item_id"] for row in packets[0]}.isdisjoint({row["item_id"] for row in packets[1]})
    assert [row["question"] for row in packets[0]] != [row["question"] for row in packets[1]]
    assert "model" not in packets[0][0] and "style" not in packets[0][0]
    sheet.merge(bundle)
    summary=json.loads((bundle/"organizer/results/summary.json").read_text(encoding="utf-8"))
    assert summary["overall"]["n"]==240 and summary["overall"]["paired_mean_fluency"]==4.5
    assert len(summary["by_model_style"])==6 and len(summary["by_intent"])==10
    assert sheet.file_digest(source)==source_hash
    assert all(not row[field] for rater in [1,2]
               for row in sheet.load_packet(bundle/f"agent-{rater}/packet.csv") for field in sheet.RATING_FIELDS)
    with pytest.raises(FileExistsError):sheet.merge(bundle)
