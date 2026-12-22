import json
from unittest.mock import Mock

import pytest

from eval.score_instances import ROOT, evaluate


def test_gold_and_exact_matches():
    samples = [json.loads(line) for line in (ROOT / "ownership.jsonl").read_text().splitlines()]
    assert len({s["id"] for s in samples}) == len(samples) == 20
    assert len({s["source"] for s in samples}) == 2
    predictions = []
    for sample in samples:
        path, *owners = sample["text"].split()
        assert sample["path"] == path and set(sample["owners"]) == set(owners)
        predictions.append(dict(
            objects=[dict(type="path", title=path)] + [dict(type="owner", title=x) for x in owners],
            links=[dict(source_title=path, link_type="owned_by", target_title=x) for x in owners],
        ))
    model = Mock(model_label="fixture")
    model.extract_instances.side_effect = predictions
    report = evaluate(samples, model)
    assert report["pass_rate"] == 1
    assert report["metrics"]["links"]["precision"] == 1


def test_extra_duplicate_reverse_and_timeout():
    sample = dict(id="one", path="a", owners=["@b"], text="a @b")
    model = Mock(model_label="fixture")
    model.extract_instances.side_effect = [
        dict(objects=[dict(type="path", title=x) for x in ["a", "a", "wrong"]],
             links=[dict(source_title="@b", link_type="owned_by", target_title="a")]),
        TimeoutError("private detail"),
    ]
    result = evaluate([sample, dict(sample, id="two")], model)
    assert result["metrics"]["objects"]["precision"] == pytest.approx(0.5)
    assert result["metrics"]["objects"]["recall"] == pytest.approx(0.25)
    assert result["metrics"]["links"]["fp"] == 1
    assert result["metrics"]["links"]["fn"] == 2
    assert result["results"][1]["error"] == "TimeoutError"
    assert result["pass_rate"] == 0


def test_cli_baseline(tmp_path, monkeypatch):
    from eval import score_instances as scorer

    (tmp_path / "ownership.jsonl").write_bytes((ROOT / "ownership.jsonl").read_bytes())
    monkeypatch.setattr(scorer, "ROOT", tmp_path)
    monkeypatch.setattr(scorer, "get_settings", lambda: Mock(llm_api_key="fixture"))
    model = Mock(model_label="fixture-v1")
    model.extract_instances.return_value = {"objects": [], "links": []}
    monkeypatch.setattr(scorer, "LLM", lambda: model)
    monkeypatch.setattr("sys.argv", ["score_instances"])
    scorer.main()
    baseline, = (tmp_path / "reports").glob("*.json")
    monkeypatch.setattr("sys.argv", ["score_instances", "--baseline", str(baseline)])
    model.model_label = "fixture-v2"
    scorer.main()
    current, = set((tmp_path / "reports").glob("*.json")) - {baseline}
    report = json.loads(current.read_text())
    assert report["baseline_model"] == "fixture-v1"
    assert report["pass_rate_delta"] == 0
    monkeypatch.setattr(scorer, "SCHEMA", "different")
    with pytest.raises(SystemExit):
        scorer.main()
    assert model.extract_instances.call_count == 40
