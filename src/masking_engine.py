import pandas as pd
import hmac
import hashlib
import re
from src.contract_validator import DataContractValidator
import os
MASTER_HMAC_KEY = os.getenv("SCHEMAGUARD_HMAC_KEY", "dev_fallback_key_change_in_prod").encode("utf-8")

def apply_hmac(value: str):
    if pd.isna(value) or str(value).strip() == "" or str(value).upper() == "NAN" or value is None:
        return "[MISSING_DATA]" 
    val_bytes = str(value).strip().upper().encode('utf-8')
    return f"SECURE-{hmac.new(MASTER_HMAC_KEY, val_bytes, hashlib.sha256).hexdigest()[:16].upper()}"

def extract_paise(val_str: str):
    """Safely extracts currency strings into integer Paise. Returns None if unparseable."""
    if pd.isna(val_str) or str(val_str).strip() == "": return None
    clean = re.sub(r'(?i)^(Rs\.?|INR)\s*', '', str(val_str).strip())
    clean = re.sub(r'[a-zA-Z\s,]', '', clean)
    clean = re.sub(r'^\((.*)\)$', r'-\1', clean)
    try:
        return int(round(float(clean) * 100))
    except:
        return None

def secure_pipeline(df_raw: pd.DataFrame, ai_mapping) -> tuple[pd.DataFrame, pd.DataFrame, dict]:
    rename_dict = {m.original_column_name: m.standardized_column_name.value for m in ai_mapping.mappings if m.standardized_column_name.value != "UNKNOWN_REQUIRES_REVIEW"}
    MANDATORY_PII = {"investor_pan", "bank_account", "investor_name"}
    pii_columns = list({
        m.standardized_column_name.value
        for m in ai_mapping.mappings
        if m.is_pii or m.standardized_column_name.value in MANDATORY_PII
    })
    
    df_mapped = df_raw.rename(columns=rename_dict).loc[:, lambda df: df.columns.isin(rename_dict.values())]
    
    # Financial Control Totals (Raw Isolation)
    raw_paise_series = df_mapped['transaction_amount'].apply(extract_paise) if 'transaction_amount' in df_mapped.columns else pd.Series(dtype=float)
    metrics = {
        "input_rows": len(df_mapped),
        "rows_without_amount": int(raw_paise_series.isna().sum()),
        "raw_parseable_paise": int(raw_paise_series.dropna().sum() if not raw_paise_series.dropna().empty else 0)
    }

    processed_chunks, quarantine_chunks = [], []
    CHUNK_SIZE = 5000 
    validator = DataContractValidator()
    
    for i in range((len(df_mapped) // CHUNK_SIZE) + 1):
        chunk = df_mapped.iloc[i * CHUNK_SIZE : (i+1) * CHUNK_SIZE].copy()
        if chunk.empty: continue

        df_proc, df_quar = validator.validate(chunk)
        
        for col in pii_columns:
            for df_target in [df_proc, df_quar]:
                if col in df_target.columns:
                    if col == 'investor_name':
                        df_target[col] = df_target[col].apply(lambda x: "[MISSING_DATA]" if pd.isna(x) or str(x).strip() == "" else "[REDACTED_NAME]")
                    else:
                        df_target[col] = df_target[col].apply(apply_hmac)

        processed_chunks.append(df_proc)
        quarantine_chunks.append(df_quar)

    final_processed = pd.concat(processed_chunks, ignore_index=True) if processed_chunks else pd.DataFrame()
    final_quarantine = pd.concat(quarantine_chunks, ignore_index=True) if quarantine_chunks else pd.DataFrame()
    
    # Reconcile Totals (Gross Credits vs Gross Debits)
    if 'transaction_amount' in final_processed.columns and not final_processed.empty:
        proc_paise = final_processed['transaction_amount'] * 100
        metrics["processed_credits_paise"] = int(proc_paise[proc_paise > 0].sum())
        metrics["processed_debits_paise"] = int(abs(proc_paise[proc_paise < 0].sum()))
        final_processed['transaction_amount'] = final_processed['transaction_amount'].apply(lambda x: f"{x:.2f}" if pd.notna(x) else "")
    else:
        metrics["processed_credits_paise"] = metrics["processed_debits_paise"] = 0

    if 'transaction_amount' in final_quarantine.columns and not final_quarantine.empty:
        quar_paise = final_quarantine['transaction_amount'].apply(extract_paise).dropna()
        metrics["quarantined_parseable_paise"] = int(quar_paise.sum() if not quar_paise.empty else 0)
    else:
        metrics["quarantined_parseable_paise"] = 0

    if not final_quarantine.empty: final_quarantine = final_quarantine.astype(str)
        
    return final_processed, final_quarantine, metrics