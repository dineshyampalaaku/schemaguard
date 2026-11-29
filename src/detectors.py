import pandas as pd
import re

class PIIDetector:
    def __init__(self):
        # Strict structural patterns for enterprise financial data
        self.pan_regex = re.compile(r'^[A-Z]{5}[0-9]{4}[A-Z]$', re.IGNORECASE)
        self.bank_regex = re.compile(r'^\d{9,18}$')
        self.email_regex = re.compile(r'^[\w\.-]+@[\w\.-]+\.\w+$')

    def _calculate_hit_rate(self, series: pd.Series, pattern: re.Pattern) -> float:
        valid_data = series.dropna().astype(str).str.strip()
        if valid_data.empty:
            return 0.0
        matches = valid_data.str.match(pattern)
        return matches.sum() / len(valid_data)

    def analyze_column(self, series: pd.Series) -> dict:
        pan_hit_rate = self._calculate_hit_rate(series, self.pan_regex)
        bank_hit_rate = self._calculate_hit_rate(series, self.bank_regex)
        email_hit_rate = self._calculate_hit_rate(series, self.email_regex)
        
        # If >80% of valid rows match a strict identity pattern, enforce a hard lock
        is_hard_pii = False
        detected_type = None
        
        if pan_hit_rate > 0.8:
            is_hard_pii = True
            detected_type = "PAN_CARD"
        elif bank_hit_rate > 0.8:
            is_hard_pii = True
            detected_type = "BANK_ACCOUNT"
        elif email_hit_rate > 0.8:
            is_hard_pii = True
            detected_type = "EMAIL"
            
        return {
            "is_hard_pii": is_hard_pii,
            "detected_pattern": detected_type,
            "hit_rates": {
                "PAN": round(pan_hit_rate, 2),
                "BANK": round(bank_hit_rate, 2),
                "EMAIL": round(email_hit_rate, 2)
            }
        }