import pandas as pd
from faker import Faker
import random
import os
import json
from src.detectors import PIIDetector

# Initialize Faker with Indian locale
fake = Faker('en_IN')

def generate_messy_financial_data(num_rows=50, output_filepath="data/messy_feed.csv"):
    """Generates synthetic data with terrible column names and Indian PII."""
    
    # Ensure the data directory exists
    os.makedirs(os.path.dirname(output_filepath), exist_ok=True)
    
    data = []
    for _ in range(num_rows):
        row = {
            # Messy Column 1: Should be Folio Number
            "Client_Ref_ID_v2": fake.bothify(text='FOLIO-######'),
            
            # Messy Column 2: Should be Investor Name
            "Nm_Full": fake.name(),
            
            # Messy Column 3: Should be PAN (Format: 5 Letters, 4 Numbers, 1 Letter)
            "Tax_Hash_Val": fake.bothify(text='?????####?').upper(),
            
            # Messy Column 4: Should be Bank Account
            "Acct_No_Final": fake.bban(),
            
            # Messy Column 5: Should be Transaction Amount
            "INR_Val": round(random.uniform(500.0, 50000.0), 2),
            
            # Messy Column 6: Should be Transaction Date
            "Dt_Of_Txn": fake.date_between(start_date='-1y', end_date='today').strftime('%d-%m-%Y')
        }
        
        # Inject missing values to simulate real-world messiness
        if random.random() < 0.1:
            row["Tax_Hash_Val"] = None
            
        data.append(row)
        
    df = pd.DataFrame(data)
    df.to_csv(output_filepath, index=False)
    print(f"✅ Generated {num_rows} rows of messy data in {output_filepath}")
    return df

import pandas as pd
from src.detectors import PIIDetector

def profile_dataframe(df: pd.DataFrame, sample_limit: int = 10000) -> dict:
    """
    Generates a zero-exposure shape profile of the dataframe.
    Uses a bounded sample size to guarantee memory safety (OOM prevention)
    and O(1) time complexity, regardless of the total file size.
    """
    profile = {"columns": {}}
    detector = PIIDetector()
    
    # THE MEMORY FIX: Bounded Execution
    # If the feed has millions of rows, we only profile the first 10,000.
    df_sample = df.head(sample_limit) if len(df) > sample_limit else df
    
    for col in df_sample.columns:
        series = df_sample[col]
        valid_data = series.dropna().astype(str).str.strip()
        
        # 1. Run deterministic PII detection on the sample
        security_analysis = detector.analyze_column(series)
        
        # 2. Extract Shape Features (No raw values)
        min_len = int(valid_data.str.len().min()) if not valid_data.empty else 0
        max_len = int(valid_data.str.len().max()) if not valid_data.empty else 0
        
        # Unique ratio is now safely calculated without blowing up RAM
        unique_ratio = round(valid_data.nunique() / len(valid_data), 2) if not valid_data.empty else 0.0
        
        profile["columns"][col] = {
            "dtype": str(series.dtype),
            "null_percentage": round(series.isnull().mean() * 100, 2),
            "shape_features": {
                "min_length": min_len,
                "max_length": max_len,
                "unique_ratio": unique_ratio
            },
            "deterministic_security": security_analysis
        }
        
    return profile

if __name__ == "__main__":
    # Ensure you are running this from the root 'schemaguard' directory
    print("🚀 Starting Data Generation...")
    messy_df = generate_messy_financial_data()
    
    schema_profile = profile_dataframe(messy_df)
    print("\n🔍 Profiler Output (This will be sent to the LLM):")
    print(json.dumps(schema_profile, indent=2))