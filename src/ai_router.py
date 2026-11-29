import os
import json
from enum import Enum
from pydantic import BaseModel, ValidationError
from google import genai
from google.genai import types
from dotenv import load_dotenv

# Load the .env file containing your GEMINI_API_KEY
load_dotenv()

# 1. Define the strictly allowed standard columns
class StandardColumn(str, Enum):
    FOLIO_NUMBER = "folio_number"
    INVESTOR_NAME = "investor_name"
    INVESTOR_PAN = "investor_pan"
    BANK_ACCOUNT = "bank_account"
    TRANSACTION_AMOUNT = "transaction_amount"
    TRANSACTION_DATE = "transaction_date"
    UNKNOWN_REQUIRES_REVIEW = "UNKNOWN_REQUIRES_REVIEW"

# 2. Define the expected output structure
class ColumnMapping(BaseModel):
    original_column_name: str
    standardized_column_name: StandardColumn
    is_pii: bool
    confidence_score: float

class SchemaMappingResponse(BaseModel):
    mappings: list[ColumnMapping]

# 4. The AI Router Function
def map_columns_with_ai(profile_json_str: str) -> SchemaMappingResponse:
    """
    Sends the zero-exposure profile to Gemini and validates the JSON output.
    LOCKED: Temperature 0.0 for determinism. Model pinned for pipeline stability.
    """
    
    client = genai.Client(api_key=os.getenv("GEMINI_API_KEY"))

    # We inject the schema requirements directly into the prompt to bypass the SDK bug
    schema_instruction = """
    Output strictly valid JSON matching this exact structure:
    {
      "mappings": [
        {
          "original_column_name": "string",
          "standardized_column_name": "Must be exactly one of: folio_number, investor_name, investor_pan, bank_account, transaction_amount, transaction_date, UNKNOWN_REQUIRES_REVIEW",
          "is_pii": boolean (true ONLY if it contains PAN, Bank Account, or Name),
          "confidence_score": float (0.0 to 1.0)
        }
      ]
    }
    """

    # Dynamically extract the allowed exact strings from your Pydantic Enum
    allowed_schema = [e.value for e in StandardColumn]

    system_prompt = f"""
    You are a deterministic Data Engineering AI. Your job is to map incoming CSV column profiles to a strictly defined canonical schema.
    You will NOT receive raw data. You will receive a 'Shape Profile' containing shape features and deterministic security flags.

    CRITICAL VOCABULARY RULE: 
    For each column, the "standardized_column_name" MUST strictly be one of these exact strings:
    {allowed_schema}
    
    Do NOT invent your own column names (e.g. do not output "bank_account_number" or "transaction_id"). 
    If a column does not logically match one of those exact strings, you MUST map it to "UNKNOWN_REQUIRES_REVIEW".

    If 'is_hard_pii' is true, you MUST set your 'is_pii' output flag to true.

    CRITICAL JSON RULE: 
    Your output MUST be a valid JSON object with exactly one root key named "mappings". 
    Example format:
    {{
      "mappings": [
        {{
          "original_column_name": "Gov_Tax_Hash",
          "standardized_column_name": "investor_pan",
          "is_pii": true,
          "confidence_score": 0.99
        }}
      ]
    }}
    """

    print("🧠 Routing schema profile to Gemini 3.8 Flash (Temp: 0.0)...")
    
    response = client.models.generate_content(
        model="gemini-3.8-flash",  # <--- Upgraded to the mandated active endpoint
        contents=[system_prompt, f"Map this schema profile:\n{profile_json_str}"],
        config=types.GenerateContentConfig(
            response_mime_type="application/json",
            temperature=0.0 # Greedy Decoding remains locked
        ),
    )
    
    # Pydantic validates the raw text. If Gemini hallucinates, this will throw a strict error.
    return SchemaMappingResponse.model_validate_json(response.text)

if __name__ == "__main__":
    # Updated test profile utilizing Shape Features rather than raw PII samples
    test_profile = {
        "columns": {
            "Client_Ref_ID_v2": {
                "dtype": "object", "null_percentage": 0.0, 
                "shape_features": {"min_length": 11, "max_length": 11, "unique_ratio": 1.0},
                "deterministic_security": {"is_hard_pii": False, "reason": "No pattern matched"}
            },
            "Tax_Hash_Val": {
                "dtype": "object", "null_percentage": 16.0, 
                "shape_features": {"min_length": 10, "max_length": 10, "unique_ratio": 0.95},
                "deterministic_security": {"is_hard_pii": True, "reason": "PAN Pattern Detected"}
            }
        }
    }
    
    try:
        result = map_columns_with_ai(json.dumps(test_profile))
        print("\n✅ AI Mapping Successful! Here is the validated JSON output:")
        print(result.model_dump_json(indent=2))
    except ValidationError as ve:
        print(f"\n❌ Pydantic caught a validation error (AI hallucinated): {ve}")
    except Exception as e:
        print(f"\n❌ Error connecting to Gemini: {e}")