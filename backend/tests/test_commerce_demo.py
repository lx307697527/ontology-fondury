from app.modules.services.templates import catalog
from eval.commerce_demo import run
from eval.run_eval import load_samples, match_expected


def test_commerce_samples():
    samples = load_samples("commerce")
    assert len(samples) == len({s["id"] for s in samples}) == 20
    names = {t.name for t in catalog()["health-commerce"].object_types}
    for sample in samples:
        assert not match_expected(names, sample["expected_object_types"])[1]


def test_demo():
    case = run()
    assert case["edges"] == ["contains_ingredient", "promotes"]
    assert "广告法" in case["policy"]
    assert case["report"]["conclusion"] == "需人工复核"
    assert [(f["rule"], f.get("origin")) for f in case["report"]["findings"]] == [
        ("absolute", "script.txt:3"), ("medical", "script.txt:4"), ("missing_evidence", None)]
