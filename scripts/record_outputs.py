"""Record ONE live Jev pass over the public synthetic files.

Safety design:
- The two input files are hard-coded. There is no argument that can point this
  script at your private data.
- Without --yes it is a dry run: it only prints the call count, the token
  estimate, and (if you pass a price) the cost estimate. Nothing is recorded.
- TYPESAFE_API_KEY comes from the environment and is never printed or saved.

Usage:
  python scripts/record_outputs.py
  python scripts/record_outputs.py --price-per-million-tokens 0.40
  python scripts/record_outputs.py --yes
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))  # let `python scripts/...` import the package

from expense_categorizer.categorizer.jev import JevCategorizer
from expense_categorizer.config import Settings
from expense_categorizer.definitions import get_definitions
from expense_categorizer.preprocessing import clean_amount, clean_note
DATA_DIR = ROOT / "data"
ALLOWED_FILES = ("expenses_labeled.csv", "sample_notes.csv")
TOKENS_PER_CALL = 660  # measured by the project owner, Dec 2026
OUT_PATH = ROOT / "recordings" / "synthetic_v2.json"


def _safe_rows(name):
    """Yield (line_no, description, amount_text, true_category) for an allowed file."""
    if name not in ALLOWED_FILES:
        raise SystemExit(f"Refusing to record {name!r}: only {list(ALLOWED_FILES)} are allowed.")
    path = (DATA_DIR / name).resolve()
    if not path.is_relative_to(DATA_DIR.resolve()):
        raise SystemExit(f"Refusing to record {name!r}: path escapes data/.")
    with open(path, newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        if not reader.fieldnames:
            raise SystemExit(f"{name} is empty.")
        columns = {c.strip().lower(): c for c in reader.fieldnames if c}
        label_col = columns.get("description") or columns.get("label")
        if label_col is None:
            raise SystemExit(f"{name} has no 'description' column.")
        amount_col = columns.get("amount")
        truth_col = columns.get("true_category")
        for line_no, row in enumerate(reader, start=2):
            yield line_no, row.get(label_col), (row.get(amount_col) or "") if amount_col else "", \
                row.get(truth_col) if truth_col else None


def _parse_amount(text, where):
    text = (text or "").strip()
    if not text:
        return None
    try:
        return float(text)
    except ValueError:
        raise SystemExit(f"{where}: amount {text!r} is not a number.") from None


def main():
    parser = argparse.ArgumentParser(description="Record one live Jev pass (or dry-run it).")
    parser.add_argument("--yes", action="store_true", help="Actually call the live model.")
    parser.add_argument("--price-per-million-tokens", type=float, default=None,
                        help="Price per 1M INPUT tokens from TypeSafe's pricing page.")
    args = parser.parse_args()

    rows = [(name, line_no, desc, amt, truth)
            for name in ALLOWED_FILES
            for (line_no, desc, amt, truth) in _safe_rows(name)]
    calls = len(rows)
    estimate = calls * TOKENS_PER_CALL
    print(f"Files: {', '.join(ALLOWED_FILES)} (inside data/ only)")
    print(f"Calls: {calls}")
    print(f"Estimated input tokens: {estimate} ({calls} x {TOKENS_PER_CALL})")
    if args.price_per_million_tokens is not None:
        cost = estimate / 1_000_000 * args.price_per_million_tokens
        print(f"Estimated cost: ${cost:.4f} at ${args.price_per_million_tokens}/1M input tokens")
    else:
        print("Estimated cost: unknown (pass --price-per-million-tokens N to compute it)")

    if not args.yes:
        print("Dry run only. Re-run with --yes to spend credits and record.")
        return

    if not os.getenv("TYPESAFE_API_KEY"):
        raise SystemExit("TYPESAFE_API_KEY is not set. Set it in this terminal, then re-run with --yes.")

    settings = Settings.from_env()
    categorizer = JevCategorizer(
        model=settings.jev_model,
        definitions=get_definitions(settings.definitions_version),
        definitions_version=settings.definitions_version,
    )
    print(f"Recording with {categorizer.describe()} | threshold {settings.confidence_threshold}")
    items = []
    for i, (name, line_no, desc, amt_text, truth) in enumerate(rows, start=1):
        where = f"{name}:{line_no}"
        try:
            note = clean_note(desc, settings.max_note_length)
            amount = clean_amount(_parse_amount(amt_text, where))
        except SystemExit:
            raise
        except Exception as exc:
            raise SystemExit(f"{where}: bad input ({exc}). Nothing was recorded.") from None
        try:
            out = categorizer.categorize(note, amount)
        except Exception as exc:
            raise SystemExit(f"{where}: model call failed ({exc}). Nothing was recorded.") from None
        items.append({
            "note": note, "amount": amount,
            "true_category": truth,  # copied for scoring; never sent to the model
            "category": out.category, "confidence": out.confidence,
            "probabilities": out.probabilities, "recurring": out.recurring,
            "input_tokens": out.input_tokens, "output_tokens": out.output_tokens,
        })
        print(f"[{i}/{calls}] {note[:45]!r} -> {out.category} {out.confidence:.2f} "
              f"({out.input_tokens} in)")
        time.sleep(0.2)

    total_in = sum(t for t in (it["input_tokens"] for it in items) if t is not None)
    missing = sum(1 for it in items if it["input_tokens"] is None)
    doc = {
        "model": settings.jev_model,
        "definitions_version": settings.definitions_version,
        "threshold": settings.confidence_threshold,
        "source_files": [f"data/{n}" for n in ALLOWED_FILES],
        "recorded_at": datetime.now(timezone.utc).isoformat(),
        "total_calls": calls,
        "total_input_tokens": total_in,
        "items": items,
    }
    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUT_PATH.write_text(json.dumps(doc, indent=2), encoding="utf-8")
    print(f"Wrote {OUT_PATH.relative_to(ROOT)}: {calls} calls, {total_in} reported input tokens.")
    if missing:
        print(f"Warning: {missing} calls reported no usage; the total is a lower bound.")
    if args.price_per_million_tokens is not None:
        print(f"Actual cost: ${total_in / 1_000_000 * args.price_per_million_tokens:.4f}")


if __name__ == "__main__":
    main()
