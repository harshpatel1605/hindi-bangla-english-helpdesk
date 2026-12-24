# Hindi, Bangla and English Helpdesk with Automatic Routing

An installable trilingual customer support helpdesk that accepts tickets in **English (`en`)**, **Hindi (`hi`)**, **Hinglish (`hi-latn`)**, **Bangla (`bn`)**, and **Banglish (`bn-latn`)**, detects language and script, classifies category and urgency, routes tickets to specialist queues (with low-confidence fallback to `triage`), drafts replies in the customer's language, and tracks agent reroutes, SLA timers, and operational reports.

## Features
- **Public & JSON Ticket Intake:** Web form (`GET /`, `POST /tickets`) and email-style JSON API (`POST /api/tickets`) with input validation and sliding-window IP rate limiting (`429 Too Many Requests`).
- **Trilingual Classification:** Unicode script detection + TF-IDF & Logistic Regression classifiers (`app/classifier.py`) achieving **100.00% language detection** and **100.00% category accuracy** on 5-fold cross-validation over 600 synthetic tickets (see [docs/ACCURACY.md](docs/ACCURACY.md)).
- **Security Guardrail:** Tickets mentioning hacked accounts, ransomware, or phishing are marked `urgent` and routed directly to the `security` queue.
- **Editable Routing Rules & Triage:** Priority-ordered rules editable by admins in `/admin`, with low-confidence tickets routed to `triage`.
- **Agent Workspace & Reply Drafting:** Queue/status filters (`/workspace`), live SLA timers (`app/sla.py`), ticket threads with internal notes, status updates, agent rerouting with `corrections` audit history, and editable reply drafts in the customer's language (`app/drafter.py`).
- **Reports:** Volume by language and category, routing accuracy from agent corrections, and average first-response & resolution times (`/reports`).
- **Role-Based Access Control:** PBKDF2-HMAC-SHA256 authentication with `agent` and `admin` roles (`app/auth.py`).

## Requirements
- **Python 3.11+** (tested on Python 3.11 and 3.13)
- `pip` and `venv` (standard library)

---

## Install

### Option 1: One-command install (macOS / Linux)
```bash
chmod +x install.sh
./install.sh
```
This creates `.venv`, installs dependencies from `requirements.txt`, trains and evaluates the classifiers on the 600 synthetic tickets, seeds demo accounts and sample tickets, and runs the 21-test `pytest` suite.

### Option 2: Manual install
```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m scripts.train_and_eval
.venv/bin/python -m scripts.seed_demo
.venv/bin/python -m pytest -v
```

---

## Configure

Application settings live in `config/settings.json` (no secrets are stored in code or config):
- `classifier_mode`: `"local_ml"` (default, runs offline with zero API keys) or `"llm_api"` (optional OpenAI-compatible endpoint for reply drafting).
- `triage_confidence_threshold`: `0.60` (tickets below this confidence route to `triage`).
- `llm_endpoint` / `llm_model`: Optional URL and model name when using `llm_api` mode.

Optional environment variables:
- `HELPDESK_DB_PATH`: Custom path to the SQLite database (defaults to `data/helpdesk.db`).
- `HELPDESK_SESSION_SECRET`: Signing key for session cookies (auto-generated if omitted).
- `HELPDESK_RATE_LIMIT` / `HELPDESK_RATE_WINDOW`: Public form rate limit (defaults to `10` requests per `60` seconds).
- `HELPDESK_LLM_API_KEY`: Bearer token used only when `classifier_mode` is `"llm_api"`.

---

## Use

1. **Start the server:**
   ```bash
   .venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
   ```
2. **Submit a ticket (Public):** Open http://127.0.0.1:8000 and submit a ticket in English, Hindi, Hinglish, Bangla, or Banglish—or send JSON to `POST /api/tickets`:
   ```bash
   curl -X POST http://127.0.0.1:8000/api/tickets \
     -H "Content-Type: application/json" \
     -d '{"customer_name":"Debashish Roy","customer_email":"debashish@company.in","subject":"Account hacked","body":"Urgent! Someone hacked my admin account."}'
   ```
3. **Sign in as Agent or Admin:** Open http://127.0.0.1:8000/login
   - **Admin:** `admin` / `admin123` (access to Workspace, Tickets, Reports, and Admin Rules)
   - **Hindi/EN Agent:** `agent_hi` / `agent123` (access to Workspace, Tickets, Reports)
   - **Bangla/EN Agent:** `agent_bn` / `agent123` (access to Workspace, Tickets, Reports)
4. **Work a ticket:**
   - Open `/workspace` to filter by queue or status and monitor SLA timers.
   - Click any ticket number (`CEH-2026-XXXX`) to view the thread, click **Draft Reply in `<language>`** to generate an editable reply in the customer's language, add internal notes, update status, or reroute the ticket (logged in `corrections` and `Routing Audit`).
5. **View Reports & Accuracy:**
   - `/reports` shows volume by language/category, routing accuracy from agent corrections, and response times.
   - `/admin` (admin only) lets you edit/add routing rules and view the 5-fold CV per-language accuracy table.

---

## Troubleshoot

- **`Address already in use` on port 8000:** Run on another port: `.venv/bin/python -m uvicorn app.main:app --port 8001`.
- **`429 Too Many Requests` when testing submissions:** Wait 60 seconds or start the server with `HELPDESK_RATE_LIMIT=100`.
- **Reset the database to a clean demo state:**
  ```bash
  rm -f data/helpdesk.db
  .venv/bin/python -m scripts.seed_demo
  ```
- **Re-run classifier training and evaluation:**
  ```bash
  .venv/bin/python -m scripts.train_and_eval
  ```

---

## Uninstall

Stop the server (`Ctrl+C`) and remove the project directory (which contains `.venv` and `data/helpdesk.db`):
```bash
rm -rf /path/to/hindi-bangla-english-helpdesk
```
