import sqlite3
import hashlib
import json
import pandas as pd

class AuditRegistry:
    def __init__(self, db_path="schema_audit_final.db"):
        self.conn = sqlite3.connect(db_path, check_same_thread=False, timeout=15)
        self._initialize_db()
        
    def _initialize_db(self):
        cursor = self.conn.cursor()
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS execution_runs (
                run_id TEXT PRIMARY KEY,
                input_file_hash TEXT NOT NULL,
                output_file_hash TEXT,
                quarantine_file_hash TEXT,
                model_id TEXT,
                prompt_hash TEXT,
                approver TEXT,
                input_rows INTEGER,
                processed_rows INTEGER,
                quarantined_rows INTEGER,
                rows_without_amount INTEGER,
                raw_parseable_paise INTEGER,
                processed_credits_paise INTEGER,
                processed_debits_paise INTEGER,
                quarantined_parseable_paise INTEGER,
                timestamp DATETIME DEFAULT CURRENT_TIMESTAMP
            )
        ''')
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS mapping_decisions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                run_id TEXT NOT NULL,
                schema_fingerprint TEXT NOT NULL,
                original_column TEXT NOT NULL,
                standardized_column TEXT NOT NULL,
                is_pii BOOLEAN NOT NULL,
                decision_maker TEXT NOT NULL, 
                evidence_metadata TEXT NOT NULL,
                timestamp DATETIME DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY(run_id) REFERENCES execution_runs(run_id)
            )
        ''')
        cursor.execute('''
            CREATE TRIGGER IF NOT EXISTS prevent_run_update BEFORE UPDATE ON execution_runs
            BEGIN SELECT RAISE(ABORT, 'Audit ledgers are immutable.'); END;
        ''')
        cursor.execute('''
            CREATE TRIGGER IF NOT EXISTS prevent_run_delete BEFORE DELETE ON execution_runs
            BEGIN SELECT RAISE(ABORT, 'Audit ledgers are immutable.'); END;
        ''')
        self.conn.commit()

    def generate_file_hash(self, raw_bytes: bytes) -> str:
        return hashlib.sha256(raw_bytes).hexdigest()

    def generate_schema_fingerprint(self, df: pd.DataFrame) -> str:
        header_string = "|".join(list(df.columns)).upper()
        return hashlib.sha256(header_string.encode('utf-8')).hexdigest()

    def log_run(self, run_id, input_hash, output_hash, quar_hash, model_id, prompt_hash, approver, 
                in_rows, proc_rows, quar_rows, no_amt_rows, raw_paise, proc_cred, proc_deb, quar_paise):
        cursor = self.conn.cursor()
        cursor.execute('''
            INSERT INTO execution_runs 
            (run_id, input_file_hash, output_file_hash, quarantine_file_hash, model_id, prompt_hash, approver, 
             input_rows, processed_rows, quarantined_rows, rows_without_amount, 
             raw_parseable_paise, processed_credits_paise, processed_debits_paise, quarantined_parseable_paise)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ''', (run_id, input_hash, output_hash, quar_hash, model_id, prompt_hash, approver, 
              in_rows, proc_rows, quar_rows, no_amt_rows, raw_paise, proc_cred, proc_deb, quar_paise))
        self.conn.commit()

    def log_decision(self, run_id, schema_fingerprint, original_col, standard_col, is_pii, decision_maker, evidence):
        cursor = self.conn.cursor()
        cursor.execute('''
            INSERT INTO mapping_decisions 
            (run_id, schema_fingerprint, original_column, standardized_column, is_pii, decision_maker, evidence_metadata)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        ''', (run_id, schema_fingerprint, original_col, standard_col, bool(is_pii), decision_maker, json.dumps(evidence)))
        self.conn.commit()
        
    def fetch_run_metrics(self, run_id: str) -> pd.DataFrame:
        return pd.read_sql_query(f"SELECT * FROM execution_runs WHERE run_id = '{run_id}'", self.conn)