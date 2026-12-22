"""Score extraction against pinned CODEOWNERS lines without writing application data."""
import argparse
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

from app.config import get_settings
from app.modules.services.llm import LLM, PROMPT_VERSION

ROOT = Path(__file__).parent
SCHEMA = """CODEOWNERS 每行首列为路径模式，其余列为所有负责人。保留路径、大小写及 @ 前缀。
object_types:
- path: 路径模式
- owner: 用户或团队
link_types:
- owned_by: path -> owner"""


def facts(sample, prediction):
    path = sample["path"]
    objects = {("path", path)} | {("owner", name) for name in sample["owners"]}
    links = {(path, "owned_by", name) for name in sample["owners"]}
    predicted_objects = {(o["type"], o["title"]) for o in prediction["objects"]}
    predicted_links = {(e["source_title"], e["link_type"], e["target_title"])
                       for e in prediction["links"]}
    return {"objects": (objects, predicted_objects), "links": (links, predicted_links)}


def evaluate(samples, model):
    results = []
    totals = {key: dict(tp=0, fp=0, fn=0) for key in ("objects", "links")}
    for sample in samples:
        row = {"id": sample["id"], "ok": True}
        try:
            prediction = model.extract_instances(sample["text"], SCHEMA)
            pairs = facts(sample, prediction)
        except Exception as exc:
            row.update(ok=False, error=type(exc).__name__)
            pairs = facts(sample, {"objects": [], "links": []})
        for key, (expected, actual) in pairs.items():
            missing, extra = expected - actual, actual - expected
            row[key] = dict(missing=sorted(missing, key=str), extra=sorted(extra, key=str))
            if missing or extra:
                row["ok"] = False
            totals[key]["tp"] += len(expected & actual)
            totals[key]["fp"] += len(extra)
            totals[key]["fn"] += len(missing)
        results.append(row)
    for counts in totals.values():
        tp = counts["tp"]
        counts["precision"] = tp / (tp + counts["fp"] or 1)
        counts["recall"] = tp / (tp + counts["fn"] or 1)
    return dict(model=model.model_label, prompt_version=PROMPT_VERSION, metrics=totals,
                pass_rate=sum(r["ok"] for r in results) / len(results), results=results)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--baseline", type=Path)
    args = parser.parse_args()
    if get_settings().llm_api_key in ("", "sk-xxx"):
        parser.error("请先配置 LLM_API_KEY")
    samples = [json.loads(line) for line in (ROOT / "ownership.jsonl").read_text().splitlines()]
    fingerprint = hashlib.sha256(json.dumps([SCHEMA, samples], sort_keys=True).encode()).hexdigest()
    if args.baseline:
        previous = json.loads(args.baseline.read_text())
        if previous.get("dataset_sha256") != fingerprint:
            parser.error("基准样本或评估规则不一致")
    report = evaluate(samples, LLM())
    report["dataset_sha256"] = fingerprint
    now = datetime.now(timezone.utc)
    report["ran_at"] = now.isoformat()
    if args.baseline:
        report["baseline_model"] = previous["model"]
        report["pass_rate_delta"] = report["pass_rate"] - previous["pass_rate"]
    target = ROOT / "reports" / f"instances-{now:%Y%m%dT%H%M%S%fZ}.json"
    target.parent.mkdir(exist_ok=True)
    target.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf8")
    print(target, report["pass_rate"], report["metrics"])
    if any("error" in row for row in report["results"]):
        raise SystemExit("部分样本调用或解析失败，详见报告")


if __name__ == "__main__":
    main()
