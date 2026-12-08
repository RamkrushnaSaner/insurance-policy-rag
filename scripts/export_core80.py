"""Export the core-80 results of the SQL-table stages (v3.5, v3.6 and the v3.7 candidates): scores only, no policy text.

Each stage's saved answers are re-graded with this repository's checks and one answer-key file, so every stage is
graded the same way. Nothing is generated. ``<out_dir>`` gets ``per_question.csv`` (a row per question: its kind,
and for each stage whether it is fully correct, its critical issues and its first failing stage) and
``source.json`` (the sha256 of every input).

    python scripts/export_core80.py results/core80_stages \\
        --keys private/optima_secure_sqlrag_v1_core80_ground_truth.json \\
        --chunks data/policy_text_chunks_v35.json \\
        --stage v3.5=private/runs_v36_v35:v36_b --stage v3.6_fix1=private/runs_v36_fix1:v36_b ...

A stage is ``NAME=FOLDER:BATCH_PREFIX``. The folder holds ``all_records.json`` (``{"full": [records]}``, written by
the stage notebooks) and the batch run folders; the ``run.json`` of the batch folders whose names start with
``BATCH_PREFIX`` give the run dates and GPU (a stage folder can also hold another stage's reference batches).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import tempfile
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from policy_rag.corpus import load_corpus  # noqa: E402
from policy_rag.evaluation.checks import score_answer  # noqa: E402
from policy_rag.evaluation.testset import load_testset, norm_text  # noqa: E402


def sha256(path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def testset_items(keys: dict) -> dict:
    """The answer-key file as the loader's items (as the stage notebooks built them)."""
    items = []
    for t in sorted(keys["items"], key=lambda t: t["id"]):
        ev = t["evaluation"]
        item = {"id": t["id"], "split": "test", "type": t["pipeline"]["type"], "answerable": t["pipeline"]["answerable"],
                "paraphrase": t["pipeline"]["paraphrase"], "question": t["question"],
                "sections": t["supporting_evidence"]["sections"], "evidence": t["supporting_evidence"]["anchors"],
                "facts": ev["facts"], "reference": t["expected_answer"], "category": t["category"],
                "expected_behaviour": t["expected_behaviour"], "retrieval_method": t["retrieval_method"]}
        item.update({k: ev[k] for k in ("must_not", "absent_terms", "derived_figures") if ev.get(k)})
        item.update({k: v for k, v in (("polarity", ev.get("polarity")), ("expect_admit", ev.get("expect_admit") or None),
                                       ("ordered", ev.get("ordered") or None)) if v})
        items.append(item)
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
        json.dump({"name": keys["name"], "document": keys["document"], "items": items}, f)
    return load_testset(f.name).by_id


def grade(records: list, by_id: dict, corpus, doc_norm: str) -> dict:
    out = {}
    for rec in records:
        item = dict(by_id[rec["id"]])
        table_text = "\n".join(t for t in (rec.get("facts"), rec.get("table_evidence")) if t)
        doc = doc_norm + " " + norm_text(table_text) if table_text else doc_norm
        cand = (norm_text(" ".join([corpus.chunks[i].text for i in rec["candidates"]] + [table_text]))
                if rec.get("candidates") is not None and (rec.get("candidates") or table_text) else None)
        v = score_answer(item, rec["answer"], rec.get("context", ""), doc, rec.get("gen"),
                         rec.get("gate_route") or "answer", rec.get("error"), cand, None)
        out[rec["id"]] = v
    return out


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("out_dir")
    ap.add_argument("--keys", required=True, help="the core-80 answer-key file")
    ap.add_argument("--chunks", required=True, help="the chunk file the stages used")
    ap.add_argument("--stage", action="append", required=True, help="NAME=folder with all_records.json")
    args = ap.parse_args(argv)
    keys = json.loads(Path(args.keys).read_text(encoding="utf-8"))
    by_id = testset_items(keys)
    corpus = load_corpus([{"id": keys["document"], "chunks": args.chunks}])
    doc_norm = " ".join(norm_text(c.text) for c in corpus.chunks)

    rows = {t["id"]: {"id": t["id"], "category": t["category"], "expected_behaviour": t["expected_behaviour"],
                      "retrieval_method": t["retrieval_method"], "answerable": t["pipeline"]["answerable"],
                      "everyday_wording": t["pipeline"]["paraphrase"]} for t in keys["items"]}
    stages, inputs = [], []
    for spec in args.stage:
        name, _, rest = spec.partition("=")
        folder, _, prefix = rest.partition(":")
        folder = Path(folder)
        records = json.loads((folder / "all_records.json").read_text(encoding="utf-8"))["full"]
        if sorted(r["id"] for r in records) != sorted(rows):
            raise SystemExit(f"{name}: the records do not hold the 80 questions of the key file")
        for qid, v in grade(records, by_id, corpus, doc_norm).items():
            rows[qid][f"{name}_correct"] = bool(v["fully_correct"])
            rows[qid][f"{name}_critical"] = " ".join(v["critical"])
            rows[qid][f"{name}_first_stage"] = v.get("first_stage")
        runs = sorted(r for r in folder.glob("*/run.json") if r.parent.name.startswith(prefix))
        started = sorted(json.loads(p.read_text())["started"] for p in runs)
        gpus = sorted({json.loads(p.read_text()).get("environment", {}).get("gpu") for p in runs} - {None})
        stages.append({"stage": name, "batches": len(runs), "first_batch_started": started[0] if started else None,
                       "last_batch_started": started[-1] if started else None, "gpu": gpus,
                       "correct": sum(rows[q][f"{name}_correct"] for q in rows),
                       "critical": sum(bool(rows[q][f"{name}_critical"]) for q in rows)})
        inputs.append({"file": f"{folder.name}/all_records.json", "sha256": sha256(folder / "all_records.json")})
    inputs += [{"file": Path(args.keys).name, "sha256": sha256(args.keys)},
               {"file": Path(args.chunks).name, "sha256": sha256(args.chunks)}]
    out = Path(args.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    pd.DataFrame([rows[q] for q in sorted(rows)]).to_csv(out / "per_question.csv", index=False)
    source = {"exported_with": "scripts/export_core80.py",
              "testset": {"name": keys["name"], "answer_keys_version": keys.get("version"), "questions": len(rows),
                          "in_repository": False},
              "checks": "src/policy_rag/evaluation of this repository", "stages": stages, "inputs": inputs}
    (out / "source.json").write_text(json.dumps(source, indent=1) + "\n", encoding="utf-8")
    for s in stages:
        print(f"{s['stage']:14} {s['correct']}/80 fully correct, {s['critical']} with a critical error")


if __name__ == "__main__":
    main()
