# Changelog

All notable changes to the **Hindi, Bangla and English Helpdesk** project are documented in this file.

## [1.0.0] - 2026-12-24 (Day 5)
### Added
- `README.md` with install, configure, use, troubleshoot, and uninstall instructions.
- `CHANGELOG.md` and `docs/REPLY_REVIEW.md` documenting the 20-sample Hindi/Bangla drafted reply tone review.
- Versioned release artifact (`hindi-bangla-english-helpdesk-v1.0.0.zip`) verified with a clean-machine install test.

## [0.4.0] - 2026-12-23 (Day 4)
### Added
- One-command installer (`install.sh`) and idempotent demo seeder (`scripts/seed_demo.py`).
- Agent/Admin authentication and role-based access control (`app/auth.py`, `users` table, `/login`, `/logout`).
- Sliding-window IP rate limiter (`app/rate_limit.py`) and strict input validation on public ticket endpoints.
- Day 4 test suite (`tests/test_day4.py`) bringing total automated tests to 21 passing.

## [0.3.0] - 2026-12-22 (Day 3)
### Added
- Agent workspace (`/workspace`) with queue/status filtering and live SLA timers (`app/sla.py`).
- Ticket thread replies, internal notes, status updates with `Status Audit`, and editable multilingual reply drafter (`app/drafter.py`).
- Operational reports page (`/reports`, `/api/reports` via `app/reports.py`).
- Day 3 test suite (`tests/test_day3.py`).

## [0.2.0] - 2026-12-21 (Day 2)
### Added
- Trained TF-IDF + LogisticRegression trilingual classifiers (`app/classifier.py`) and 5-fold CV evaluation (`scripts/train_and_eval.py`, `docs/ACCURACY.md`).
- Editable priority-ordered routing rules, low-confidence `triage` fallback (`app/routing.py`, `/admin`), and agent reroute feedback (`corrections` table).
- `config/settings.json` and `app/settings.py` for thresholds and optional LLM endpoints.
- Day 2 test suite (`tests/test_day2.py`).

## [0.1.0] - 2026-12-18 (Day 1)
### Added
- 600 labelled synthetic tickets across `en`, `hi`, `hi-latn`, `bn`, and `bn-latn` (`scripts/generate_tickets.py`, `data/synthetic_tickets_600.jsonl`, `.csv`).
- Normalized SQLite schema (`app/schema.sql`, `app/db.py`).
- FastAPI thin-slice ticket submission and live queue view (`app/main.py`, `app/intake.py`, `tests/test_day1.py`).
