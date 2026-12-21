"""Trilingual language, category, and urgency classifiers with security guardrails."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path

import joblib
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import FeatureUnion, Pipeline

from app.settings import BASE_DIR, load_settings

DATASET_PATH = BASE_DIR / "data" / "synthetic_tickets_600.jsonl"

SECURITY_GUARDRAIL_TERMS = (
    "hack",
    "hacked",
    "ransomware",
    "phishing",
    "breach",
    "हैक",
    "रैनसमवेयर",
    "फ़िशिंग",
    "হ্যাক",
    "র‍্যানসমওয়্যার",
    "ফিশিং",
)


@dataclass(frozen=True)
class ClassificationResult:
    language: str
    script: str
    category: str
    urgency: str
    confidence: float
    language_confidence: float
    category_confidence: float
    urgency_confidence: float


def detect_script(text: str) -> str:
    """Detect the dominant writing script in text."""
    devanagari = len(re.findall(r"[\u0900-\u097F]", text))
    bengali = len(re.findall(r"[\u0980-\u09FF]", text))
    latin = len(re.findall(r"[A-Za-z]", text))

    if devanagari > bengali and devanagari >= 3:
        return "Devanagari"
    if bengali > devanagari and bengali >= 3:
        return "Bengali"
    if latin > 0:
        return "Latin"
    return "Mixed"


def _build_text_pipeline(c_val: float = 4.0) -> Pipeline:
    features = FeatureUnion(
        [
            ("word", TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True)),
            ("char", TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5), sublinear_tf=True)),
        ]
    )
    return Pipeline(
        [
            ("features", features),
            ("clf", LogisticRegression(max_iter=1000, C=c_val)),
        ]
    )


def train_models_from_records(records: list[dict[str, str]]) -> dict[str, Pipeline]:
    """Train Latin-language, category, and urgency models from labelled ticket records."""
    texts = [f"{r['subject']} {r['body']}".strip() for r in records]
    categories = [r["category"] for r in records]
    urgencies = [r["urgency"] for r in records]

    latin_texts = [
        f"{r['subject']} {r['body']}".strip()
        for r in records
        if r["language"] in {"en", "hi-latn", "bn-latn"}
    ]
    latin_langs = [
        r["language"]
        for r in records
        if r["language"] in {"en", "hi-latn", "bn-latn"}
    ]

    latin_lang_clf = Pipeline(
        [
            ("tfidf", TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 5), sublinear_tf=True)),
            ("clf", LogisticRegression(max_iter=1000, C=4.0)),
        ]
    )
    latin_lang_clf.fit(latin_texts, latin_langs)

    category_clf = _build_text_pipeline(c_val=4.0)
    category_clf.fit(texts, categories)

    urgency_clf = _build_text_pipeline(c_val=4.0)
    urgency_clf.fit(texts, urgencies)

    return {
        "latin_lang": latin_lang_clf,
        "category": category_clf,
        "urgency": urgency_clf,
    }


def load_dataset(path: Path = DATASET_PATH) -> list[dict[str, str]]:
    """Load synthetic ticket records from JSONL."""
    return [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


class TicketClassifier:
    """Predicts language, script, category, urgency, and calibrated confidence."""

    def __init__(self, models: dict[str, Pipeline]) -> None:
        self.models = models

    @classmethod
    def from_bundle_or_train(cls, bundle_path: Path | None = None) -> "TicketClassifier":
        settings = load_settings()
        path = bundle_path or settings.model_artifact_path
        if path.exists():
            models = joblib.load(path)
            return cls(models)
        records = load_dataset()
        models = train_models_from_records(records)
        path.parent.mkdir(parents=True, exist_ok=True)
        joblib.dump(models, path)
        return cls(models)

    def predict(self, subject: str, body: str) -> ClassificationResult:
        """Classify a ticket's language, category, and urgency."""
        combined = f"{subject} {body}".strip()
        script = detect_script(combined)

        if script == "Devanagari":
            language = "hi"
            lang_conf = 0.99
        elif script == "Bengali":
            language = "bn"
            lang_conf = 0.99
        else:
            lang_probs = self.models["latin_lang"].predict_proba([combined])[0]
            lang_idx = int(lang_probs.argmax())
            language = str(self.models["latin_lang"].classes_[lang_idx])
            lang_conf = float(lang_probs[lang_idx])

        cat_probs = self.models["category"].predict_proba([combined])[0]
        cat_idx = int(cat_probs.argmax())
        category = str(self.models["category"].classes_[cat_idx])
        cat_conf = float(cat_probs[cat_idx])

        urg_probs = self.models["urgency"].predict_proba([combined])[0]
        urg_idx = int(urg_probs.argmax())
        urgency = str(self.models["urgency"].classes_[urg_idx])
        urg_conf = float(urg_probs[urg_idx])

        lowered = combined.lower()
        if any(term in lowered for term in SECURITY_GUARDRAIL_TERMS):
            category = "security_incident"
            urgency = "urgent"
            cat_conf = max(cat_conf, 0.95)
            urg_conf = max(urg_conf, 0.95)

        confidence = round(min(lang_conf, cat_conf), 2)

        return ClassificationResult(
            language=language,
            script=script,
            category=category,
            urgency=urgency,
            confidence=confidence,
            language_confidence=round(lang_conf, 2),
            category_confidence=round(cat_conf, 2),
            urgency_confidence=round(urg_conf, 2),
        )


_CLASSIFIER_CACHE: TicketClassifier | None = None


def get_classifier() -> TicketClassifier:
    """Return a cached TicketClassifier instance."""
    global _CLASSIFIER_CACHE
    if _CLASSIFIER_CACHE is None:
        _CLASSIFIER_CACHE = TicketClassifier.from_bundle_or_train()
    return _CLASSIFIER_CACHE
