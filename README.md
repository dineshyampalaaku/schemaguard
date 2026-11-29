# SchemaGuard

**Zero-PII financial CSV ingestion, contract validation, and integer-paise reconciliation gateway.**

SchemaGuard ingests inconsistent multi-tenant financial feeds (such as Indian mutual fund distributor files), maps non-standard headers using metadata-only LLM routing, enforces deterministic data contracts locally, pseudonymizes PII with fail-closed HMAC-SHA-256 masking, and reconciles every rupee to the exact paisa in an append-only SQLite control-total ledger.

---

## The Problem

B2B FinTech and RTA pipelines ingest daily CSV feeds from dozens of external distributors. These files routinely break rigid ETL scripts due to:
- **Schema drift & obfuscated headers** (e.g., `Gov_Tax_Hash` instead of `investor_pan`, `Settled_Value_INR` instead of `transaction_amount`).
- **Silent data corruption** (ambiguous dates like `05-06-2026`, impossible dates like `30-02-2026`, malformed currency strings like `Rs. 100.00.00`).
- **PII exposure risks** when teams paste raw rows into external LLM APIs for automated schema mapping.
- **Unreconciled financial drops** where quarantined or sign-flipped rows disappear without an audit trail.

---

## Architecture: "AI Proposes, Code Decides"

SchemaGuard separates probabilistic schema inference from deterministic execution. Raw cell values are **never** sent to the LLM.

```text
Raw CSV Upload
      │
      ▼
[1. Local Schema Profiler] ──► Extracts shape metadata only (lengths, null %, unique ratio, local regex hits)
      │
      ▼ (Metadata JSON only — Zero raw PII)
[2. AI Schema Router (Gemini)] ──► Proposes canonical mapping or flags UNKNOWN_REQUIRES_REVIEW
      │
      ▼
[3. Human-in-the-Loop (HITL) Gate] ──► Steward maps or drops deferred columns; logged to audit trail
      │
      ▼
[4. Local Contract Validator] ──► Enforces strict DD-MM-YYYY dates, PAN format, and numeric amounts
      ├── Valid Rows ────────► [Fail-Closed Masking] ──► Processed CSV (SHA-256 hashed)
      └── Contract Violations ► [Fail-Closed Masking] ──► Quarantine CSV (with rejection_reason + SHA-256)
      │
      ▼
[5. Control-Total Ledger (SQLite)] ──► Reconciles Raw == (Credits - Debits) + Quarantined in integer paise
```

### Core Engineering Controls
- **Data Minimization:** Only column names, data types, string length bounds, uniqueness ratios, and local regex detector rates leave the machine.
- **Fail-Closed PII Masking:** Even if the LLM misclassifies `is_pii=False`, the local masking engine enforces mandatory protection on canonical PII fields (`investor_pan`, `bank_account`, `investor_name`). PANs and bank accounts are pseudonymized via `HMAC-SHA-256` (key loaded from `SCHEMAGUARD_HMAC_KEY`), while names are statically redacted (`[REDACTED_NAME]`).
- **Strict Domain Contracts:** Rejects impossible dates (`30-02-2026`), enforces strict `DD-MM-YYYY` parsing (no `format='mixed'` inference), validates Indian PAN syntax (`^[A-Z]{3}[PCHFATBLJG][A-Z]\d{4}[A-Z]$`), and quarantines malformed or missing amounts with explicit pipe-delimited `rejection_reason` codes.
- **Integer-Paise Financial Reconciliation:** Eliminates floating-point drift by tracking gross credits, gross debits, and quarantined parseable totals in integer paise:
  $$\text{Raw Parseable Total} = (\text{Processed Gross Credits} - \text{Processed Gross Debits}) + \text{Quarantined Parseable Total}$$
  Unparseable/blank-amount rows are isolated and reported separately via `rows_without_amount`.
- **Append-Only Audit Ledger:** Logs `run_id`, SHA-256 hashes of input/processed/quarantine files, `prompt_hash`, `model_id`, per-column `evidence_metadata`, and HITL decisions. Protected at the application layer by SQLite `BEFORE UPDATE` and `BEFORE DELETE` abort triggers.

---

## Benchmarks & Verification

Reproducible via `python -m benchmarks.run_benchmarks` (fixed seed `42`). Full machine-readable run artifact: [`benchmarks/results.json`](benchmarks/results.json).

| Dimension | Benchmark | Measured Result |
| :--- | :--- | :--- |
| **AI Schema Routing** | Obfuscated 7-col feed (AI vs. Keyword Baseline) | **7/7** vs. 2/7 baseline (0 silent misroutes) |
| **Data Contracts** | 50-row feed with 5 injected defects | **5/5** caught (100% recall, 45/45 valid passed) |
| **Financial Integrity** | Integer-paise reconciliation drift | **0 paise** (2 unparseable rows isolated) |
| **Security & Governance** | PII leakage & SQLite immutability triggers | **0 leaks**, `UPDATE`/`DELETE` blocked: **True** |
| **Local Throughput** | Validation + HMAC-SHA-256 masking (10,000 rows) | **0.61s** (~16,298 rows/sec) |

*Note on Keyword Baseline:* On obfuscated headers (`Gov_Tax_Hash`, `Route_Dest_Key`, `Settled_Value_INR`, etc.), the keyword baseline scored `0/5` on target columns and `2/7` overall only because it defaulted unrecognized headers to `UNKNOWN_REQUIRES_REVIEW`, matching the two junk/ambiguous columns by default. Full AI call latency is recorded in `benchmarks/results.json` and varies with upstream API rate limits.

---

## Threat Model & Known Limitations

- **Name Redaction vs. Tokenization:** `investor_name` is hard-redacted to `[REDACTED_NAME]` rather than HMAC-hashed. Tokenizing common names (e.g., "Rahul Sharma") creates false cross-investor entity linkage across large datasets. Keeping the constant column preserves canonical schema compatibility for downstream consumers; dropping it is an alternative if downstream schemas permit.
- **SQLite Immutability Scope:** `BEFORE UPDATE` and `BEFORE DELETE` triggers block application-level modifications from the ingestion service, but cannot stop an operator with direct OS/filesystem access from editing or deleting the `.db` file. Production deployments should write ledger entries to WORM object storage (e.g., S3 Object Lock) or an append-only hash-chained store.
- **PAN Validation Scope:** Indian PAN numbers have no public checksum algorithm; validation verifies structural format and valid 4th-character holder codes, not live NSDL/income-tax registry existence.
- **Evaluation Scope:** Current benchmarks run on a deterministic synthetic dataset designed around Indian mutual fund feeds. Expanding to real multi-distributor edge cases (duplicate replays, Unicode whitespace, multi-defect rows) is the next logical testing milestone.

---

## Project Structure

```text
schemaguard/
├── src/
│   ├── app.py                  # Streamlit gateway UI & HITL review workflow
│   ├── ai_router.py            # Metadata-only Gemini structured schema router
│   ├── contract_validator.py   # Strict date, PAN, and currency contract engine
│   ├── detectors.py            # Local deterministic PII regex detectors
│   ├── generate_data.py        # Schema profiler & synthetic feed utilities
│   ├── masking_engine.py       # Fail-closed HMAC-SHA-256 masking & paise reconciliation
│   └── registry.py             # SQLite control-total ledger with immutability triggers
├── benchmarks/
│   ├── run_benchmarks.py       # Fixed-seed reproducible evaluation script
│   └── results.json            # Committed benchmark artifact
├── data/
│   └── messy_feed.csv          # Sample chaotic financial feed
├── tests/                      # Unit and canary tests
├── .env.example                # Required environment variable template
├── requirements.txt            # Pinned Python dependencies
└── README.md
```

---

## Quickstart

### 1. Clone & Set Up Environment
```bash
git clone <your-repo-url>
cd schemaguard
python -m venv .venv

# Windows (PowerShell)
.\.venv\Scripts\Activate.ps1
# macOS / Linux
# source .venv/bin/activate

pip install -r requirements.txt
```

### 2. Configure Environment Variables
Copy `.env.example` to `.env` and add your keys:
```env
GEMINI_API_KEY=your_gemini_api_key_here
SCHEMAGUARD_HMAC_KEY=your_secret_hmac_key_here
```

### 3. Run the Ingestion Gateway
```bash
python -m streamlit run src/app.py
```
Upload `data/messy_feed.csv` or click **Load Sample Data into Pipeline** to walk through metadata profiling, HITL review, quarantine routing, and paise reconciliation.

### 4. Reproduce the Benchmarks
```bash
python -m benchmarks.run_benchmarks
```