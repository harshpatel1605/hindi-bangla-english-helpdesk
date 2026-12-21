"""Train trilingual classifiers, run 5-fold stratified CV, and output per-language accuracy."""

from __future__ import annotations

import json
from collections import defaultdict
from pathlib import Path

import joblib
from sklearn.model_selection import StratifiedKFold

from app.classifier import (
    TicketClassifier,
    load_dataset,
    train_models_from_records,
)
from app.settings import BASE_DIR, load_settings

LANGUAGES = ["en", "hi", "hi-latn", "bn", "bn-latn"]


def evaluate_cross_validation(records: list[dict[str, str]], n_splits: int = 5) -> dict[str, dict[str, float | int]]:
    """Evaluate language, category, and urgency accuracy per language via 5-fold CV."""
    strata = [f"{r['language']}|{r['category']}" for r in records]
    skf = StratifiedKFold(n_splits=n_splits, shuffle=True, random_state=42)

    stats: dict[str, dict[str, int]] = defaultdict(
        lambda: {"total": 0, "lang_ok": 0, "cat_ok": 0, "urg_ok": 0}
    )

    for train_idx, test_idx in skf.split(records, strata):
        train_records = [records[i] for i in train_idx]
        test_records = [records[i] for i in test_idx]

        models = train_models_from_records(train_records)
        clf = TicketClassifier(models)

        for row in test_records:
            pred = clf.predict(row["subject"], row["body"])
            lang = row["language"]
            stats[lang]["total"] += 1
            stats[lang]["lang_ok"] += int(pred.language == row["language"])
            stats[lang]["cat_ok"] += int(pred.category == row["category"])
            stats[lang]["urg_ok"] += int(pred.urgency == row["urgency"])

    report: dict[str, dict[str, float | int]] = {}
    tot_n = tot_lang = tot_cat = tot_urg = 0

    for lang in LANGUAGES:
        s = stats[lang]
        n = s["total"]
        tot_n += n
        tot_lang += s["lang_ok"]
        tot_cat += s["cat_ok"]
        tot_urg += s["urg_ok"]
        report[lang] = {
            "count": n,
            "language_accuracy": round(100.0 * s["lang_ok"] / n, 2),
            "category_accuracy": round(100.0 * s["cat_ok"] / n, 2),
            "urgency_accuracy": round(100.0 * s["urg_ok"] / n, 2),
        }

    report["overall"] = {
        "count": tot_n,
        "language_accuracy": round(100.0 * tot_lang / tot_n, 2),
        "category_accuracy": round(100.0 * tot_cat / tot_n, 2),
        "urgency_accuracy": round(100.0 * tot_urg / tot_n, 2),
    }
    return report


def write_accuracy_markdown(report: dict[str, dict[str, float | int]], out_path: Path) -> None:
    """Write human-readable per-language accuracy table to docs/ACCURACY.md."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        "# Per-Language Classifier Accuracy (5-Fold Stratified CV on 600 Tickets)",
        "",
        "| Language | Tickets | Language Acc (%) | Category Acc (%) | Urgency Acc (%) |",
        "| --- | ---: | ---: | ---: | ---: |",
    ]
    for key in [*LANGUAGES, "overall"]:
        row = report[key]
        label = "**Overall**" if key == "overall" else f"`{key}`"
        lines.append(
            f"| {label} | {row['count']} | {row['language_accuracy']:.2f}% | "
            f"{row['category_accuracy']:.2f}% | {row['urgency_accuracy']:.2f}% |"
        )
    lines.append("")
    out_path.write_text("\n".join(lines), encoding="utf-8")


def main() -> None:
    records = load_dataset()
    report = evaluate_cross_validation(records, n_splits=5)

    settings = load_settings()
    models = train_models_from_records(records)
    settings.model_artifact_path.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(models, settings.model_artifact_path)

    eval_json_path = BASE_DIR / "data" / "eval_report.json"
    eval_json_path.write_text(json.dumps(report, indent=2), encoding="utf-8")

    md_path = BASE_DIR / "docs" / "ACCURACY.md"
    write_accuracy_markdown(report, md_path)

    print("Saved model bundle:", settings.model_artifact_path)
    print(md_path.read_text(encoding="utf-8"))


if __name__ == "__main__":
    main()
