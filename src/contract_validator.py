import pandas as pd
import numpy as np

class DataContractValidator:
    """
    Enforces strict data types and formats. 
    Quarantines any row that violates structural integrity or domain rules.
    """
    def validate(self, df: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
        df_clean = df.copy()
        rejection_reasons = pd.Series(index=df.index, dtype=str)
        rejection_reasons[:] = ""

        # 1. Transaction Amount (Float & Accounting Standard)
        if 'transaction_amount' in df_clean.columns:
            raw_amounts = df_clean['transaction_amount'].astype(str).str.strip()
            missing_amounts = (raw_amounts == 'nan') | (raw_amounts == '') | raw_amounts.isna() | (raw_amounts == 'None')
            rejection_reasons[missing_amounts] += "MISSING_MANDATORY_AMOUNT|"
            
            cleaned = raw_amounts.str.replace(r'(?i)^(Rs\.?|INR)\s*', '', regex=True)
            cleaned = cleaned.str.replace(r'[a-zA-Z\s,]', '', regex=True)
            cleaned = cleaned.str.replace(r'^\((.*)\)$', r'-\1', regex=True)
            df_clean['transaction_amount'] = pd.to_numeric(cleaned, errors='coerce')
            
            failed_amounts = (~missing_amounts) & (df_clean['transaction_amount'].isna())
            rejection_reasons[failed_amounts] += "INVALID_AMOUNT_FORMAT|"

        # 2. Transaction Date (Strict DD-MM-YYYY only - No dynamic inference)
        if 'transaction_date' in df_clean.columns:
            raw_dates = df_clean['transaction_date'].astype(str).str.strip()
            missing_dates = (raw_dates == 'nan') | (raw_dates == '') | raw_dates.isna() | (raw_dates == 'None')
            rejection_reasons[missing_dates] += "MISSING_MANDATORY_DATE|"
            
            df_clean['transaction_date'] = pd.to_datetime(raw_dates, format='%d-%m-%Y', errors='coerce')
            failed_dates = (~missing_dates) & (df_clean['transaction_date'].isna())
            rejection_reasons[failed_dates] += "INVALID_DATE_FORMAT_OR_IMPOSSIBLE_DATE|"

        # 3. PAN Format (Indian Domain Realism)
        if 'investor_pan' in df_clean.columns:
            raw_pans = df_clean['investor_pan'].astype(str).str.strip().str.upper()
            missing_pans = (raw_pans == 'NAN') | (raw_pans == '') | raw_pans.isna() | (raw_pans == 'NONE')
            rejection_reasons[missing_pans] += "MISSING_MANDATORY_PAN|"
            
            # Indian PAN format: 5 letters, 4 numbers, 1 letter. 4th is status (P=Person, C=Company, etc.)
            valid_pan_regex = r'^[A-Z]{3}[PCHFATBLJG][A-Z]\d{4}[A-Z]$'
            invalid_pans = (~missing_pans) & (~raw_pans.str.match(valid_pan_regex))
            rejection_reasons[invalid_pans] += "INVALID_PAN_FORMAT|"

        is_rejected = rejection_reasons != ""
        df_quarantine = df.copy()[is_rejected]
        if not df_quarantine.empty:
            df_quarantine['rejection_reason'] = rejection_reasons[is_rejected].str.rstrip('|')
            
        df_processed = df_clean[~is_rejected]
        return df_processed, df_quarantine