"""Measure Jev vs. the keyword baseline on hand-labeled data.

Usage:
  python evaluate.py data/expenses_labeled.csv
  python evaluate.py data/test_data_final.csv --definitions v0     # original wording
  python evaluate.py data/expenses_labeled.csv --mode fake          # free dry run, NOT a Jev result

This is the part that makes the project resume-worthy: real numbers.
"""
import argparse
import json
import time
from dataclasses import replace

import pandas as pd

from expense_categorizer.baseline import baseline_categorize
from expense_categorizer.config import Settings
from expense_categorizer.definitions import DEFINITIONS
from expense_categorizer.factory import build_service
from expense_categorizer.preprocessing import clean_note

parser = argparse.ArgumentParser()
parser.add_argument("path", nargs="?", default="data/expenses_labeled.csv")
parser.add_argument("--mode", choices=["jev", "fake"], default="jev", help="default jev: evaluating means the real model")
parser.add_argument("--definitions", choices=sorted(DEFINITIONS), help="category wording version (default from settings)")
parser.add_argument("--threshold", type=float, help="confidence threshold (default from settings)")
parser.add_argument("--out", help="results file (default results.csv, or results_fake.csv in fake mode)")
args = parser.parse_args()

settings = Settings.from_env()
settings = replace(
    settings,
    categorizer_mode=args.mode,
    definitions_version=args.definitions or settings.definitions_version,
    confidence_threshold=args.threshold if args.threshold is not None else settings.confidence_threshold,
)
out_path = args.out or ("results.csv" if args.mode == "jev" else "results_fake.csv")
service = build_service(settings)

print(f"Categorizer: {service.categorizer.describe()} | threshold {settings.confidence_threshold}")
if args.mode == "fake":
    print("FAKE MODE: these numbers are NOT Jev results.")

df = pd.read_csv(args.path)

rows = []
changed = 0
for _, r in df.iterrows():
    if clean_note(r["description"], settings.max_note_length) != r["description"]:
        changed += 1
    start = time.perf_counter()
    c = service.categorize(r["description"], r.get("amount"))
    latency_ms = (time.perf_counter() - start) * 1000
    rows.append({
        **r.to_dict(),
        "jev_category": c.output.category,
        "jev_confidence": c.output.confidence,
        "jev_final": c.final_category,
        "baseline": baseline_categorize(r["description"]),
        "latency_ms": latency_ms,
        # extra columns (other scripts ignore them): needed later to record real outputs
        "jev_probabilities": json.dumps(c.output.probabilities),
        "jev_recurring": c.output.recurring,
        "input_tokens": c.output.input_tokens,
        "output_tokens": c.output.output_tokens,
    })

res = pd.DataFrame(rows)
res.to_csv(out_path, index=False)

n = len(res)
jev_acc = (res.jev_category == res.true_category).mean()
base_acc = (res.baseline == res.true_category).mean()

# Of the transactions Jev was confident about, how many did it get right?
confident = res[res.jev_final != "needs_review"]
conf_acc = (confident.jev_category == confident.true_category).mean() if len(confident) else float("nan")

print(f"Transactions evaluated:      {n}")
print(f"Jev accuracy (all):          {jev_acc:.1%}")
print(f"Keyword baseline accuracy:   {base_acc:.1%}")
print(f"Jev coverage @ threshold:    {len(confident) / n:.1%} (rest sent to review)")
print(f"Jev accuracy on confident:   {conf_acc:.1%}")
print(f"Median latency per call:     {res.latency_ms.median():.0f} ms")
tokens = pd.to_numeric(res["input_tokens"], errors="coerce")
if tokens.notna().any():
    print(f"Billable input tokens:       {int(tokens.sum())} total, {tokens.mean():.0f} per call ({int(tokens.notna().sum())} calls)")
if changed:
    print(f"Note: cleaning changed the text of {changed} description(s) (extra spaces); check they match your data.")

print("\nMistakes to study (these teach you the most):")
print(res[res.jev_category != res.true_category][
    ["description", "true_category", "jev_category", "jev_confidence"]
].to_string(index=False))
