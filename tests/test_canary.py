import pandas as pd
import json
from src.generate_data import profile_dataframe

def test_zero_pii_exposure_canary():
    """
    Critique Addressed: 'Zero-PII exposure is contradicted if samples go to the provider.'
    This test asserts that raw data NEVER enters the JSON payload sent to Gemini.
    """
    # 1. Define the Canaries (Highly specific strings that must NEVER leak)
    SECRET_CANARY_NAME = "CANARY_NAME_9999_X"
    SECRET_CANARY_PAN = "CANAR9999X"
    SECRET_CANARY_AMOUNT = "Rs. 99,999.99"

    # 2. Create a raw DataFrame simulating a partner upload
    df_raw = pd.DataFrame({
        "Beneficiary_Label": [SECRET_CANARY_NAME, "Alice Smith", "Bob Jones"],
        "Gov_Tax_Hash": [SECRET_CANARY_PAN, "ABCDE1234F", "WXYZN9876M"],
        "Settled_Value": [SECRET_CANARY_AMOUNT, "150.00", "Rs. 200"]
    })

    # 3. Execute the Profiler (This builds the exact payload routed to Gemini)
    profile = profile_dataframe(df_raw)
    profile_json = json.dumps(profile)

    # 4. THE SECURITY ASSERTIONS (Fail-Closed Gates)
    assert SECRET_CANARY_NAME not in profile_json, "SECURITY LEAK: Name canary found in LLM payload!"
    assert SECRET_CANARY_PAN not in profile_json, "SECURITY LEAK: PAN canary found in LLM payload!"
    assert SECRET_CANARY_AMOUNT not in profile_json, "SECURITY LEAK: Amount canary found in LLM payload!"

    # 5. Verify the Shape Profile accurately abstracted the data without leaking it
    pan_profile = profile["columns"]["Gov_Tax_Hash"]
    assert "shape_features" in pan_profile, "Shape features are missing."
    assert pan_profile["shape_features"]["max_length"] == 10, "PAN length calculation failed."
    assert pan_profile["deterministic_security"]["is_hard_pii"] is True, "Deterministic PII lock failed."

    print("✅ Canary Test Passed: Zero PII Exposure confirmed.")