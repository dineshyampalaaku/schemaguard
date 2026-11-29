import json
import time
import os
import sys

# Ensure Python can find the src module when running from the tests folder
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

from src.ai_router import map_columns_with_ai

# 1. Define the Ground Truth (The "Test Set")
# We provide REALISTIC sample data to test the AI's semantic reasoning capability.
test_cases = [
    # Clear matches
    {"messy_name": "Cust_Full_Nm", "samples": ["Ananya Sharma", "Rahul Patel"], "truth": "investor_name"},
    {"messy_name": "Tax_ID_Hash", "samples": ["FAK46048X", "IRSHO8744B"], "truth": "investor_pan"},
    {"messy_name": "Account_Num_v2", "samples": ["IN00FAKE3342331444", "JEHO119622"], "truth": "bank_account"},
    
    # Ambiguous/Tricky matches
    {"messy_name": "INR_Amount", "samples": ["147725.5", "55305.05"], "truth": "transaction_amount"},
    {"messy_name": "Time_Of_Txn", "samples": ["02-02-2025", "27-08-2026"], "truth": "transaction_date"},
    {"messy_name": "Internal_Ledger_Key", "samples": ["LED-356787-A", "LED-308496-C"], "truth": "folio_number"},
    
    # Out-of-bounds columns (Should trigger HITL)
    {"messy_name": "Random_Garbage_Data", "samples": ["X-992", "Z-104"], "truth": "UNKNOWN_REQUIRES_REVIEW"},
    {"messy_name": "Customer_Blood_Type", "samples": ["O+", "AB-"], "truth": "UNKNOWN_REQUIRES_REVIEW"},
    {"messy_name": "Promo_Code_2026", "samples": ["SAVE50", "DIWALI26"], "truth": "UNKNOWN_REQUIRES_REVIEW"}
]

def run_evaluation():
    print("🚀 Starting AI Evaluation Matrix...\n")
    correct = 0
    total = len(test_cases)
    
    for i, test in enumerate(test_cases):
        # Build the synthetic profile with accurate sample context
        fake_profile = {
            "columns": {
                test["messy_name"]: {
                    "dtype": "object", 
                    "null_percentage": 0.0, 
                    "sample_values": test["samples"] 
                }
            }
        }
        
        print(f"Testing [{i+1}/{total}]: '{test['messy_name']}' -> ", end="", flush=True)
        
        max_retries = 3
        prediction = None
        
        # 2. Query the LLM (With exponential backoff for 503 server overloads)
        for attempt in range(max_retries):
            try:
                response = map_columns_with_ai(json.dumps(fake_profile))
                prediction = response.mappings[0].standardized_column_name.value
                break  # Success! Exit the retry loop
                
            except Exception as e:
                if "503" in str(e):
                    if attempt < max_retries - 1:
                        print(" [API Busy, retrying...] ", end="", flush=True)
                        time.sleep(5)
                    else:
                        print(f"\n⚠️ API Failed after {max_retries} attempts.")
                else:
                    print(f"\n⚠️ Unexpected Error: {e}")
                    break

        # 3. Evaluate Precision
        if prediction:
            if prediction == test["truth"]:
                print(f"✅ Pass (Mapped to: {prediction})")
                correct += 1
            else:
                print(f"❌ Fail (Predicted: {prediction}, Expected: {test['truth']})")
                
        # 4. Respect Free-Tier Rate Limits between distinct tests
        time.sleep(3)
    
    # 5. Calculate Final Metrics
    accuracy = (correct / total) * 100
    print("\n" + "="*40)
    print(f"📊 Final AI Mapping Accuracy: {accuracy:.2f}% ({correct}/{total})")
    print("="*40)

if __name__ == "__main__":
    run_evaluation()