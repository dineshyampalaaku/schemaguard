import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
import streamlit as st
import pandas as pd
import json
import io
import time
import uuid
import random
import hashlib
from src.generate_data import profile_dataframe
from src.ai_router import map_columns_with_ai, StandardColumn, ColumnMapping
from src.masking_engine import secure_pipeline
from src.registry import AuditRegistry

# ==========================================
# 1. SETUP & STATE
# ==========================================
st.set_page_config(page_title="SchemaGuard | AI Data Gateway", page_icon="🛡️", layout="wide", initial_sidebar_state="expanded")

if "registry" not in st.session_state:
    st.session_state.registry = AuditRegistry()
    
# ADDED THE 3 NEW STATE VARIABLES HERE:
for key in ["schema_fingerprint", "run_id", "file_hash", "pipeline_step", "df_raw", "ai_mapping", "data_profile", "df_processed", "df_quarantine", "processed_csv"]:
    if key not in st.session_state:
        st.session_state[key] = None
        
if st.session_state.pipeline_step is None:
    st.session_state.pipeline_step = "upload"

# ==========================================
# 2. DOMAIN REALISM GENERATOR (WITH POISON PILLS)
# ==========================================
def generate_messy_sample() -> pd.DataFrame:
    names = ["Aisha Sharma", "Rahul Verma", "Priya Reddy", "Vikram Rao", "Sneha Iyer"]
    data = []
    
    # Generate 45 valid rows with Indian Domain constraints
    for _ in range(45):
        # Valid Indian PAN (4th char is P or C)
        pan = f"{random.choice(['ABC','XYX','QWE'])}{random.choice(['P','C'])}{random.choice(['A','B','Z'])}{random.randint(1000, 9999)}{random.choice(['M','N'])}"
        raw_account = f"{random.choice(['058', '920', '001'])}{random.randint(100000000, 999999999)}"
        amount_val = round(random.uniform(10000, 90000), 2)
        if random.choice([True, False]): amount_val = -amount_val # Reversals/Redemptions
        amount_str = f"Rs. {amount_val:,.2f}" if random.random() > 0.5 else str(amount_val)
        date_str = f"{random.randint(10,28):02d}-0{random.randint(1,9)}-2026"
        
        data.append({
            "Gov_Tax_Hash": pan,
            "Route_Dest_Key": raw_account,
            "Beneficiary_Display_Label": random.choice(names),
            "Ledger_Tracking_UUID": str(random.randint(1000000, 9999999)), # Numeric Folio
            "Settled_Value_INR": amount_str,
            "Event_Timestamp_Record": date_str,
            "Distributor_App_Version": f"v{random.randint(1,5)}.0"
        })
        
    # --- INJECT POISON PILLS TO TRIGGER QUARANTINE ---
    data.append({"Gov_Tax_Hash": "ABCX12345Z", "Route_Dest_Key": "058123456", "Beneficiary_Display_Label": "Bad PAN Guy", "Ledger_Tracking_UUID": "1234567", "Settled_Value_INR": "Rs. 10000.00", "Event_Timestamp_Record": "15-05-2026", "Distributor_App_Version": "v1"})
    data.append({"Gov_Tax_Hash": "ABCPA1234Z", "Route_Dest_Key": "058123456", "Beneficiary_Display_Label": "Bad Date Guy", "Ledger_Tracking_UUID": "1234568", "Settled_Value_INR": "Rs. 10000.00", "Event_Timestamp_Record": "30-02-2026", "Distributor_App_Version": "v1"}) # Feb 30
    data.append({"Gov_Tax_Hash": "ABCPB1234Z", "Route_Dest_Key": "058123456", "Beneficiary_Display_Label": "No Money Guy", "Ledger_Tracking_UUID": "1234569", "Settled_Value_INR": "", "Event_Timestamp_Record": "15-05-2026", "Distributor_App_Version": "v1"})
    data.append({"Gov_Tax_Hash": "ABCPC1234Z", "Route_Dest_Key": "058123456", "Beneficiary_Display_Label": "Bad Format Guy", "Ledger_Tracking_UUID": "1234570", "Settled_Value_INR": "Rs. 100.00.00", "Event_Timestamp_Record": "15-05-2026", "Distributor_App_Version": "v1"})
    data.append({"Gov_Tax_Hash": "", "Route_Dest_Key": "058123456", "Beneficiary_Display_Label": "No PAN Guy", "Ledger_Tracking_UUID": "1234571", "Settled_Value_INR": "10000.00", "Event_Timestamp_Record": "15-05-2026", "Distributor_App_Version": "v1"})
    
    random.shuffle(data)
    return pd.DataFrame(data)

def load_sample_to_state():
    st.session_state.df_raw = generate_messy_sample()
    csv_bytes = st.session_state.df_raw.to_csv(index=False).encode('utf-8')
    st.session_state.file_hash = st.session_state.registry.generate_file_hash(csv_bytes)
    st.session_state.run_id = str(uuid.uuid4())
    st.session_state.pipeline_step = "profiling"

# ==========================================
# 3. SIDEBAR
# ==========================================
with st.sidebar:
    st.image("https://cdn-icons-png.flaticon.com/512/2103/2103130.png", width=50) 
    st.title("SchemaGuard")
    st.caption("v3.0.0 | Enterprise Edition")
    st.divider()
    st.markdown("### 🧠 Architecture")
    st.markdown("""
    - **Schema Profiling**: Bounded generator chunking prevents OOM crashes.
    - **Data Minimization**: Only shape metadata is routed to the LLM. 
    - **Fail-Closed Security**: HMAC-SHA-256 masking enforced locally via deterministic regex.
    - **Control Totals**: Cryptographic ledger tracking reconciliation sums in integer Paise.
    """)
    if st.button("Reset Pipeline", type="secondary", use_container_width=True):
        # ADDED THE 3 NEW STATE VARIABLES HERE TO CLEAR PROPERLY:
        for key in ["schema_fingerprint", "run_id", "file_hash", "df_raw", "ai_mapping", "data_profile", "df_processed", "df_quarantine", "processed_csv"]:
            st.session_state[key] = None
        st.session_state.pipeline_step = "upload"
        st.rerun()

# ==========================================
# 4. MAIN PORTAL
# ==========================================
st.title("Enterprise Data Ingestion Gateway")

if st.session_state.pipeline_step == "upload":
    col1, col2 = st.columns([1, 1], gap="large")
    with col1:
        st.subheader("📁 Upload Your Data")
        st.write("Upload a raw CSV from a new distributor. The system will protect leading zeros and identify PII.")
        uploaded_file = st.file_uploader("Upload CSV", type=["csv"], label_visibility="collapsed")
        if uploaded_file is not None:
            st.session_state.df_raw = pd.read_csv(uploaded_file, dtype=str)
            uploaded_file.seek(0)
            st.session_state.file_hash = st.session_state.registry.generate_file_hash(uploaded_file.read())
            st.session_state.run_id = str(uuid.uuid4())
            st.session_state.pipeline_step = "profiling"
            st.rerun()
            
    with col2:
        st.subheader("🧪 Try the Interactive Demo")
        st.write("Generate a chaotic, non-standard financial feed to test the Quarantine Engine.")
        with st.expander("Preview Sample Schema (With Poison Pills)", expanded=True):
            st.dataframe(generate_messy_sample().head(3), use_container_width=True)
        if st.button("🚀 Load Sample Data into Pipeline", type="primary", use_container_width=True):
            load_sample_to_state()
            st.rerun()

elif st.session_state.pipeline_step == "profiling":
    st.subheader("Step 1: Security Scanning & AI Profiling")
    with st.status("Executing Pipeline Constraints...", expanded=True) as status:
        st.write("🔒 Calculating file payload SHA-256 fingerprint...")
        st.session_state.schema_fingerprint = st.session_state.registry.generate_schema_fingerprint(st.session_state.df_raw)
        time.sleep(0.5)
        
        st.write("🛡️ Running local deterministic PII regex detectors...")
        st.session_state.data_profile = profile_dataframe(st.session_state.df_raw)
        profile_json = json.dumps(st.session_state.data_profile)
        time.sleep(0.5)
        
        st.write("🧠 Routing metadata (Zero-PII Exposure) to Gemini...")
        max_retries, retry_delay = 3, 4
        for attempt in range(max_retries):
            try:
                st.session_state.ai_mapping = map_columns_with_ai(profile_json)
                status.update(label="Profiling Complete!", state="complete", expanded=False)
                st.session_state.pipeline_step = "hitl_review"
                st.rerun()
                break 
            except Exception as e:
                if "503" in str(e) or "429" in str(e):
                    if attempt < max_retries - 1:
                        st.warning(f"⚠️ API overloaded. Retrying in {retry_delay}s...")
                        time.sleep(retry_delay)
                        retry_delay *= 2 
                    else:
                        status.update(label="API Exhausted", state="error")
                        st.error("API traffic spike. Please try again.")
                else:
                    status.update(label="API Error", state="error")
                    st.error(f"Routing failed: {e}")
                    break

# --- PHASE 2: HUMAN-IN-THE-LOOP (HITL) REVIEW ---
elif st.session_state.pipeline_step == "hitl_review":
    mappings = st.session_state.ai_mapping.mappings
    unknowns = [m for m in mappings if m.standardized_column_name.value == "UNKNOWN_REQUIRES_REVIEW"]
    knowns = [m for m in mappings if m.standardized_column_name.value != "UNKNOWN_REQUIRES_REVIEW"]
    
    st.subheader("Step 2: Human-in-the-Loop (HITL) Review")
    
    if not unknowns:
        st.success("✅ The AI confidently mapped all columns. No manual intervention required.")
        if st.button("Proceed to Secure Masking", type="primary"):
            st.session_state.pipeline_step = "secure_masking"
            st.rerun()
    else:
        st.warning(f"⚠️ Action Required: AI deferred {len(unknowns)} unfamiliar column(s) to manual review.")
        with st.form("hitl_form", border=True):
            user_decisions = {}
            for u in unknowns:
                orig_col = u.original_column_name
                
                # WSOD FIX: Flattened UI. No st.columns used here!
                st.markdown(f"#### ❓ Unmapped: `{orig_col}`")
                
                profile_data = st.session_state.data_profile["columns"].get(orig_col, {})
                shape = profile_data.get("shape_features", {})
                st.caption(f"Context: Length {shape.get('min_length')}-{shape.get('max_length')}, Unique Ratio: {shape.get('unique_ratio')}")
                
                options = ["DROP_COLUMN"] + [e.value for e in StandardColumn if e.value != "UNKNOWN_REQUIRES_REVIEW"]
                chosen_map = st.selectbox(f"Route for '{orig_col}':", options=options, key=f"sel_{orig_col}")
                
                is_hard_pii = st.session_state.data_profile["columns"].get(orig_col, {}).get("deterministic_security", {}).get("is_hard_pii", False)
                is_pii = st.checkbox(f"Apply HMAC Mask for '{orig_col}'", value=is_hard_pii, disabled=is_hard_pii, key=f"chk_{orig_col}")
                if is_hard_pii: st.caption("🔒 *Locked by Detector*")
                
                user_decisions[orig_col] = {"route": chosen_map, "is_pii": is_pii}
                st.divider()
                
            submitted = st.form_submit_button("Approve & Authorize Pipeline", type="primary")
            
        if submitted:
            new_mappings = list(knowns) 
            for orig_col, decision in user_decisions.items():
                evidence = st.session_state.data_profile["columns"].get(orig_col, {})
                st.session_state.registry.log_decision(st.session_state.run_id, st.session_state.schema_fingerprint, orig_col, decision["route"], decision["is_pii"], "HUMAN_STEWARD", evidence)
                if decision["route"] != "DROP_COLUMN": 
                    new_mappings.append(ColumnMapping(original_column_name=orig_col, standardized_column_name=StandardColumn(decision["route"]), is_pii=decision["is_pii"], confidence_score=1.0))
                    
            for known_mapping in knowns:
                evidence = st.session_state.data_profile["columns"].get(known_mapping.original_column_name, {})
                st.session_state.registry.log_decision(st.session_state.run_id, st.session_state.schema_fingerprint, known_mapping.original_column_name, known_mapping.standardized_column_name.value, known_mapping.is_pii, "AI_ROUTER", evidence)
                    
            st.session_state.ai_mapping.mappings = new_mappings
            st.session_state.pipeline_step = "secure_masking"
            time.sleep(0.1) # Brief buffer to allow React unmount
            st.rerun()

# --- PHASE 4: SECURE MASKING & GOVERNANCE ---
elif st.session_state.pipeline_step == "secure_masking":
    st.subheader("Step 3: Execution & Governance Audit")
    
    # 1. DO THE MATH ONLY ONCE (Guards against Download Button crashes)
    # Guard on df_processed so it can never reach the UI as None
    if st.session_state.df_processed is None:
        with st.spinner("Executing Data Contracts and HMAC Masking..."):
            for mapping in st.session_state.ai_mapping.mappings:
                orig_col = mapping.original_column_name
                if orig_col in st.session_state.data_profile["columns"]:
                    if st.session_state.data_profile["columns"][orig_col]["deterministic_security"]["is_hard_pii"]:
                        mapping.is_pii = True 
                        
            df_processed, df_quarantine, run_metrics = secure_pipeline(st.session_state.df_raw, st.session_state.ai_mapping)
            
            out_buffer = io.StringIO()
            df_processed.to_csv(out_buffer, index=False)
            output_hash = hashlib.sha256(out_buffer.getvalue().encode('utf-8')).hexdigest()
            
            quar_buffer = io.StringIO()
            df_quarantine.to_csv(quar_buffer, index=False)
            quar_hash = hashlib.sha256(quar_buffer.getvalue().encode('utf-8')).hexdigest() if not df_quarantine.empty else "NONE"
            
            try:
                st.session_state.registry.log_run(
                    run_id=st.session_state.run_id,
                    input_hash=st.session_state.file_hash,
                    output_hash=output_hash,
                    quar_hash=quar_hash,
                    model_id="gemini-1.5-flash-001",
                    prompt_hash=hashlib.sha256(b"schema_mapper_v3").hexdigest(), 
                    approver="HUMAN_STEWARD",
                    in_rows=int(run_metrics["input_rows"]),
                    proc_rows=len(df_processed),
                    quar_rows=len(df_quarantine),
                    no_amt_rows=run_metrics["rows_without_amount"],
                    raw_paise=run_metrics["raw_parseable_paise"],
                    proc_cred=run_metrics["processed_credits_paise"],
                    proc_deb=run_metrics["processed_debits_paise"],
                    quar_paise=run_metrics["quarantined_parseable_paise"]
                )
            except Exception:
                pass
                
            # THESE 3 LINES WERE MISSING:
            st.session_state.df_processed = df_processed
            st.session_state.df_quarantine = df_quarantine
            st.session_state.processed_csv = out_buffer.getvalue()
        
    # 2. FLATTENED UI USING CACHED MEMORY (Safe for React & Downloads)
    st.divider()
    st.markdown("### ✅ Processed Zone")
    st.success(f"Successfully processed **{len(st.session_state.df_processed)}** rows. Strictly typed and pseudonymized.")
    st.caption(f"Showing top {min(10, len(st.session_state.df_processed))} rows:")
    st.dataframe(st.session_state.df_processed.head(10).astype(str), use_container_width=True)
    if not st.session_state.df_processed.empty:
        st.download_button(
            label="⬇️ Download Full Processed Dataset", 
            data=st.session_state.processed_csv, 
            file_name="processed.csv", 
            mime="text/csv", 
            type="primary"
        )

    st.divider()
    st.markdown("### ⚠️ Quarantine Zone")
    if not st.session_state.df_quarantine.empty:
        st.error(f"Quarantined **{len(st.session_state.df_quarantine)}** rows due to Data Contract violations.")
        st.caption("Rows that failed domain constraints (e.g., malformed PANs, invalid dates, missing mandatory amounts).")
        st.dataframe(st.session_state.df_quarantine.astype(str), use_container_width=True)
    else:
        st.info("No rows were quarantined.")
            
    st.divider()
    st.markdown("### 🔒 Control-Total Ledger")
    
    st.markdown("**1. Financial Control Totals (Reconciliation)**")
    st.info("Reconciliation Identity: Raw Parseable Total == (Gross Credits - Gross Debits) + Quarantined Total.")
    m_df = st.session_state.registry.fetch_run_metrics(st.session_state.run_id)
    st.dataframe(m_df.astype(str), use_container_width=True)
    
    st.markdown("**2. AI & HITL Routing Decisions (Audit Trail)**")
    st.info("Tracks the specific schema routing decisions made by the AI or Human Steward for this exact file payload.")
    query = f"SELECT * FROM mapping_decisions WHERE run_id = '{st.session_state.run_id}'"
    decision_df = pd.read_sql_query(query, st.session_state.registry.conn)
    st.dataframe(decision_df.astype(str), use_container_width=True)