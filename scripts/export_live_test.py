"""Export a live-system test run (notebooks/live_system_test_medium50.ipynb) as scores only, with no policy text.

    python scripts/export_live_test.py results/live_test_medium50 \\
        --run private/live_test_medium50/full_run \\
        --questions private/optima_secure_medium50_v1_pipeline.json \\
        --answer-keys private/optima_secure_medium50_v1_ground_truth.json

``--run`` is the notebook's results folder: ``graded_records.json`` (the project's grader on the answers, with HHEM
groundedness), ``live_answers.jsonl`` (the timed live run), ``graded/run.json``, ``answer_cache.jsonl`` and the
database fingerprints. ``<out_dir>`` gets ``per_question.csv`` (a row per question: verdict, retrieval, SQL step,
timings, tokens; no question, answer or context text) and ``source.json`` (the sha256 of every input). Nothing is
generated or re-scored: every value is read from the run files.
"""
from __future__ import annotations

import argparse
import decimal
import hashlib
import json
import re
from pathlib import Path

import pandas as pd

STAGES = {"retrieve": "search_s", "sql": "sql_step_s", "rerank": "rerank_s", "answer": "answer_s"}


def sha256(path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def indian(n: int) -> str:
    s = str(abs(int(n)))
    if len(s) <= 3:
        return s
    head, parts = s[:-3], []
    while len(head) > 2:
        parts.insert(0, head[-2:])
        head = head[:-2]
    return ",".join([head] + parts + [s[-3:]])


def value_pattern(value) -> re.Pattern:
    """A table value as the SQL step prints it: 17350 as 17,350 or 17350, 50.0 as 50 or 50.00 (as in the notebook)."""
    d = decimal.Decimal(str(value)).normalize()
    whole, _, frac = format(d, "f").partition(".")
    n = int(whole)
    forms = sorted({whole, f"{n:,}", indian(n)}, key=len, reverse=True)
    tail = (r"\." + re.escape(frac) + "0*") if frac else r"(?:\.0+)?"
    return re.compile(r"(?<![\d,.])(?:" + "|".join(re.escape(f) for f in forms) + ")" + tail + r"(?![\d,]*\d)")


def read_jsonl(path) -> dict:
    out = {}
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        try:
            rec = json.loads(line)
            out[rec["id"]] = rec
        except (json.JSONDecodeError, KeyError, TypeError):
            pass
    return out


def row(t: dict, r: dict, lv: dict) -> dict:
    v, ret, g, s = r.get("verdict") or {}, r.get("retrieval") or {}, r.get("grounding") or {}, r.get("sql") or {}
    cells = t["supporting_evidence"].get("sql_cells") or []
    facts = r.get("facts") or ""
    found = [bool(value_pattern(c["value"]).search(facts)) for c in cells]
    derived = [value for _, value in t["evaluation"].get("derived_figures") or []]
    nodes, al = lv.get("nodes") or {}, lv.get("answer_llm") or {}
    timed = {col: nodes.get(node) for node, col in STAGES.items()}
    return {
        "id": t["id"], "group": t["stratum"], "category": t["category"], "type": r["type"],
        "everyday_wording": r["paraphrase"], "fully_correct": bool(v.get("fully_correct")),
        "critical": " ".join(v.get("critical") or []), "first_failing_stage": v.get("first_stage"),
        "issue_kinds": " ".join(sorted({x["kind"] for x in v.get("issues", [])})),
        "key_fact_recall": v.get("fact_recall"), "refused": bool(v.get("refused")), "gate": r.get("gate_route"),
        "top_rerank_score": r.get("top_score"), "search_recall": ret.get("search_recall"),
        "context_recall": ret.get("context_recall"), "mrr10": ret.get("mrr10"),
        "context_precision": ret.get("context_precision"), "key_facts_in_context": ret.get("facts_in_context"),
        "context_tokens": r.get("context_tokens"), "sql_status": s.get("status"), "sql_replies": s.get("attempts"),
        "expected_values": len(cells), "expected_values_in_rows": sum(found) if cells else None,
        "expected_values_read": (all(found) or bool(derived) and all(value_pattern(x).search(facts) for x in derived))
        if cells else None,
        "groundedness_hhem": g.get("groundedness"),
        "hhem_flagged": g.get("hallucinated") if g.get("groundedness") is not None else None,
        "seconds": lv["seconds"], **{k: round(x, 3) if x is not None else None for k, x in timed.items()},
        "other_s": round(max(lv["seconds"] - sum(x or 0.0 for x in timed.values()), 0.0), 3),
        "sql_model_s": round(sum(a.get("seconds") or 0 for a in lv.get("sql_llm") or []), 2),
        "answer_model_s": al.get("seconds"), "prompt_tokens": al.get("prompt_tokens"),
        "think_tokens": al.get("think_tokens"), "answer_tokens": al.get("answer_tokens"),
        "new_tokens": al.get("new_tokens"), "thinking_forced": al.get("thinking_forced"),
        "hit_length_limit": al.get("hit_limit"), "timed_fresh": bool(lv.get("fresh")),
        "peak_gpu_gb": lv.get("peak_gpu_gb"), "error": bool(lv.get("error") or r.get("error")),
        "graded_answer_identical_to_live": r.get("answer") == lv.get("answer"),
    }


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("out_dir")
    ap.add_argument("--run", required=True, help="the notebook's results folder (full_run)")
    ap.add_argument("--questions", required=True, help="the question file the run used")
    ap.add_argument("--answer-keys", required=True, help="the answer-key file the run used")
    args = ap.parse_args(argv)
    run, out = Path(args.run), Path(args.out_dir)
    graded = json.loads((run / "graded_records.json").read_text(encoding="utf-8"))
    live = read_jsonl(run / "live_answers.jsonl")
    keys = {t["id"]: t for t in json.loads(Path(args.answer_keys).read_text(encoding="utf-8"))["items"]}
    questions = json.loads(Path(args.questions).read_text(encoding="utf-8"))
    records = {r["id"]: r for r in graded["records"]}
    ids = [q["id"] for q in questions["items"]]
    if set(ids) != set(records) or set(ids) != set(live) or set(ids) != set(keys):
        raise SystemExit("the run, the questions and the answer keys do not hold the same questions")
    out.mkdir(parents=True, exist_ok=True)
    pd.DataFrame([row(keys[i], records[i], live[i]) for i in ids]).to_csv(out / "per_question.csv", index=False)

    meta = graded["run"]
    inputs = [{"file": f"full_run/{name}", "sha256": sha256(run / name)}
              for name in ("graded_records.json", "live_answers.jsonl", "graded/run.json", "answer_cache.jsonl",
                           "fingerprint_before.json", "fingerprint_after.json") if (run / name).exists()]
    inputs += [{"file": Path(args.questions).name, "sha256": sha256(args.questions)},
               {"file": Path(args.answer_keys).name, "sha256": sha256(args.answer_keys)}]
    before = json.loads((run / "fingerprint_before.json").read_text())
    after_file = run / "fingerprint_after.json"
    after = json.loads(after_file.read_text()) if after_file.exists() else None
    source = {
        "exported_with": "scripts/export_live_test.py", "notebook": "notebooks/live_system_test_medium50.ipynb",
        "system": {"commit": before["code"]["head"], "config": meta["environment"]["config_source"],
                   "config_fingerprint": meta["environment"]["config_fingerprint"]},
        "testset": {"name": meta["testset"], "version": meta["testset_version"], "questions": len(ids),
                    "in_repository": False},
        "chunk_sha256": meta["chunk_sha256"], "models": meta["models"],
        "environment": {k: meta["environment"].get(k) for k in ("gpu", "python", "packages")},
        "live_run": {"first_answer": min(lv["finished"] for lv in live.values()),
                     "last_answer": max(lv["finished"] for lv in live.values())},
        "graded": graded["graded"], "grounding_model": graded.get("grounding_model"),
        "grounding_revision": graded.get("grounding_revision"),
        "database_fingerprint": {"before": before["taken"], "after": after["taken"] if after else None,
                                 "unchanged": (before["database"] == after["database"]) if after else None},
        "inputs": inputs,
    }
    (out / "source.json").write_text(json.dumps(source, indent=1) + "\n", encoding="utf-8")
    print(f"{out}: per_question.csv ({len(ids)} questions), source.json ({len(inputs)} inputs)")


if __name__ == "__main__":
    main()
