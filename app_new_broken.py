from flask import Flask, render_template, request, jsonify, session, redirect
from openai import OpenAI
import json
import base64
from datetime import datetime
import os
import tempfile
import uuid
from dotenv import load_dotenv

# Load environment variables
load_dotenv()

# Debug: Check what API key is loaded
api_key_from_env = os.getenv('OPENAI_API_KEY')
print(f"DEBUG: API key from .env: {api_key_from_env[:15] if api_key_from_env else 'None'}...")

app = Flask(__name__)
app.secret_key = 'your-secure-secret-key-2024'  # Change this to a secure secret key

# Configure OpenAI client
openai_client = OpenAI(api_key=api_key_from_env)

# File storage functions for patient data
APP_DATA_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'care_app_data')
os.makedirs(APP_DATA_DIR, exist_ok=True)

def get_session_file_path():
    """Get the file path for storing session data"""
    session_id = session.get('session_id')
    if not session_id:
        session_id = str(uuid.uuid4())
        session['session_id'] = session_id
    return os.path.join(APP_DATA_DIR, f'patient_data_{session_id}.json')

def save_patient_data(patient_data):
    """Save patient data to temporary file"""
    try:
        file_path = get_session_file_path()
        with open(file_path, 'w') as f:
            json.dump(patient_data, f, indent=2)
        print(f"DEBUG: Saved patient data to {file_path}")
        return True
    except Exception as e:
        print(f"ERROR: Failed to save patient data: {str(e)}")
        return False

def load_patient_data():
    """Load patient data from temporary file"""
    try:
        file_path = get_session_file_path()
        if os.path.exists(file_path):
            with open(file_path, 'r') as f:
                data = json.load(f)
            print(f"DEBUG: Loaded patient data from {file_path}")
            return data
        else:
            print(f"DEBUG: No patient data file found at {file_path}")
            return {}
    except Exception as e:
        print(f"ERROR: Failed to load patient data: {str(e)}")
        return {}

def clear_patient_data():
    """Clear patient data file"""
    try:
        file_path = get_session_file_path()
        if os.path.exists(file_path):
            os.remove(file_path)
            print(f"DEBUG: Cleared patient data file {file_path}")
        return True
    except Exception as e:
        print(f"ERROR: Failed to clear patient data: {str(e)}")
        return False

# Error handlers for AJAX requests
@app.errorhandler(404)
def not_found_error(error):
    # Handle favicon requests and other 404s gracefully
    if request.path == '/favicon.ico':
        return '', 204  # No content response for favicon
    if request.is_json or request.path.startswith('/save') or request.path.startswith('/generate'):
        return jsonify({'success': False, 'error': 'Endpoint not found'}), 404
    return redirect('/')  # Redirect to home page instead of using missing 404.html

@app.errorhandler(500)
def internal_error(error):
    if request.is_json or request.path.startswith('/save') or request.path.startswith('/generate'):
        return jsonify({'success': False, 'error': 'Internal server error'}), 500
    return jsonify({'success': False, 'error': 'Internal server error'}), 500

@app.errorhandler(Exception)
def handle_exception(e):
    if request.is_json or request.path.startswith('/save') or request.path.startswith('/generate'):
        return jsonify({'success': False, 'error': str(e)}), 500
    # For non-AJAX requests, let Flask handle it normally
    raise e

def initialize_session():
    """Initialize comprehensive medical session"""
    try:
        if 'patient_data' not in session:
            print("Initializing new patient session")
            session['patient_data'] = {
                'case_category': {},         # Step 1: Case category (accident/illness)
                'registration': {},          # Step 2: Patient registration
                'vitals': {},               # Step 3: Vital signs
                'follow_up_questions': {},  # Step 4: Removed - was LLM-generated follow-up
                'complaints': {},           # Step 5: Open-ended complaints
                'complaint_analysis': {},   # Step 6: LLM complaint analysis
                'diagnosis': {},            # Step 7: Final ICD diagnosis
                'session_id': datetime.now().isoformat(),
                'step_completed': 0,
                'created_at': datetime.now().isoformat(),
                'data_timestamps': {},       # Track when each step's data was last modified
                'llm_timestamps': {}         # Track when LLM responses were generated
            }
        else:
            print("Using existing patient session")
    except Exception as e:
        print(f"Error in initialize_session: {str(e)}")
        session['patient_data'] = {
            'registration': {},
            'vitals': {},
            'follow_up_questions': {},
            'complaints': {},
            'complaint_analysis': {},
            'diagnosis': {},
            'session_id': datetime.now().isoformat(),
            'step_completed': 0,
            'created_at': datetime.now().isoformat(),
            'data_timestamps': {},
            'llm_timestamps': {}
        }

def validate_session_step(required_step):
    """Validate if user has completed required steps using file storage"""
    try:
        print(f"DEBUG: Validating session for required step {required_step}")
        patient_data = load_patient_data()
        if not patient_data:
            print(f"ERROR: Session validation failed: no patient data found")
            print(f"DEBUG: Session ID: {session.get('session_id', 'No session ID')}")
            return False
        
        current_step = patient_data.get('step_completed', 0)
        result = current_step >= required_step
        print(f"DEBUG: Session validation for step {required_step}: {result} (current step: {current_step})")
        print(f"DEBUG: Patient data keys: {list(patient_data.keys())}")
        return result
    except Exception as e:
        print(f"ERROR: Error in validate_session_step: {str(e)}")
        import traceback
        traceback.print_exc()
        return False

def needs_llm_regeneration(step_number):
    """Check if LLM regeneration is needed based on data changes"""
    if 'patient_data' not in session:
        return True
    
    data_timestamps = session['patient_data'].get('data_timestamps', {})
    llm_timestamps = session['patient_data'].get('llm_timestamps', {})
    
    # Always regenerate if no LLM response exists for this step
    if step_number not in llm_timestamps:
        return True
    
    llm_time = llm_timestamps.get(step_number)
    
    # Check if any prerequisite step data has changed since LLM response was generated
    prerequisite_steps = {
        4: [1, 2, 3],        # Step 4: REMOVED - was depend on case category, registration and vitals
        5: [1, 2, 3, 4],     # Step 5 depends on case category, registration, vitals, and follow-up
        6: [1, 2, 3, 4, 5],  # Step 6 depends on all previous steps
        7: [1, 2, 3, 4, 5, 6] # Step 7 depends on all previous steps
    }
    
    for prereq_step in prerequisite_steps.get(step_number, []):
        if prereq_step in data_timestamps:
            data_time = data_timestamps[prereq_step]
            if data_time > llm_time:
                print(f"LLM regeneration needed for step {step_number}: prerequisite step {prereq_step} data changed")
                return True
    
    return False

def update_data_timestamp(step_number):
    """Update timestamp when step data is modified using file storage"""
    try:
        patient_data = load_patient_data()
        if not patient_data:
            patient_data = {'created_at': datetime.now().isoformat()}
        
        if 'data_timestamps' not in patient_data:
            patient_data['data_timestamps'] = {}
        
        # Ensure step_number is always stored as string for JSON serialization
        patient_data['data_timestamps'][str(step_number)] = datetime.now().isoformat()
        save_patient_data(patient_data)
        print(f"Updated data timestamp for step {step_number}")
    except Exception as e:
        print(f"Error updating data timestamp for step {step_number}: {str(e)}")

def update_llm_timestamp(step_number):
    """Update timestamp when LLM response is generated using file storage"""
    try:
        patient_data = load_patient_data()
        if not patient_data:
            patient_data = {'created_at': datetime.now().isoformat()}
        
        if 'llm_timestamps' not in patient_data:
            patient_data['llm_timestamps'] = {}
        
        # Ensure step_number is always stored as string for JSON serialization
        patient_data['llm_timestamps'][str(step_number)] = datetime.now().isoformat()
        save_patient_data(patient_data)
        print(f"Updated LLM timestamp for step {step_number}")
    except Exception as e:
        print(f"Error updating LLM timestamp for step {step_number}: {str(e)}")

def call_gpt4(prompt, context_data=None):
    """Call GPT-4 API with medical expertise"""
    try:
        system_prompt = """You are an expert medical AI assistant with comprehensive knowledge of:
        - Clinical medicine and diagnostics
        - Patient assessment and medical history taking
        - ICD-10 coding and medical terminology
        - Vital signs interpretation and medical parameters
        - Medical imaging and diagnostic procedures
        - Pharmacology and drug interactions
        - Medical guidelines and best practices

        Always provide medically accurate, evidence-based responses. Consider patient safety first.
        Format your responses clearly and professionally."""

        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": prompt}
        ]
        
        if context_data:
            context_text = f"Patient Context: {json.dumps(context_data, indent=2)}"
            messages.append({"role": "user", "content": context_text})
        
        # Set the API key if not already set
        # Get API key
        api_key = os.getenv('OPENAI_API_KEY')
        if not api_key:
            print("WARNING: OpenAI API key not found. Please set OPENAI_API_KEY environment variable.")
            raise Exception("OpenAI API key not found. Please set OPENAI_API_KEY environment variable.")
        
        print(f"DEBUG: Using API key: {api_key[:15]}...{api_key[-4:]}")
        print(f"Making API call to GPT-4 with {len(messages)} messages")
        
        # Create a fresh OpenAI client to ensure we're using the correct API key
        from openai import OpenAI
        fresh_client = OpenAI(api_key=api_key)
        
        # Use the new OpenAI API format (v1.0.0+)
        response = fresh_client.chat.completions.create(
            model="gpt-4o",
            messages=messages,
            max_tokens=2000,
            temperature=0.3
        )
        
        result = response.choices[0].message.content
        print(f"GPT-4 response received successfully: {len(result)} characters")
        return result
        
    except Exception as e:
        print(f"Error calling GPT-4: {str(e)}")
        raise e

def calculate_bmi(height, weight, height_unit='cm', weight_unit='kg'):
    """Calculate BMI from height and weight"""
    try:
        height_val = float(height)
        weight_val = float(weight)
        
        # Convert to metric if needed
        if height_unit == 'inches':
            height_val = height_val * 2.54
        if weight_unit == 'lbs':
            weight_val = weight_val * 0.453592
            
        # Calculate BMI
        height_m = height_val / 100
        bmi = weight_val / (height_m ** 2)
        return round(bmi, 1)
    except:
        return None

def generate_fallback_analysis(patient_data):
    """Generate fallback analysis when GPT-4 fails"""
    complaint_text = ""
    if patient_data.get('complaints'):
        complaint_text = patient_data['complaints'].get('raw_text', '')
    
    # Extract basic labels from complaint text
    basic_labels = []
    common_symptoms = ['pain', 'fever', 'headache', 'nausea', 'vomiting', 'fatigue', 'dizziness', 'cough', 'chest pain', 'abdominal pain']
    
    for symptom in common_symptoms:
        if symptom.lower() in complaint_text.lower():
            basic_labels.append({
                "label": symptom.capitalize(),
                "primary": symptom in ['pain', 'fever', 'headache'],
                "extracted_from": "Patient complaint text",
                "clinical_significance": f"{symptom.capitalize()} requires clinical evaluation"
            })
    
    if not basic_labels:
        basic_labels.append({
            "label": "General symptoms",
            "primary": True,
            "extracted_from": "Patient complaint text",
            "clinical_significance": "Patient-reported symptoms require medical assessment"
        })
    
    # Generate questions with proper radio button options
    questions = []
    for i, label in enumerate(basic_labels[:8]):  # Limit to 8 questions
        if 'pain' in label['label'].lower():
            questions.append({
                "question": f"How would you describe the intensity of your {label['label'].lower()}?",
                "purpose": "Assess pain severity for clinical evaluation",
                "category": "symptom_analysis",
                "options": [
                    {"value": "mild", "text": "Mild (1-3 out of 10)", "clinical_significance": "Low intensity pain"},
                    {"value": "moderate", "text": "Moderate (4-6 out of 10)", "clinical_significance": "Moderate pain affecting daily activities"},
                    {"value": "severe", "text": "Severe (7-8 out of 10)", "clinical_significance": "High intensity pain requiring attention"},
                    {"value": "extreme", "text": "Extreme (9-10 out of 10)", "clinical_significance": "Severe pain requiring immediate care"}
                ]
            })
        elif 'fever' in label['label'].lower():
            questions.append({
                "question": "How long have you had fever symptoms?",
                "purpose": "Determine fever duration for diagnosis",
                "category": "symptom_analysis",
                "options": [
                    {"value": "hours", "text": "A few hours", "clinical_significance": "Acute onset fever"},
                    {"value": "1-2days", "text": "1-2 days", "clinical_significance": "Recent onset fever"},
                    {"value": "3-7days", "text": "3-7 days", "clinical_significance": "Ongoing fever requiring evaluation"},
                    {"value": "week_plus", "text": "More than a week", "clinical_significance": "Prolonged fever needs investigation"}
                ]
            })
        else:
            questions.append({
                "question": f"How often do you experience {label['label'].lower()}?",
                "purpose": "Assess symptom frequency",
                "category": "symptom_analysis",
                "options": [
                    {"value": "constant", "text": "Constantly", "clinical_significance": "Persistent symptom"},
                    {"value": "frequent", "text": "Several times a day", "clinical_significance": "Frequent occurrence"},
                    {"value": "occasional", "text": "Occasionally", "clinical_significance": "Intermittent symptom"},
                    {"value": "rare", "text": "Rarely", "clinical_significance": "Infrequent occurrence"}
                ]
            })
    
    return {
        "complaint_labels": basic_labels,
        "features_for_labels": [
            {
                "label": label["label"],
                "features": [
                    {
                        "feature": "Presence",
                        "value": "Present",
                        "clinical_relevance": "Patient reports this symptom"
                    },
                    {
                        "feature": "Severity",
                        "value": "To be determined",
                        "clinical_relevance": "Severity assessment needed"
                    }
                ]
            } for label in basic_labels
        ],
        "feature_label_matrix": [
            {
                "feature": "Patient-reported symptoms",
                "associated_labels": [label["label"] for label in basic_labels],
                "strength": "moderate",
                "diagnostic_value": "Self-reported symptoms provide initial assessment direction"
            }
        ],
        "correlated_labels": [
            {
                "primary_label": basic_labels[0]["label"] if basic_labels else "General symptoms",
                "correlated_label": basic_labels[1]["label"] if len(basic_labels) > 1 else "Associated symptoms",
                "correlation_type": "commonly_associated",
                "clinical_significance": "Symptoms often present together in various conditions",
                "example": "Multiple symptoms may indicate systemic condition requiring evaluation"
            }
        ],
        "correlated_questions": questions,
        "medical_imaging_recommendations": [
            {
                "imaging_type": "Blood test",
                "reason": "Basic laboratory workup for symptom evaluation",
                "urgency": "routine",
                "uploadable": True,
                "target_labels": [label["label"] for label in basic_labels]
            },
            {
                "imaging_type": "X-ray",
                "reason": "Imaging if physical symptoms suggest structural issues",
                "urgency": "routine",
                "uploadable": True,
                "target_labels": [label["label"] for label in basic_labels if 'pain' in label["label"].lower()]
            }
        ]
    }

def generate_fallback_icd_diagnosis(patient_data):
    """Generate fallback ICD diagnosis when GPT-4 fails"""
    
    # Get basic patient info for diagnosis context
    registration = patient_data.get('registration', {})
    age = registration.get('calculated_age') or registration.get('age', 'Unknown')
    gender = registration.get('gender', 'Unknown')
    vitals = patient_data.get('vitals', {})
    complaints = patient_data.get('complaints', {})
    
    # Basic ICD codes based on common presentations
    fallback_diagnoses = [
        {
            "rank": 1,
            "icd_code": "Z00.00",
            "disease_name": "Encounter for general adult medical examination without abnormal findings",
            "common_name": "General health checkup",
            "confidence_percentage": 70,
            "evidence_score": "MEDIUM",
            "supporting_data": ["Patient presenting for medical assessment"],
            "icd_category": "General Medical",
            "clinical_reasoning": "Default diagnosis for general medical evaluation without specific abnormal findings"
        },
        {
            "rank": 2,
            "icd_code": "R50.9",
            "disease_name": "Fever, unspecified",
            "common_name": "Fever of unknown origin",
            "confidence_percentage": 50,
            "evidence_score": "LOW",
            "supporting_data": ["General symptom assessment"],
            "icd_category": "Symptoms and Signs",
            "clinical_reasoning": "Common presenting symptom requiring evaluation"
        },
        {
            "rank": 3,
            "icd_code": "R06.02",
            "disease_name": "Shortness of breath",
            "common_name": "Difficulty breathing",
            "confidence_percentage": 45,
            "evidence_score": "LOW",
            "supporting_data": ["Respiratory symptom evaluation"],
            "icd_category": "Respiratory",
            "clinical_reasoning": "Common respiratory complaint"
        }
    ]
    
    # Adjust based on actual patient data if available
    if complaints.get('raw_text'):
        complaint_text = complaints['raw_text'].lower()
        if 'pain' in complaint_text:
            fallback_diagnoses.insert(1, {
                "rank": 2,
                "icd_code": "R52",
                "disease_name": "Pain, unspecified",
                "common_name": "General pain",
                "confidence_percentage": 60,
                "evidence_score": "MEDIUM",
                "supporting_data": ["Patient reports pain symptoms"],
                "icd_category": "Symptoms and Signs",
                "clinical_reasoning": "Patient-reported pain requiring evaluation"
            })
    
    return {
        "icd_diagnoses": fallback_diagnoses[:10],  # Max 10 diagnoses
        "primary_icd": {
            "icd_code": fallback_diagnoses[0]["icd_code"],
            "disease_name": fallback_diagnoses[0]["disease_name"],
            "confidence": f"{fallback_diagnoses[0]['confidence_percentage']}%",
            "rationale": "Most appropriate diagnosis based on available information"
        },
        "system_analysis": {
            "total_data_points": "Limited data available for analysis",
            "key_indicators": ["Basic patient presentation", "General medical assessment"],
            "excluded_codes": ["Specific disease codes pending additional evaluation"],
            "diagnostic_certainty": "Low - requires additional clinical assessment"
        },
        "icd_coding_notes": {
            "coding_methodology": "Conservative approach using general diagnostic codes",
            "differential_approach": "Broad differential pending additional information",
            "limitations": "Limited patient data available for specific diagnosis"
        }
    }

def save_step_based_patient_data(step_number, form_data, ai_data=None, files_data=None):
    """
    Save all patient data in a highly organized step-based structure
    Each step has its own section with all values saved (user input, AI-generated, dynamic)
    One-to-one mapping between steps and data for easy reference
    
    OVERWRITE LOGIC:
    - If a field is provided in new data, it replaces the existing value
    - If a field is not provided (None, empty string, or missing), it's removed from storage
    - This ensures clean data without stale values
    """
    try:
        # Load existing data or create new with proper structure
        patient_data = load_patient_data() or {}
        
        # Initialize with metadata if new file
        if not patient_data:
            patient_data = {
                'session_info': {
                    'session_id': session.get('session_id', str(uuid.uuid4())),
                    'created_at': datetime.now().isoformat(),
                    'last_updated': datetime.now().isoformat()
                },
                'step1': {},
                'step2': {},
                'step3': {},
                'step4': {},
                'step5': {},
                'step6': {},
                'step7': {},
                'step_completion_status': {}
            }
        
        # Clean function to remove any existing suffixes before saving
        def clean_value(value):
            """Remove -A and -O suffixes if they exist"""
            if isinstance(value, str) and (value.endswith('-A') or value.endswith('-O')):
                return value[:-2]
            return value
        
        def is_valid_value(value, field_name=None):
            """Check if a value should be saved (not None, not empty string, not just whitespace, not 'none' values for certain fields)"""
            print(f"🔍 is_valid_value called: field='{field_name}', value='{value}'")
            
            if value is None:
                print(f"❌ REJECTED: {field_name} - value is None")
                return False
            if isinstance(value, str):
                # Convert to lowercase for comparison
                clean_value = value.strip().lower()
                print(f"🔤 Cleaned value: '{clean_value}'")
                
                # Don't save empty strings or whitespace
                if not clean_value:
                    print(f"❌ REJECTED: {field_name} - empty string")
                    return False
                
                # Field-specific filtering for medical conditions that use "none"/"no" to indicate absence
                # Note: For fields like lung_congestion, "none" is a valid selection meaning "no congestion"
                text_input_medical_fields = [
                    'infection_type', 'medical_condition', 'symptoms',
                    'complications', 'allergies', 'current_medications', 'ecg_findings'
                ]
                
                if field_name and field_name in text_input_medical_fields:
                    print(f"🏥 Text medical field detected: {field_name}")
                    # For text input medical condition fields, "none", "no", "normal" etc. mean "no condition present"
                    if clean_value in ['none', 'no', 'normal', 'n/a', 'na', 'not applicable', 'nil', 'nothing']:
                        print(f"❌ REJECTED: {field_name} - medical condition 'none' value: '{clean_value}'")
                        return False
                
                # Special handling for ECG availability
                if field_name == 'ecg_available' and clean_value == 'no':
                    print(f"✅ ACCEPTED: {field_name} - ECG 'no' is valid")
                    # For ECG availability, "no" is a valid response meaning "ECG not available"
                    return True
                    
            if isinstance(value, dict) and not value:
                print(f"❌ REJECTED: {field_name} - empty dict")
                return False
            if isinstance(value, list) and not value:
                print(f"❌ REJECTED: {field_name} - empty list")
                return False
            
            print(f"✅ ACCEPTED: {field_name} - value passed all checks")
            return True
        
        # Clean and filter form data - only save valid values
        cleaned_form_data = {}
        for key, value in form_data.items():
            print(f"🔍 FILTERING: {key} = '{value}'")
            if is_valid_value(value, key):
                cleaned_form_data[key] = clean_value(value)
                print(f"✅ KEPT: {key} = '{clean_value(value)}'")
            else:
                print(f"❌ REMOVED: {key} = '{value}' (filtered out by is_valid_value)")
        
        print(f"📝 FINAL CLEANED DATA: {cleaned_form_data}")
        
        # Clean and filter AI data - only save valid values
        cleaned_ai_data = {}
        if ai_data:
            for key, value in ai_data.items():
                if is_valid_value(value, key):
                    cleaned_ai_data[key] = clean_value(value)
        
        # Clean and filter files data - only save valid values
        cleaned_files_data = {}
        if files_data:
            for key, value in files_data.items():
                if is_valid_value(value, key):
                    cleaned_files_data[key] = value
        
        print(f"📝 OVERWRITE MODE - Step {step_number} data being completely replaced")
        print(f"   Form fields being saved: {list(cleaned_form_data.keys())}")
        print(f"   AI fields being saved: {list(cleaned_ai_data.keys())}")
        print(f"   File fields being saved: {list(cleaned_files_data.keys())}")
        
        # Update session metadata
        patient_data['session_info']['last_updated'] = datetime.now().isoformat()
        if f'step{step_number}' not in patient_data['session_info']:
            patient_data['session_info'][f'highest_step_completed'] = max(
                patient_data['session_info'].get('highest_step_completed', 0), 
                step_number
            )
        
        # STEP 1: Case Category and Basic Info
        if step_number == 1:
            # Completely replace step1 data with new data (overwrite mode)
            patient_data['step1'] = {
                'step_name': 'Case Category Selection',
                'form_data': cleaned_form_data,
                'ai_generated_data': cleaned_ai_data,
                'files_uploaded': cleaned_files_data,
                'timestamp': datetime.now().isoformat(),
                'data_source': 'user_input',
                'step_completed': True
            }
            print(f"✅ Step 1 data completely overwritten")
        
        # STEP 2: Patient Registration
        elif step_number == 2:
            # Completely replace step2 data with new data (overwrite mode)
            patient_data['step2'] = {
                'step_name': 'Patient Registration',
                'form_data': cleaned_form_data,
                'ai_generated_data': cleaned_ai_data,
                'files_uploaded': cleaned_files_data,
                'timestamp': datetime.now().isoformat(),
                'data_source': 'user_input_and_extraction',
                'step_completed': True
            }
            print(f"✅ Step 2 data completely overwritten")
        
        # STEP 3: Vital Signs and Medical Photos
        elif step_number == 3:
            # Completely replace step3 data with new data (overwrite mode)
            patient_data['step3'] = {
                'step_name': 'Vital Signs & Medical Photos',
                'form_data': cleaned_form_data,
                'ai_generated_data': cleaned_ai_data,
                'files_uploaded': cleaned_files_data,
                'timestamp': datetime.now().isoformat(),
                'data_source': 'user_input_and_analysis',
                'step_completed': True
            }
            print(f"✅ Step 3 data completely overwritten")
        
        # STEP 4: Medical Records, Contact & Medications
        elif step_number == 4:
            # Completely replace step4 data with new data (overwrite mode)
            patient_data['step4'] = {
                'step_name': 'Medical Records & Contact Information',
                'form_data': cleaned_form_data,
                'ai_generated_data': cleaned_ai_data,
                'files_uploaded': cleaned_files_data,
                'timestamp': datetime.now().isoformat(),
                'data_source': 'user_input_and_analysis',
                'step_completed': True
            }
            print(f"✅ Step 4 data completely overwritten")
        
        # STEP 5: Complaints and Symptoms
        elif step_number == 5:
            # Completely replace step5 data with new data (overwrite mode)
            patient_data['step5'] = {
                'step_name': 'Complaints & Symptoms',
                'form_data': cleaned_form_data,
                'ai_generated_data': cleaned_ai_data,
                'files_uploaded': cleaned_files_data,
                'timestamp': datetime.now().isoformat(),
                'data_source': 'user_input_and_ai_analysis',
                'step_completed': True
            }
            print(f"✅ Step 5 data completely overwritten")
        
        # STEP 6: Analysis and Diagnosis
        elif step_number == 6:
            # Completely replace step6 data with new data (overwrite mode)
            patient_data['step6'] = {
                'step_name': 'Analysis & Diagnosis',
                'form_data': cleaned_form_data,
                'ai_generated_data': cleaned_ai_data,
                'files_uploaded': cleaned_files_data,
                'timestamp': datetime.now().isoformat(),
                'data_source': 'ai_analysis',
                'step_completed': True
            }
            print(f"✅ Step 6 data completely overwritten")
        
        # STEP 7: Report Generation
        elif step_number == 7:
            # Completely replace step7 data with new data (overwrite mode)
            patient_data['step7'] = {
                'step_name': 'Medical Report',
                'form_data': cleaned_form_data,
                'ai_generated_data': cleaned_ai_data,
                'files_uploaded': cleaned_files_data,
                'timestamp': datetime.now().isoformat(),
                'data_source': 'ai_report_generation',
                'step_completed': True
            }
            print(f"✅ Step 7 data completely overwritten")
        
        # Update step completion status
        step_key = f'step{step_number}'
        patient_data['step_completion_status'][step_key] = {
            'completed': True,
            'timestamp': datetime.now().isoformat(),
            'form_fields_count': len(cleaned_form_data),
            'ai_fields_count': len(cleaned_ai_data),
            'files_count': len(cleaned_files_data)
        }
        
        # Update the step_completed field that validate_session_step checks
        current_step_completed = patient_data.get('step_completed', 0)
        patient_data['step_completed'] = max(current_step_completed, step_number)
        print(f"✅ Updated step_completed to {patient_data['step_completed']}")
        
        # Save to file with overwrite protection
        success = save_patient_data(patient_data)
        if success:
            print(f"✅ Step-based data saved successfully for step {step_number}")
            print(f"   📋 Form fields: {len(cleaned_form_data)}")
            print(f"   🤖 AI fields: {len(cleaned_ai_data)}")
            print(f"   📎 Files: {len(cleaned_files_data)}")
            return True
        else:
            print(f"❌ Failed to save step-based data for step {step_number}")
            return False
            
    except Exception as e:
        print(f"❌ Error in save_step_based_patient_data: {str(e)}")
        import traceback
        traceback.print_exc()
        return False

def validate_overwrite_behavior():
    """
    Validation function to demonstrate proper overwrite behavior:
    - If a field is provided in new data, it replaces the existing value
    - If a field is not provided (None, empty string, or missing), it's removed from storage
    - This ensures clean data without stale values
    """
    print("🔍 OVERWRITE BEHAVIOR VALIDATION")
    print("="*50)
    print("✅ When saving step data:")
    print("   • Provided fields → Replace existing values")
    print("   • Empty/missing fields → Remove from storage") 
    print("   • No merge or append - complete replacement")
    print("   • Prevents stale data accumulation")
    print("   • Ensures data integrity and consistency")
    print("="*50)

def get_step_data(step_number):
    """
    Retrieve data for a specific step from the step-based structure
    """
    try:
        patient_data = load_patient_data()
        if not patient_data:
            return {}
        
        step_key = f'step{step_number}'
        if step_key in patient_data:
            return patient_data[step_key]
        
        return {}
    except Exception as e:
        print(f"Error retrieving step {step_number} data: {str(e)}")
        return {}

def get_all_patient_data():
    """
    Retrieve all patient data in organized step-based format
    """
    try:
        patient_data = load_patient_data()
        if not patient_data:
            return {}
        
        organized_data = {
            'session_info': patient_data.get('session_info', {}),
            'steps': {},
            'completion_status': patient_data.get('step_completion_status', {})
        }
        
        # Collect all step data
        for step_num in range(1, 8):
            step_key = f'step{step_num}'
            if step_key in patient_data:
                organized_data['steps'][step_key] = patient_data[step_key]
        
        return organized_data
    except Exception as e:
        print(f"Error retrieving all patient data: {str(e)}")
        return {}

def save_comprehensive_patient_data(step_number, form_data, ai_data=None, files_data=None):
    """
    Legacy function that now calls the new step-based save function
    """
    return save_step_based_patient_data(step_number, form_data, ai_data, files_data)

def migrate_legacy_data_to_step_based():
    """
    Migrate existing patient data to new step-based structure
    """
    try:
        patient_data = load_patient_data()
        if not patient_data:
            return False
        
        # Check if already in new format
        if 'step1' in patient_data or 'session_info' in patient_data:
            print("📊 Data already in new step-based format")
            return True
        
        print("🔄 Migrating legacy data to step-based structure...")
        
        # Create new structure
        new_data = {
            'session_info': {
                'session_id': patient_data.get('session_id', str(uuid.uuid4())),
                'created_at': patient_data.get('created_at', datetime.now().isoformat()),
                'last_updated': datetime.now().isoformat(),
                'highest_step_completed': patient_data.get('step_completed', 0)
            },
            'step1': {},
            'step2': {},
            'step3': {},
            'step4': {},
            'step5': {},
            'step6': {},
            'step7': {},
            'step_completion_status': {}
        }
        
        # Migrate step 1 data (case category)
        if 'case_category' in patient_data:
            new_data['step1'] = {
                'step_name': 'Case Category Selection',
                'form_data': patient_data['case_category'],
                'ai_generated_data': {},
                'files_uploaded': {},
                'timestamp': patient_data['case_category'].get('completed_at', datetime.now().isoformat()),
                'data_source': 'user_input',
                'step_completed': True
            }
            new_data['step_completion_status']['step_1'] = {
                'completed': True,
                'completed_at': patient_data['case_category'].get('completed_at', datetime.now().isoformat()),
                'data_saved': True
            }
        
        # Migrate step 2 data (registration)
        if 'registration' in patient_data:
            reg_data = patient_data['registration']
            
            # Clean suffixes from legacy data
            cleaned_reg_data = {}
            for key, value in reg_data.items():
                if isinstance(value, str) and (value.endswith('-A') or value.endswith('-O')):
                    cleaned_reg_data[key] = value[:-2]
                elif key not in ['action_data', 'outcome_data', 'completed_at', 'action_fields_processed', 'outcome_fields_processed']:
                    cleaned_reg_data[key] = value
            
            new_data['step2'] = {
                'step_name': 'Patient Registration',
                'form_data': cleaned_reg_data,
                'ai_generated_data': {
                    'aadhaar_extraction': reg_data.get('aadhaar_extraction', {}),
                    'emr_insights': reg_data.get('emr_insights', '')
                },
                'files_uploaded': {},
                'timestamp': reg_data.get('completed_at', datetime.now().isoformat()),
                'data_source': 'user_input_and_extraction',
                'step_completed': True
            }
            new_data['step_completion_status']['step_2'] = {
                'completed': True,
                'completed_at': reg_data.get('completed_at', datetime.now().isoformat()),
                'data_saved': True
            }
        
        # Migrate step 3 data (vitals)
        if 'vitals' in patient_data:
            vitals_data = patient_data['vitals']
            
            # Separate AI insights from form data
            form_data = {}
            ai_data = {}
            
            for key, value in vitals_data.items():
                if 'ai_insights' in key or 'photo_analysis' in key:
                    ai_data[key] = value
                elif key not in ['completed_at']:
                    form_data[key] = value
            
            new_data['step3'] = {
                'step_name': 'Vital Signs & Medical Photos',
                'form_data': form_data,
                'ai_generated_data': ai_data,
                'files_uploaded': {},
                'timestamp': vitals_data.get('completed_at', datetime.now().isoformat()),
                'data_source': 'user_input_and_analysis',
                'step_completed': True
            }
            new_data['step_completion_status']['step_3'] = {
                'completed': True,
                'completed_at': vitals_data.get('completed_at', datetime.now().isoformat()),
                'data_saved': True
            }
        
        # Migrate other steps if they exist
        step_map = {
            'step4_data': ('step4', 'Medical Records & Contact Information'),
            'complaints': ('step5', 'Complaints & Symptoms'),
            'complaint_analysis': ('step6', 'Complaint Analysis'),
            'diagnosis': ('step7', 'Final Diagnosis')
        }
        
        for legacy_key, (new_key, step_name) in step_map.items():
            if legacy_key in patient_data:
                new_data[new_key] = {
                    'step_name': step_name,
                    'form_data': patient_data[legacy_key],
                    'ai_generated_data': {},
                    'files_uploaded': {},
                    'timestamp': datetime.now().isoformat(),
                    'data_source': 'migrated_legacy',
                    'step_completed': True
                }
        
        # Preserve some legacy fields for compatibility
        new_data['step_completed'] = patient_data.get('step_completed', 0)
        new_data['last_updated'] = datetime.now().isoformat()
        new_data['data_timestamps'] = patient_data.get('data_timestamps', {})
        new_data['llm_timestamps'] = patient_data.get('llm_timestamps', {})
        
        # Save migrated data
        success = save_patient_data(new_data)
        if success:
            print("✅ Legacy data migrated successfully to step-based structure")
            return True
        else:
            print("❌ Failed to save migrated data")
            return False
        
    except Exception as e:
        print(f"❌ Error migrating legacy data: {str(e)}")
        import traceback
        traceback.print_exc()
        return False

@app.route('/migrate_data', methods=['POST'])
def migrate_data():
    """Admin route to migrate legacy data to new structure"""
    try:
        success = migrate_legacy_data_to_step_based()
        return jsonify({
            'success': success,
            'message': 'Data migration completed successfully' if success else 'Data migration failed'
        })
    except Exception as e:
        return jsonify({'success': False, 'error': f'Migration error: {str(e)}'})

@app.route('/test_step_structure', methods=['GET'])
def test_step_structure():
    """Test route to verify the new step-based structure"""
    try:
        all_data = get_all_patient_data()
        
        # Analyze structure
        structure_info = {
            'has_session_info': 'session_info' in all_data,
            'has_steps': 'steps' in all_data,
            'available_steps': list(all_data.get('steps', {}).keys()),
            'completion_status': all_data.get('completion_status', {}),
            'total_data_size': len(str(all_data)),
        }
        
        # Test data retrieval for each step
        step_tests = {}
        for step_num in range(1, 8):
            step_data = get_step_data(step_num)
            step_tests[f'step{step_num}'] = {
                'has_data': bool(step_data),
                'form_fields': len(step_data.get('form_data', {})),
                'ai_fields': len(step_data.get('ai_generated_data', {})),
                'files': len(step_data.get('files_uploaded', {})),
                'completed': step_data.get('step_completed', False)
            }
        
        return jsonify({
            'success': True,
            'structure_info': structure_info,
            'step_tests': step_tests,
            'raw_data_sample': {k: str(v)[:100] + '...' if len(str(v)) > 100 else v 
                               for k, v in list(all_data.items())[:3]}
        })
        
    except Exception as e:
        return jsonify({'success': False, 'error': f'Test error: {str(e)}'})

# Routes
@app.route('/')
def home():
    initialize_session()
    return render_template('index.html')

# Session management routes
@app.route('/get_session_info')
def get_session_info():
    initialize_session()
    patient_data = session.get('patient_data', {})
    return jsonify({
        'success': True,
        'step_completed': patient_data.get('step_completed', 0),
        'session_id': patient_data.get('session_id', '')
    })

@app.route('/clear_session', methods=['POST'])
def clear_session():
    session.clear()
    return jsonify({'success': True, 'message': 'Session cleared successfully'})

# Step 1: Case Category Selection
@app.route('/step1')
def step1():
    initialize_session()
    return render_template('step1.html')

@app.route('/save_case_category', methods=['POST'])
def save_case_category():
    try:
        print("✅ Starting save_case_category")
        initialize_session()
        
        # Get request data
        data = request.get_json()
        case_category = data.get('case_category')
        case_description = data.get('case_description', '')
        
        if not case_category or case_category not in ['accident', 'illness']:
            return jsonify({'success': False, 'error': 'Invalid case category selected'})
        
        # Prepare form data for step-based saving
        form_data = {
            'case_category': case_category,
            'case_description': case_description if case_description else ''
        }
        
        # Use new step-based save function
        success = save_step_based_patient_data(
            step_number=1,
            form_data=form_data,
            ai_data={},
            files_data={}
        )
        
        if not success:
            return jsonify({'success': False, 'error': 'Failed to save case category data'})
        
        # Keep minimal data in session for navigation
        if 'patient_data' not in session:
            session['patient_data'] = {}
        session['patient_data']['step_completed'] = 1
        session.modified = True
        
        print(f"✅ Case category saved successfully: {case_category}")
        return jsonify({'success': True, 'message': 'Case category saved successfully'})
        
    except Exception as e:
        print(f"❌ Error in save_case_category: {str(e)}")
        return jsonify({'success': False, 'error': f'Failed to save case category: {str(e)}'})

def invalidate_downstream_steps(from_step):
    """Clear data from downstream steps when earlier step is modified"""
    try:
        patient_data = session.get('patient_data', {})
        
        if from_step <= 1:
            # Clear all downstream data from step 2 onwards
            patient_data['registration'] = {}
            patient_data['vitals'] = {}
            patient_data['follow_up_questions'] = {}
            patient_data['complaints'] = {}
            patient_data['complaint_analysis'] = {}
            patient_data['diagnosis'] = {}
        elif from_step <= 2:
            # Clear from step 3 onwards
            patient_data['vitals'] = {}
            patient_data['follow_up_questions'] = {}
            patient_data['complaints'] = {}
            patient_data['complaint_analysis'] = {}
            patient_data['diagnosis'] = {}
        elif from_step <= 3:
            # Clear from step 5 onwards (step 4 removed)
            patient_data['follow_up_questions'] = {}
            patient_data['complaints'] = {}
            patient_data['complaint_analysis'] = {}
            patient_data['diagnosis'] = {}
        elif from_step <= 4:
            # Clear from step 5 onwards
            patient_data['complaints'] = {}
            patient_data['complaint_analysis'] = {}
            patient_data['diagnosis'] = {}
        elif from_step <= 5:
            # Clear from step 6 onwards
            patient_data['complaint_analysis'] = {}
            patient_data['diagnosis'] = {}
        elif from_step <= 6:
            # Clear diagnosis only
            patient_data['diagnosis'] = {}
        
        # Reset step completed to current step
        patient_data['step_completed'] = from_step
        session.modified = True
        print(f"Invalidated downstream steps from step {from_step}")
    except Exception as e:
        print(f"Error invalidating downstream steps from step {from_step}: {str(e)}")

# Step 2: Patient Registration
@app.route('/step2')
def step2():
    if not validate_session_step(1):
        return redirect('/')
    return render_template('step2.html')

# Global mapping for Action (A) and Outcome (O) categories for Step 2
STEP2_FIELD_CATEGORIES = {
    # Action fields (for documentation and doctor identification)
    'full_name': 'A',
    'address': 'A',
    'phone': 'A',
    'email': 'A',
    'language': 'A',
    'emergency_name': 'A',
    'emergency_relation': 'A',
    'emergency_phone': 'A',
    'marital_status': 'A',
    'education_level': 'A',
    'employment_status': 'A',
    'economic_status': 'A',
    'income_source': 'A',
    'family_history': 'A',
    'emr_existing': 'A',
    'emr_register': 'A',
    'insurance_doc': 'A',
    'vaccine_doc': 'A',
    'health_card': 'A',
    'aadhar_front': 'A',
    'aadhar_back': 'A',
    'aadhar_combined': 'A',
    
    # Outcome fields (required for diagnosis)
    'date_of_birth': 'O',  # For age calculation
    'calculated_age': 'O',
    'gender': 'O',
    'occupation': 'O',
    'occupation_detail': 'O',
    'diabetes': 'O',
    'hypertension': 'O',
    'asthma': 'O',
    'heart_disease': 'O'
}

def categorize_step2_data(form_data):
    """Categorize Step 2 data into Action and Outcome categories"""
    action_data = {}
    outcome_data = {}
    
    for field_name, value in form_data.items():
        category = STEP2_FIELD_CATEGORIES.get(field_name, 'A')  # Default to Action
        
        if category == 'A':
            action_data[field_name] = value
        else:
            outcome_data[field_name] = value
    
    return action_data, outcome_data

@app.route('/save_registration', methods=['POST'])
def save_registration():
    try:
        print("✅ Starting save_registration")
        initialize_session()
        
        # Validate that Step 1 (case category) is completed
        if not validate_session_step(1):
            return jsonify({'success': False, 'error': 'Please complete case category selection first'})
        
        # Check if this is a modification of existing data
        patient_data = load_patient_data()
        existing_step2 = get_step_data(2)
        is_modification = bool(existing_step2)
        
        # Collect all form data
        form_data = {}
        form_fields = [
            'full_name', 'date_of_birth', 'gender', 'address', 'phone', 'email',
            'language', 'emergency_name', 'emergency_relation', 'emergency_phone',
            'occupation', 'occupation_detail', 'marital_status', 'education_level',
            'employment_status', 'economic_status', 'income_source',
            'diabetes', 'hypertension', 'asthma', 'heart_disease', 'family_history',
            'calculated_age', 'lab_reports', 'medical_images', 'signaling_reports',
            'emr_existing', 'emr_register', 'currently_pregnant', 'pregnancy_month', 
            'recent_childbirth'
        ]
        
        for field in form_fields:
            value = request.form.get(field, '')
            if value:  # Only store non-empty values
                form_data[field] = value.strip()
        
        # Handle file uploads
        files_data = {}
        file_fields = ['aadhar_front', 'aadhar_back', 'aadhar_combined', 'insurance_doc', 'vaccine_doc', 'health_card']
        for field in file_fields:
            if field in request.files:
                file = request.files[field]
                if file and file.filename:
                    files_data[field] = {
                        'filename': file.filename,
                        'upload_timestamp': datetime.now().isoformat(),
                        'field_name': field,
                        'content_type': getattr(file, 'content_type', 'unknown')
                    }
                    print(f"📎 File uploaded for {field}: {file.filename}")
        
        # Collect AI data (like Aadhaar extraction, EMR analysis)
        ai_data = {}
        if 'aadhaar_extraction' in session.get('patient_data', {}).get('registration', {}):
            ai_data['aadhaar_extraction'] = session['patient_data']['registration']['aadhaar_extraction']
        if 'emr_insights' in session.get('patient_data', {}).get('registration', {}):
            ai_data['emr_insights'] = session['patient_data']['registration']['emr_insights']
        
        print(f"📋 Registration data collected: {len(form_data)} form fields")
        print(f"📎 Files uploaded: {len(files_data)}")
        print(f"🤖 AI data collected: {len(ai_data)}")
        
        # Use new step-based save function
        success = save_step_based_patient_data(
            step_number=2,
            form_data=form_data,
            ai_data=ai_data,
            files_data=files_data
        )
        
        if not success:
            return jsonify({'success': False, 'error': 'Failed to save registration data'})
        
        # If this is a modification, invalidate downstream steps
        if is_modification:
            invalidate_downstream_steps(2)
        
        # Keep minimal data in session for navigation
        if 'patient_data' not in session:
            session['patient_data'] = {}
        session['patient_data']['step_completed'] = 2
        session.modified = True
        
        print("✅ Registration saved successfully")
        return jsonify({
            'success': True, 
            'message': 'Registration completed successfully',
            'form_fields': len(form_data),
            'files_uploaded': len(files_data),
            'ai_data_fields': len(ai_data)
        })
        
    except Exception as e:
        print(f"❌ Error in save_registration: {str(e)}")
        return jsonify({'success': False, 'error': f'Failed to save registration: {str(e)}'})

# Helper function to get diagnosis-relevant data from Step 1
def get_step1_diagnosis_data():
    """Extract only diagnosis-relevant (Outcome) data from Step 1"""
    if 'patient_data' not in session or 'registration' not in session['patient_data']:
        return {}
    
    registration = session['patient_data']['registration']
    return registration.get('outcome_data', {})

@app.route('/analyze_emr', methods=['POST'])
def analyze_emr():
    """Analyze uploaded EMR document using LLM"""
    try:
        if 'emr_file' not in request.files:
            return jsonify({'success': False, 'error': 'No EMR file uploaded'})
        
        file = request.files['emr_file']
        if file.filename == '':
            return jsonify({'success': False, 'error': 'No file selected'})
        
        # Read file content
        file_content = file.read()
        file_type = file.content_type
        
        # Encode file content for API
        if file_type.startswith('image/'):
            # For images, use base64 encoding
            encoded_content = base64.b64encode(file_content).decode('utf-8')
            content_type = "image"
        elif file_type == 'application/pdf':
            # For PDFs, use base64 encoding (OpenAI can handle PDF analysis)
            encoded_content = base64.b64encode(file_content).decode('utf-8')
            content_type = "pdf"
        else:
            return jsonify({'success': False, 'error': 'Unsupported file type'})
        
        # Prepare LLM prompt for EMR analysis
        prompt = f"""
        Analyze the uploaded Electronic Medical Record (EMR) document and provide a concise medical insights summary.

        ANALYSIS REQUIREMENTS:
        1. Extract key medical information including:
           - Patient demographics mentioned
           - Medical conditions/diagnoses
           - Medications and treatments
           - Test results and values
           - Allergies and contraindications
           - Previous procedures or surgeries
           - Current symptoms or concerns
           
        2. Provide insights in a structured format:
           - Critical findings that require immediate attention
           - Chronic conditions requiring ongoing management
           - Recent changes in health status
           - Important medication information
           - Relevant allergies or contraindications
           
        3. Keep the summary concise (3-5 bullet points) but medically relevant
        4. Highlight any red flags or concerning findings
        5. Focus on information relevant to current care decisions

        RESPONSE FORMAT:
        Provide a brief, professional medical summary that would be useful for a healthcare provider making current diagnostic decisions.
        Use clear, concise language with medical terminology where appropriate.
        """

        # Make API call to OpenAI
        response = openai_client.chat.completions.create(
            model="gpt-4o",
            messages=[
                {
                    "role": "system", 
                    "content": "You are a medical AI assistant specialized in analyzing Electronic Medical Records (EMR). Provide accurate, concise medical insights from uploaded documents."
                },
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": prompt},
                        {
                            "type": "image_url" if content_type == "image" else "text",
                            "image_url": {
                                "url": f"data:{file_type};base64,{encoded_content}"
                            } if content_type == "image" else {"text": f"PDF Content (Base64): {encoded_content[:1000]}..."}
                        }
                    ]
                }
            ],
            max_tokens=500,
            temperature=0.3
        )
        
        insights = response.choices[0].message.content.strip()
        
        # Store abbreviated EMR insights to reduce session size
        if 'patient_data' not in session:
            session['patient_data'] = {}
        if 'registration' not in session['patient_data']:
            session['patient_data']['registration'] = {}
        
        # Store only abbreviated insights to avoid session size issues
        abbreviated_insights = insights[:300] + "..." if len(insights) > 300 else insights
        session['patient_data']['registration']['emr_insights'] = abbreviated_insights
        
        return jsonify({
            'success': True,
            'insights': insights
        })
        
    except Exception as e:
        print(f"EMR analysis error: {str(e)}")
        return jsonify({
            'success': False,
            'error': f'Error analyzing EMR: {str(e)}'
        })

@app.route('/process_aadhaar', methods=['POST'])
def process_aadhaar():
    """Process uploaded Aadhaar card image and extract data using LLM"""
    try:
        if 'aadhaar_image' not in request.files:
            return jsonify({'success': False, 'error': 'No Aadhaar image uploaded'})
        
        file = request.files['aadhaar_image']
        if file.filename == '':
            return jsonify({'success': False, 'error': 'No file selected'})
        
        # Read file content
        file_content = file.read()
        file_type = file.content_type
        
        # Validate file type (only images)
        if not file_type.startswith('image/'):
            return jsonify({'success': False, 'error': 'Please upload a valid image file (JPG, PNG, etc.)'})
        
        # Encode image content for API
        encoded_content = base64.b64encode(file_content).decode('utf-8')
        
        # Prepare LLM prompt for Aadhaar analysis
        prompt = """
        Analyze the uploaded Aadhaar card image and extract personal information.

        EXTRACTION REQUIREMENTS:
        1. Extract all visible text and personal details from the Aadhaar card
        2. Identify and extract the following fields if visible:
           - Full Name
           - Date of Birth (in DD/MM/YYYY or DD-MM-YYYY format)
           - Gender (Male/Female)
           - Address (complete address)
           - Aadhaar Number (12-digit number)
           
        3. Handle both front and back sides of Aadhaar card
        4. If the image contains both sides, extract information from both
        5. Clean and format the extracted data appropriately
        
        IMPORTANT INSTRUCTIONS:
        - Extract ONLY what is clearly visible and readable
        - Do not guess or infer information that is not clearly visible
        - For dates, convert to standard format DD/MM/YYYY
        - For gender, use exact text (Male/Female) as shown on card
        - For addresses, extract the complete address as shown
        - If any field is not visible or unclear, mark it as null
        
        RESPONSE FORMAT (JSON):
        {
            "success": true,
            "extracted_data": {
                "full_name": "Complete name as on Aadhaar",
                "date_of_birth": "DD/MM/YYYY format",
                "gender": "Male/Female",
                "address": "Complete address as on card",
                "aadhaar_number": "12-digit number if visible",
                "extraction_confidence": "high/medium/low",
                "extracted_from": "Description of what was processed (front/back/both sides)"
            }
        }
        
        If extraction fails or image is unclear, return:
        {
            "success": false,
            "error": "Clear description of the issue"
        }
        """

        # Make API call to OpenAI for Aadhaar analysis
        response = openai_client.chat.completions.create(
            model="gpt-4o",
            messages=[
                {
                    "role": "system", 
                    "content": "You are an expert document analysis AI specialized in extracting information from Indian Aadhaar cards. You can read text from images with high accuracy and extract personal information reliably."
                },
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": prompt},
                        {
                            "type": "image_url",
                            "image_url": {
                                "url": f"data:{file_type};base64,{encoded_content}"
                            }
                        }
                    ]
                }
            ],
            max_tokens=800,
            temperature=0.1  # Low temperature for more accurate extraction
        )
        
        result = response.choices[0].message.content.strip()
        
        # Parse the JSON response
        if result.startswith('```json'):
            result = result[7:-3]
        elif result.startswith('```'):
            result = result[3:-3]
        
        result = result.strip()
        
        try:
            # Extract JSON from response
            json_start = result.find('{')
            json_end = result.rfind('}') + 1
            
            if json_start == -1 or json_end == 0:
                raise Exception("No valid JSON found in response")
            
            json_content = result[json_start:json_end]
            extraction_result = json.loads(json_content)
            
            if extraction_result.get('success'):
                # Store Aadhaar data in session
                if 'patient_data' not in session:
                    session['patient_data'] = {}
                if 'registration' not in session['patient_data']:
                    session['patient_data']['registration'] = {}
                
                session['patient_data']['registration']['aadhaar_extraction'] = extraction_result['extracted_data']
                session.modified = True
                
                return jsonify(extraction_result)
            else:
                return jsonify({
                    'success': False,
                    'error': extraction_result.get('error', 'Failed to extract data from Aadhaar card')
                })
                
        except json.JSONDecodeError as e:
            print(f"JSON parsing error in Aadhaar extraction: {str(e)}")
            return jsonify({
                'success': False,
                'error': 'Failed to parse extraction results. Please try with a clearer image.'
            })
        
    except Exception as e:
        print(f"Aadhaar processing error: {str(e)}")
        return jsonify({
            'success': False,
            'error': f'Error processing Aadhaar card: {str(e)}'
        })

@app.route('/analyze_medical_photo', methods=['POST'])
def analyze_medical_photo():
    """Analyze uploaded medical photos (tongue, throat, skin/infection) using LLM"""
    try:
        if 'image' not in request.files:
            return jsonify({'success': False, 'error': 'No image uploaded'})
        
        file = request.files['image']
        photo_type = request.form.get('photo_type', 'unknown')
        category = request.form.get('category', photo_type)  # Support Step 3 categories
        report_type = request.form.get('report_type', '')   # Support Step 3 report types
        
        if file.filename == '':
            return jsonify({'success': False, 'error': 'No file selected'})
        
        # Read and encode file content
        file_content = file.read()
        file_type = file.content_type
        
        # Validate file type (only images)
        if not file_type.startswith('image/'):
            return jsonify({'success': False, 'error': 'Please upload a valid image file'})
        
        # Encode image content for API
        encoded_content = base64.b64encode(file_content).decode('utf-8')
        
        # Create specialized prompts based on photo type
        prompts = {
            'tongue': """
            Analyze this tongue photograph for medical assessment. Provide detailed insights about:
            
            TONGUE ANALYSIS FOCUS:
            1. Color and texture (pink, red, pale, coated, smooth, etc.)
            2. Coating presence and characteristics (white, yellow, thick, thin, etc.)
            3. Size and shape abnormalities
            4. Lesions, spots, or unusual markings
            5. Signs of dehydration, infection, or nutritional deficiencies
            6. Tongue mobility and position
            7. Any visible inflammation or swelling
            
            MEDICAL CONTEXT:
            - Tongue appearance can indicate systemic health conditions
            - Look for signs of oral thrush, geographic tongue, or other conditions
            - Consider hydration status and nutritional indicators
            """,
            
            'throat': """
            Analyze this throat/oral cavity photograph for medical assessment. Provide detailed insights about:
            
            THROAT ANALYSIS FOCUS:
            1. Throat color and appearance (normal pink, red, inflamed, etc.)
            2. Tonsil condition (size, color, presence of exudate or spots)
            3. Pharyngeal wall appearance
            4. Presence of swelling, inflammation, or infection signs
            5. White patches, pus, or unusual discharge
            6. Uvula position and appearance
            7. Overall oral cavity health
            
            MEDICAL CONTEXT:
            - Look for signs of strep throat, viral infections, or bacterial infections
            - Assess for tonsillitis, pharyngitis, or other throat conditions
            - Note any concerning features requiring medical attention
            """,
            
            'infection': """
            Analyze this skin condition/infection photograph for medical assessment. Provide detailed insights about:
            
            SKIN ANALYSIS FOCUS:
            1. Type of skin lesion or condition (rash, infection, wound, etc.)
            2. Color characteristics (red, pink, brown, black, white, etc.)
            3. Texture and surface appearance (smooth, rough, scaly, bumpy, etc.)
            4. Size, shape, and distribution pattern
            5. Signs of infection (pus, discharge, heat, swelling)
            6. Healing status or progression indicators
            7. Potential causes or underlying conditions
            
            MEDICAL CONTEXT:
            - Identify possible skin conditions (eczema, dermatitis, infections, etc.)
            - Assess severity and urgency level
            - Look for signs requiring immediate medical attention
            """,
            
            # Step 3 categories
            'laboratory': f"""
            Analyze this laboratory test report image for medical assessment. Provide detailed insights about:
            
            LABORATORY ANALYSIS FOCUS:
            1. All visible test names and values
            2. Reference ranges for each test
            3. Which values are within/outside normal ranges
            4. Clinical significance of abnormal results
            5. Potential health implications
            6. Patterns suggesting specific conditions
            7. Critical values requiring immediate attention
            
            MEDICAL CONTEXT:
            - Extract all numerical values and test names accurately
            - Identify concerning patterns in lab results
            - Consider relationships between different test values
            - Note any critical or panic values
            """,
            
            'medical_image': f"""
            Analyze this medical imaging study for medical assessment. Provide detailed insights about:
            
            IMAGING TYPE: {report_type.upper() if report_type else 'UNKNOWN'}
            
            MEDICAL IMAGING ANALYSIS FOCUS:
            1. Type of imaging study confirmed
            2. Anatomical structures visible
            3. Normal findings and structures
            4. Abnormal findings or pathology
            5. Technical quality of the image
            6. Clinical interpretation of findings
            7. Recommendations for follow-up
            
            MEDICAL CONTEXT:
            - Identify the specific type of imaging (X-ray, CT, MRI, ultrasound, etc.)
            - Describe anatomical landmarks and structures
            - Note any pathological changes or abnormalities
            - Assess image quality and diagnostic value
            """,
            
            'signal': f"""
            Analyze this signal/trace report for medical assessment. Provide detailed insights about:
            
            SIGNAL TYPE: {report_type.upper() if report_type else 'UNKNOWN'}
            
            SIGNAL ANALYSIS FOCUS:
            1. Type of signal study confirmed (ECG, EEG, EMG, etc.)
            2. Rhythm and pattern analysis
            3. Wave morphology and characteristics
            4. Timing intervals and measurements
            5. Normal vs abnormal patterns
            6. Clinical significance of findings
            7. Urgency level of any abnormalities
            
            MEDICAL CONTEXT:
            - Interpret waveforms and signal patterns
            - Identify arrhythmias, abnormal rhythms, or signal disturbances
            - Assess for signs requiring immediate medical attention
            - Consider clinical correlation with patient symptoms
            """
        }
        
        # Determine which prompt to use
        if category in ['laboratory', 'medical_image', 'signal']:
            base_prompt = prompts[category]
        else:
            base_prompt = prompts.get(photo_type, prompts['infection'])
        
        full_prompt = f"""
        {base_prompt}
        
        RESPONSE FORMAT (JSON):
        {{
            "success": true,
            "insights": {{
                "general_findings": "Overall description of what is observed",
                "specific_observations": ["List of specific medical observations"],
                "confidence_level": "High/Medium/Low",
                "recommendations": "Medical recommendations and next steps",
                "concerns": ["List any concerning findings requiring attention"],
                "normal_features": ["List normal/healthy features observed"],
                "follow_up_needed": "Yes/No with explanation"
            }}
        }}
        
        IMPORTANT:
        - Provide medical observations only, not definitive diagnoses
        - Use professional medical terminology
        - Be specific about visual characteristics
        - Indicate confidence level in observations
        - Highlight any concerning features
        - Suggest appropriate medical follow-up when needed
        """

        # Make API call to OpenAI for medical photo analysis
        response = openai_client.chat.completions.create(
            model="gpt-4o",
            messages=[
                {
                    "role": "system", 
                    "content": "You are a medical AI assistant specialized in analyzing medical photographs. Provide accurate, professional medical observations while emphasizing that these are visual assessments only and not substitutes for professional medical diagnosis."
                },
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": full_prompt},
                        {
                            "type": "image_url",
                            "image_url": {
                                "url": f"data:{file_type};base64,{encoded_content}"
                            }
                        }
                    ]
                }
            ],
            max_tokens=1000,
            temperature=0.3  # Lower temperature for more consistent medical analysis
        )
        
        result = response.choices[0].message.content.strip()
        
        # Parse the JSON response
        if result.startswith('```json'):
            result = result[7:-3]
        elif result.startswith('```'):
            result = result[3:-3]
        
        result = result.strip()
        
        try:
            # Extract JSON from response
            json_start = result.find('{')
            json_end = result.rfind('}') + 1
            
            if json_start == -1 or json_end == 0:
                raise Exception("No valid JSON found in response")
            
            json_content = result[json_start:json_end]
            analysis_result = json.loads(json_content)
            
            if analysis_result.get('success'):
                # Store medical photo analysis in session
                if 'patient_data' not in session:
                    session['patient_data'] = {}
                
                # Handle Step 3 categories differently from Step 2
                if category in ['laboratory', 'medical_image', 'signal']:
                    # Step 3: Store minimal data to avoid session size issues
                    if 'medical_reports_analysis' not in session['patient_data']:
                        session['patient_data']['medical_reports_analysis'] = []
                    
                    # Store only essential metadata, not full analysis to reduce session size
                    session['patient_data']['medical_reports_analysis'].append({
                        'file_name': file.filename,
                        'category': category,
                        'report_type': report_type,
                        'analyzed': True,  # Just track that it was analyzed
                        'analyzed_at': datetime.now().isoformat()
                    })
                else:
                    # Step 2: Store abbreviated vitals analysis
                    if 'vitals' not in session['patient_data']:
                        session['patient_data']['vitals'] = {}
                    # Store only key points, not full analysis
                    insights = analysis_result['insights']
                    abbreviated_insights = insights[:200] + "..." if len(insights) > 200 else insights
                    session['patient_data']['vitals'][f'{photo_type}_photo_analysis'] = abbreviated_insights
                
                session.modified = True
                
                return jsonify(analysis_result)
            else:
                return jsonify({
                    'success': False,
                    'error': analysis_result.get('error', 'Failed to analyze medical photo')
                })
                
        except json.JSONDecodeError as e:
            print(f"JSON parsing error in medical photo analysis: {str(e)}")
            return jsonify({
                'success': False,
                'error': 'Failed to parse analysis results. Please try with a clearer image.'
            })
        
    except Exception as e:
        print(f"Medical photo analysis error: {str(e)}")
        return jsonify({
            'success': False,
            'error': f'Error analyzing medical photo: {str(e)}'
        })

# Step 3: Vital Signs
@app.route('/step3')
def step3():
    if not validate_session_step(2):
        return redirect('/')
    
    # Load existing step3 data if available for editing
    all_data = get_all_patient_data()
    step3_data = {}
    if 'steps' in all_data and 'step3' in all_data['steps']:
        step3_data = all_data['steps']['step3'].get('form_data', {})
        print(f"✅ Loading existing step3 data for editing: {len(step3_data)} fields")
    
    return render_template('step3.html', step3_data=step3_data)

# Step 4: Medical Records & Contact
@app.route('/step4')
def step4():
    if not validate_session_step(3):
        return redirect('/')
    
    # Get patient data for display using new structure
    all_data = get_all_patient_data()
    patient_name = "Patient"
    patient_age = "Unknown"
    patient_gender = "Unknown"
    
    # Try to get patient info from step2
    if 'steps' in all_data and 'step2' in all_data['steps']:
        step2_data = all_data['steps']['step2'].get('form_data', {})
        patient_name = step2_data.get('full_name', 'Patient')
        patient_age = step2_data.get('calculated_age', 'Unknown')
        patient_gender = step2_data.get('gender', 'Unknown')
    
    # Load existing step4 data if available for editing
    step4_data = {}
    if 'steps' in all_data and 'step4' in all_data['steps']:
        step4_data = all_data['steps']['step4'].get('form_data', {})
    
    return render_template('step4.html', 
                         patient_name=patient_name,
                         patient_age=patient_age,
                         patient_gender=patient_gender,
                         step4_data=step4_data)

@app.route('/save_vitals', methods=['POST'])
def save_vitals():
    try:
        print("✅ Starting save_vitals function")
        print(f"📋 Form data keys: {list(request.form.keys())}")
        
        if not validate_session_step(2):
            print("❌ Validation failed for step 2")
            return jsonify({'success': False, 'error': 'Please complete registration first'})
        
        print("✅ Validation passed for step 2")
        
        # Check if this is a modification of existing data
        existing_step3 = get_step_data(3)
        is_modification = bool(existing_step3)
        print(f"🔄 Is modification: {is_modification}")
        
        # Collect all form data
        form_data = {}
        for key, value in request.form.items():
            print(f"🔍 RAW FORM DATA: {key} = '{value}' (type: {type(value)})")
            if value and str(value).strip():  # Only include non-empty values
                form_data[key] = value.strip()
                print(f"📝 INCLUDED: {key} = '{value.strip()}'")
            else:
                print(f"🚫 EXCLUDED: {key} = '{value}' (empty or None)")
        
        print(f"📋 Collected form data with {len(form_data)} fields")
        print(f"📋 Form data contents: {form_data}")
        
        # Handle file uploads for vitals (medical photos)
        files_data = {}
        photo_fields = ['tongue_photo', 'throat_photo', 'infection_photo']
        for field in photo_fields:
            if field in request.files:
                file = request.files[field]
                if file and file.filename:
                    files_data[field] = {
                        'filename': file.filename,
                        'upload_timestamp': datetime.now().isoformat(),
                        'file_size': len(file.read()),
                        'content_type': file.content_type,
                        'photo_type': field.replace('_photo', '')
                    }
                    file.seek(0)  # Reset file pointer
                    print(f"📸 Medical photo uploaded: {file.filename} ({field})")
        
        # Collect AI-generated insights from photo analysis
        ai_data = {}
        ai_fields = ['tongue_ai_insights', 'throat_ai_insights', 'infection_ai_insights']
        for field in ai_fields:
            if field in form_data:
                ai_data[field] = form_data[field]
                # Remove from form_data to avoid duplication
                del form_data[field]
        
        print(f"🤖 AI insights collected: {len(ai_data)} fields")
        print(f"📎 Files uploaded: {len(files_data)}")
        
        # Use new step-based save function
        print("🔄 About to call save_step_based_patient_data...")
        try:
            success = save_step_based_patient_data(
                step_number=3,
                form_data=form_data,
                ai_data=ai_data,
                files_data=files_data
            )
            print(f"💾 save_step_based_patient_data returned: {success}")
        except Exception as save_error:
            print(f"💥 Exception in save_step_based_patient_data: {str(save_error)}")
            import traceback
            traceback.print_exc()
            return jsonify({'success': False, 'error': f'Save error: {str(save_error)}'})

        if not success:
            print("❌ Step-based save failed")
            return jsonify({'success': False, 'error': 'Failed to save vitals data'})
        
        print("✅ Step-based save succeeded")
        
        # If this is a modification, invalidate downstream steps
        if is_modification:
            invalidate_downstream_steps(3)
        
        # Keep minimal data in session for navigation
        if 'patient_data' not in session:
            session['patient_data'] = {}
        session['patient_data']['step_completed'] = 3
        session.modified = True
        
        print("✅ Returning success response with redirect to step4")
        
        return jsonify({
            'success': True, 
            'message': 'Vitals saved successfully',
            'redirect_url': '/step4',
            'form_fields': len(form_data),
            'ai_insights': len(ai_data),
            'photos_uploaded': len(files_data)
        })
        
    except Exception as e:
        print(f"❌ ERROR in save_vitals: {str(e)}")
        import traceback
        traceback.print_exc()
        return jsonify({'success': False, 'error': f'Failed to save vitals: {str(e)}'})

@app.route('/save_step4', methods=['POST'])
def save_step4():
    try:
        print("✅ Starting save_step4")
        
        if not validate_session_step(3):
            return jsonify({'success': False, 'error': 'Please complete vitals first'})
        
        # Check if this is a modification of existing data
        existing_step4 = get_step_data(4)
        is_modification = bool(existing_step4)
        print(f"🔄 Is modification: {is_modification}")
        
        # Collect all form data
        form_data = {}
        for key, value in request.form.items():
            if value and str(value).strip():  # Only include non-empty values
                form_data[key] = value.strip()
        
        print(f"📋 Form data collected: {len(form_data)} fields")
        
        # Handle file uploads for medical documents
        files_data = {}
        file_mappings = {
            'lab_report_file': 'lab_report',
            'medical_image_file': 'medical_imaging',
            'pathology_report_file': 'pathology_report',
            'signaling_report_file': 'signaling_report'
        }
        
        for form_field, report_type in file_mappings.items():
            if form_field in request.files:
                file = request.files[form_field]
                if file and file.filename:
                    files_data[report_type] = {
                        'filename': file.filename,
                        'upload_timestamp': datetime.now().isoformat(),
                        'file_size': len(file.read()),
                        'content_type': file.content_type,
                        'report_type': form_data.get(f'{report_type}_type', ''),
                        'category': report_type
                    }
                    file.seek(0)  # Reset file pointer
                    print(f"📄 Medical document uploaded: {file.filename} ({report_type})")
        
        # Collect AI-generated insights
        ai_data = {}
        ai_fields = [
            'lab_ai_insights', 'image_ai_insights', 'pathology_ai_insights', 
            'signaling_ai_insights', 'generated_questions'
        ]
        
        for field in ai_fields:
            if field in form_data:
                ai_data[field] = form_data[field]
                # Remove from form_data to avoid duplication
                del form_data[field]
        
        # Collect follow-up question answers
        followup_answers = {}
        for key in list(form_data.keys()):
            if key.startswith('followup_answer_'):
                question_id = key.replace('followup_answer_', '')
                followup_answers[question_id] = {
                    'answer': form_data[key],
                    'answered_at': datetime.now().isoformat()
                }
                del form_data[key]  # Remove from form_data
        
        if followup_answers:
            ai_data['followup_answers'] = followup_answers
            print(f"📝 Follow-up answers collected: {len(followup_answers)}")
        
        print(f"🤖 AI insights collected: {len(ai_data)} fields")
        print(f"📎 Files uploaded: {len(files_data)}")
        
        # Use new step-based save function
        success = save_step_based_patient_data(
            step_number=4,
            form_data=form_data,
            ai_data=ai_data,
            files_data=files_data
        )
        
        if not success:
            return jsonify({'success': False, 'error': 'Failed to save step 4 data'})
        
        # If modification, invalidate downstream steps
        if is_modification:
            invalidate_downstream_steps(4)
        
        # Get patient summary for response
        all_data = get_all_patient_data()
        patient_name = 'Patient'
        
        # Try to get patient name from any step
        for step_key in ['step1', 'step2']:
            if step_key in all_data.get('steps', {}):
                step_data = all_data['steps'][step_key]
                name = step_data.get('form_data', {}).get('full_name')
                if name:
                    patient_name = name
                    break
        
        # Count active medications
        active_medications = []
        step4_form_data = form_data
        for key in step4_form_data:
            if key.endswith('_medication') and step4_form_data[key]:
                med_type = key.replace('_medication', '').replace('_', ' ').title()
                active_medications.append(f"{med_type}: {step4_form_data[key]}")
        
        # Emergency contact info
        emergency_name = step4_form_data.get('emergency_name', 'Not provided')
        emergency_relation = step4_form_data.get('emergency_relation', '')
        emergency_contact_display = f"{emergency_name} ({emergency_relation})" if emergency_relation else emergency_name
        
        # Keep minimal data in session for navigation
        if 'patient_data' not in session:
            session['patient_data'] = {}
        
        session['patient_data']['step_completed'] = 4
        session['patient_data']['step4_completed'] = True
        session.modified = True
        
        print("✅ Step 4 data saved successfully")
        
        return jsonify({
            'success': True, 
            'message': 'Medical records and contact information saved successfully',
            'redirect_url': '/step5',
            'patient_name': patient_name,
            'summary': {
                'form_fields': len(form_data),
                'ai_insights': len(ai_data),
                'files_uploaded': len(files_data),
                'medications_count': len(active_medications),
                'emergency_contact': emergency_contact_display,
                'followup_answers': len(followup_answers) if followup_answers else 0
            }
        })
        
    except Exception as e:
        print(f"❌ ERROR in save_step4: {str(e)}")
        import traceback
        traceback.print_exc()
        return jsonify({'success': False, 'error': f'Failed to save step 4: {str(e)}'})

# Step 5: Complaints and Symptoms
@app.route('/step5')
def step5():
    if not validate_session_step(4):
        return redirect('/')
    
    # Get patient data for display
    all_data = get_all_patient_data()
    patient_name = "Patient"
    patient_age = "Unknown"
    patient_gender = "Unknown"
    
    # Try to get patient info from step2
    if 'steps' in all_data and 'step2' in all_data['steps']:
        step2_data = all_data['steps']['step2'].get('form_data', {})
        patient_name = step2_data.get('full_name', 'Patient')
        patient_age = step2_data.get('calculated_age', 'Unknown')
        patient_gender = step2_data.get('gender', 'Unknown')
    
    # Load existing step5 data if available for editing
    step5_data = {}
    if 'steps' in all_data and 'step5' in all_data['steps']:
        step5_data = all_data['steps']['step5'].get('form_data', {})
        print(f"✅ Loading existing step5 data for editing: {len(step5_data)} fields")
    
    # Extract abnormal findings from step4 data
    abnormal_findings = []
    if 'steps' in all_data and 'step4' in all_data['steps']:
        step4_ai_data = all_data['steps']['step4'].get('ai_generated_data', {})
        generated_questions_str = step4_ai_data.get('generated_questions', '[]')
        
        try:
            import json
            if isinstance(generated_questions_str, str):
                generated_questions = json.loads(generated_questions_str)
            else:
                generated_questions = generated_questions_str
            
            # Extract abnormal findings from the questions
            for question_data in generated_questions:
                if isinstance(question_data, dict) and 'abnormal_finding' in question_data:
                    abnormal_findings.append({
                        'finding': question_data.get('abnormal_finding', ''),
                        'concern': question_data.get('medical_concern', ''),
                        'priority': question_data.get('priority', 'normal'),
                        'question': question_data.get('question', '')
                    })
            
            print(f"✅ Extracted {len(abnormal_findings)} abnormal findings from step4")
        except Exception as e:
            print(f"⚠️ Error parsing step4 generated_questions: {e}")
            abnormal_findings = []
    
    return render_template('step5.html', 
                         patient_name=patient_name,
                         patient_age=patient_age,
                         patient_gender=patient_gender,
                         step5_data=step5_data,
                         abnormal_findings=abnormal_findings)

@app.route('/analyze_symptoms_quick', methods=['POST'])
def analyze_symptoms_quick():
    """Quick insights on symptoms - extract medical labels"""
    try:
        print("🔍 Starting quick symptom analysis...")
        
        if not validate_session_step(4):
            return jsonify({'success': False, 'error': 'Please complete step 4 first'})
        
        # Get symptom text from request
        complaint_text = request.json.get('symptoms', '').strip()
        if not complaint_text:
            return jsonify({'success': False, 'error': 'Please enter symptom description first'})
        
        print(f"📝 Analyzing complaint: {complaint_text[:100]}...")
        
        # Get patient context for better analysis
        all_data = get_all_patient_data()
        patient_context = {
            'age': 'Unknown',
            'gender': 'Unknown',
            'vitals': {}
        }
        
        # Extract context from previous steps
        if 'steps' in all_data:
            if 'step2' in all_data['steps']:
                step2_data = all_data['steps']['step2'].get('form_data', {})
                patient_context['age'] = step2_data.get('calculated_age', 'Unknown')
                patient_context['gender'] = step2_data.get('gender', 'Unknown')
            
            if 'step3' in all_data['steps']:
                step3_data = all_data['steps']['step3'].get('form_data', {})
                patient_context['vitals'] = step3_data
        
        # Create AI prompt for medical label extraction
        prompt = f"""
        You are an expert medical AI specialized in symptom analysis and medical terminology extraction.
        
        PATIENT COMPLAINT: "{complaint_text}"
        
        PATIENT CONTEXT:
        - Age: {patient_context['age']}
        - Gender: {patient_context['gender']}
        - Recent Vitals: {patient_context['vitals']}
        
        TASK: Extract medical labels and provide quick insights on the symptoms described.
        
        Analyze the patient's complaint and provide:
        1. Primary medical labels/terms that match the symptoms
        2. Urgency level assessment
        3. Key symptom characteristics
        4. Quick medical insights
        
        Respond with ONLY a valid JSON object:
        {{
            "medical_labels": [
                {{
                    "label": "Medical term",
                    "confidence": 85,
                    "category": "symptom|condition|finding",
                    "severity": "mild|moderate|severe",
                    "description": "Brief explanation of what this means"
                }}
            ],
            "urgency_assessment": {{
                "level": "low|moderate|high|critical",
                "reasoning": "Why this urgency level",
                "immediate_concerns": ["any red flags"]
            }},
            "key_insights": [
                "Brief insight about the symptoms",
                "Important characteristics noted",
                "Clinical considerations"
            ],
            "symptom_summary": {{
                "primary_concern": "Main symptom identified",
                "affected_systems": ["body systems involved"],
                "duration_significance": "What the timeline suggests",
                "next_steps": "Recommended actions or questions"
            }}
        }}
        
        IMPORTANT: 
        - Focus on what the patient explicitly described
        - Provide clear, understandable medical labels
        - Be accurate but not alarming
        - Extract only medically relevant terms
        """
        
        # Call OpenAI API
        response = call_gpt4(prompt, {})
        print(f"🤖 GPT-4 response received: {len(response) if response else 0} characters")
        
        if not response or response.strip() == "":
            raise Exception("Empty response from AI")
        
        # Clean and parse response
        response = response.strip()
        if response.startswith('```json'):
            response = response[7:]
        if response.endswith('```'):
            response = response[:-3]
        
        # Find JSON boundaries
        start_idx = response.find('{')
        end_idx = response.rfind('}') + 1
        
        if start_idx != -1 and end_idx > start_idx:
            json_str = response[start_idx:end_idx]
            insights_data = json.loads(json_str)
        else:
            raise ValueError("No valid JSON found in response")
        
        # Validate and ensure required fields
        if not isinstance(insights_data, dict):
            raise ValueError("Invalid JSON structure")
        
        insights_data.setdefault('medical_labels', [])
        insights_data.setdefault('urgency_assessment', {'level': 'moderate', 'reasoning': 'Standard assessment'})
        insights_data.setdefault('key_insights', [])
        insights_data.setdefault('symptom_summary', {'primary_concern': 'Symptom analysis'})
        
        print(f"✅ Analysis complete: {len(insights_data.get('medical_labels', []))} labels extracted")
        
        return jsonify({
            'success': True,
            'insights': insights_data,
            'message': 'Quick symptom analysis completed'
        })
        
    except json.JSONDecodeError as e:
        print(f"❌ JSON parsing error: {str(e)}")
        # Return fallback insights
        fallback_insights = {
            'medical_labels': [
                {
                    'label': 'Patient Complaint',
                    'confidence': 50,
                    'category': 'symptom',
                    'severity': 'moderate',
                    'description': 'Symptoms as described by patient'
                }
            ],
            'urgency_assessment': {
                'level': 'moderate',
                'reasoning': 'Standard assessment pending detailed analysis',
                'immediate_concerns': []
            },
            'key_insights': [
                'Symptom analysis requires further evaluation',
                'Professional medical assessment recommended'
            ],
            'symptom_summary': {
                'primary_concern': complaint_text[:100] if complaint_text else 'Patient symptoms',
                'affected_systems': ['To be determined'],
                'duration_significance': 'Requires detailed history',
                'next_steps': 'Complete detailed symptom questionnaire'
            }
        }
        return jsonify({
            'success': True,
            'insights': fallback_insights,
            'fallback': True,
            'message': 'Basic symptom analysis completed'
        })
        
    except Exception as e:
        print(f"❌ Error in quick symptom analysis: {str(e)}")
        return jsonify({
            'success': False,
            'error': f'Analysis failed: {str(e)}'
        })

@app.route('/save_step5', methods=['POST'])
def save_step5():
    try:
        print("✅ Starting save_step5")
        
        if not validate_session_step(4):
            return jsonify({'success': False, 'error': 'Please complete step 4 first'})
        
        # Check if this is a modification
        existing_step5 = get_step_data(5)
        is_modification = bool(existing_step5)
        
        # Collect form data
        form_data = {}
        complaint_fields = [
            'primary_complaint', 'complaint_description', 'symptom_duration',
            'pain_level', 'additional_symptoms', 'complaint_text'
        ]
        
        for field in complaint_fields:
            value = request.form.get(field, '')
            if value and value.strip():
                form_data[field] = value.strip()
        
        # Collect AI-generated insights if available
        ai_data = {}
        
        # Include abnormal findings from step4 in step5 data
        all_data = get_all_patient_data()
        abnormal_findings = []
        if 'steps' in all_data and 'step4' in all_data['steps']:
            step4_ai_data = all_data['steps']['step4'].get('ai_generated_data', {})
            generated_questions_str = step4_ai_data.get('generated_questions', '[]')
            
            try:
                if isinstance(generated_questions_str, str):
                    generated_questions = json.loads(generated_questions_str)
                else:
                    generated_questions = generated_questions_str
                
                # Extract abnormal findings
                for question_data in generated_questions:
                    if isinstance(question_data, dict) and 'abnormal_finding' in question_data:
                        abnormal_findings.append({
                            'finding': question_data.get('abnormal_finding', ''),
                            'concern': question_data.get('medical_concern', ''),
                            'priority': question_data.get('priority', 'normal'),
                            'question': question_data.get('question', '')
                        })
                
                ai_data['abnormal_findings'] = abnormal_findings
                print(f"📊 Included {len(abnormal_findings)} abnormal findings from step4")
            except Exception as e:
                print(f"⚠️ Error parsing step4 abnormal findings: {e}")
        
        # Check if insights were generated and include them
        insights_json = request.form.get('symptom_insights', '')
        if insights_json:
            try:
                insights_data = json.loads(insights_json)
                ai_data['symptom_insights'] = insights_data
                ai_data['insights_generated_at'] = datetime.now().isoformat()
                print(f"🤖 AI insights included: {len(insights_data.get('medical_labels', []))} labels")
            except json.JSONDecodeError:
                print("⚠️ Could not parse symptom insights JSON")
        
        # Collect follow-up question answers from step 4
        followup_answers = {}
        
        for key in request.form.keys():
            if key.startswith('followup_answer_'):
                question_id = key.replace('followup_answer_', '')
                answer = request.form.get(key, '').strip()
                if answer:
                    followup_answers[question_id] = {
                        'answer': answer,
                        'answered_at': datetime.now().isoformat(),
                        'step': 5
                    }
        
        if followup_answers:
            ai_data['followup_answers'] = followup_answers
            print(f"📝 Follow-up answers collected: {len(followup_answers)}")
        
        print(f"📋 Complaints data collected: {len(form_data)} fields")
        print(f"🤖 AI data collected: {len(ai_data)} sections")
        
        # Use step-based save function
        success = save_step_based_patient_data(
            step_number=5,
            form_data=form_data,
            ai_data=ai_data,
            files_data={}
        )
        
        if not success:
            return jsonify({'success': False, 'error': 'Failed to save complaints data'})
        
        # If modification, invalidate downstream steps
        if is_modification:
            invalidate_downstream_steps(5)
        
        # Update session
        if 'patient_data' not in session:
            session['patient_data'] = {}
        session['patient_data']['step_completed'] = 5
        session.modified = True
        
        print("✅ Step 5 saved successfully with AI data")
        
        return jsonify({
            'success': True,
            'message': 'Complaints and symptoms saved successfully',
            'redirect_url': '/step6',
            'form_fields': len(form_data),
            'ai_insights': len(ai_data),
            'followup_answers': len(followup_answers)
        })
        
    except Exception as e:
        print(f"❌ Error in save_step5: {str(e)}")
        return jsonify({'success': False, 'error': f'Failed to save step 5: {str(e)}'})

# Step 6: Complaint Analysis
@app.route('/step6')
def step6():
    if not validate_session_step(5):
        return redirect('/')
    return render_template('step6.html')

@app.route('/save_step6', methods=['POST'])
def save_step6():
    try:
        print("✅ Starting save_step6")
        
        if not validate_session_step(5):
            return jsonify({'success': False, 'error': 'Please complete step 5 first'})
        
        # This step is mainly AI-generated analysis
        # Collect any user selections or confirmations
        form_data = {}
        
        # Collect analysis results and user confirmations
        analysis_fields = [
            'selected_analysis', 'user_confirmation', 'additional_notes'
        ]
        
        for field in analysis_fields:
            value = request.form.get(field, '')
            if value and value.strip():
                form_data[field] = value.strip()
        
        # AI analysis data would be generated here
        ai_data = {}
        if request.form.get('ai_analysis_results'):
            ai_data['complaint_analysis'] = request.form.get('ai_analysis_results')
        
        print(f"📋 Analysis data collected: {len(form_data)} fields")
        
        # Use step-based save function
        success = save_step_based_patient_data(
            step_number=6,
            form_data=form_data,
            ai_data=ai_data,
            files_data={}
        )
        
        if not success:
            return jsonify({'success': False, 'error': 'Failed to save analysis data'})
        
        # Update session
        if 'patient_data' not in session:
            session['patient_data'] = {}
        session['patient_data']['step_completed'] = 6
        session.modified = True
        
        print("✅ Step 6 saved successfully")
        
        return jsonify({
            'success': True,
            'message': 'Complaint analysis saved successfully',
            'redirect_url': '/step7',
            'form_fields': len(form_data),
            'ai_analysis': len(ai_data)
        })
        
    except Exception as e:
        print(f"❌ Error in save_step6: {str(e)}")
        return jsonify({'success': False, 'error': f'Failed to save step 6: {str(e)}'})

@app.route('/save_question_responses', methods=['POST'])
def save_question_responses():
    """Save responses to follow-up questions from step 6 with complete question data"""
    try:
        print("✅ Starting save_question_responses")
        
        if not validate_session_step(5):
            return jsonify({'success': False, 'error': 'Please complete step 5 first'})
        
        data = request.get_json()
        responses = data.get('responses', {})
        original_questions = data.get('original_questions', [])
        analysis_data = data.get('analysis_data', {})
        
        print(f"📝 Received {len(responses)} question responses")
        print(f"📋 Received {len(original_questions)} original questions")
        
        # Prepare comprehensive responses data for storage
        responses_data = {
            'question_responses': responses,
            'original_questions': original_questions,
            'analysis_metadata': analysis_data,
            'total_questions_generated': len(original_questions),
            'total_questions_answered': len(responses),
            'completion_rate': len(responses) / len(original_questions) if original_questions else 0,
            'completed_at': datetime.now().isoformat(),
            'session_data': {
                'questions_generated_from': {
                    'step3_vitals': True,
                    'step4_followups': True,
                    'step5_symptoms': True
                },
                'priority_distribution': {
                    'step5_priority': 0.8,
                    'step3_step4_priority': 0.2
                }
            }
        }
        
        # Also prepare organized Q&A pairs for easy access
        qa_pairs = []
        for response_index, response_data in responses.items():
            qa_pair = {
                'question_index': int(response_index),
                'question_text': response_data.get('question', ''),
                'question_category': response_data.get('category', ''),
                'answer': response_data.get('answer_value', ''),
                'answered_at': response_data.get('timestamp', ''),
                'original_question_data': original_questions[int(response_index)] if int(response_index) < len(original_questions) else {}
            }
            qa_pairs.append(qa_pair)
        
        responses_data['organized_qa_pairs'] = qa_pairs
        
        # Update step 6 data with comprehensive responses
        success = save_step_based_patient_data(
            step_number=6,
            form_data={
                'question_responses_completed': True,
                'questions_answered': len(responses),
                'questions_generated': len(original_questions)
            },
            ai_data=responses_data,
            files_data={}
        )
        
        if not success:
            return jsonify({'success': False, 'error': 'Failed to save question responses'})
        
        # Update session to mark step 6 as completed
        if 'patient_data' not in session:
            session['patient_data'] = {}
        session['patient_data']['step_completed'] = 6
        session.modified = True
        
        print("✅ Question responses and questions saved successfully")
        print(f"   📊 Questions generated: {len(original_questions)}")
        print(f"   📝 Questions answered: {len(responses)}")
        print(f"   📈 Completion rate: {len(responses)/len(original_questions)*100:.1f}%")
        
        return jsonify({
            'success': True,
            'message': 'Question responses saved successfully',
            'data': {
                'responses_count': len(responses),
                'questions_count': len(original_questions),
                'completion_rate': len(responses) / len(original_questions) if original_questions else 0,
                'redirect_url': '/step7'
            }
        })
        
    except Exception as e:
        print(f"❌ Error in save_question_responses: {str(e)}")
        return jsonify({'success': False, 'error': f'Failed to save responses: {str(e)}'})

@app.route('/generate_icd_diagnosis', methods=['POST'])
def generate_icd_diagnosis():
    """Generate comprehensive ICD disease codes using holistic analysis of steps 4, 5, and 6"""
    try:
        print("✅ ===== STARTING COMPREHENSIVE ICD DIAGNOSIS GENERATION =====")
        
        if not validate_session_step(6):
            return jsonify({'success': False, 'error': 'Please complete step 6 first'})
        
        # Collect data from all relevant steps with specified priorities
        step4_data = get_step_data(4)  # 10% priority (or 40% if no step4 questions)
        step5_data = get_step_data(5)  # 60% priority 
        step6_data = get_step_data(6)  # 30% priority (or 50% if no step4 questions)
        
        print(f"📊 Step 4 data available: {bool(step4_data)}")
        print(f"📊 Step 5 data available: {bool(step5_data)}")
        print(f"📊 Step 6 data available: {bool(step6_data)}")
        
        # Determine priority distribution based on step 4 availability
        step4_questions = []
        if step4_data:
            ai_data = step4_data.get('ai_data', {})
            step4_questions = ai_data.get('generated_questions', [])
        
        has_step4_questions = len(step4_questions) > 0
        
        if has_step4_questions:
            priorities = {'step5': 0.6, 'step6': 0.3, 'step4': 0.1}
            print("📈 Using priority distribution: Step5(60%) + Step6(30%) + Step4(10%)")
        else:
            priorities = {'step5': 0.6, 'step6': 0.4, 'step4': 0.0}
            print("📈 Using priority distribution: Step5(60%) + Step6(40%) + Step4(0%)")
        
        # Generate comprehensive ICD diagnosis
        diagnosis_result = generate_comprehensive_icd_diagnosis(
            step4_data, step5_data, step6_data, priorities
        )
        
        # Save diagnosis data to step 7
        success = save_step_based_patient_data(
            step_number=7,
            form_data={'diagnosis_generated': True},
            ai_data=diagnosis_result,
            files_data={}
        )
        
        if not success:
            print("⚠️ Failed to save diagnosis data, but returning result anyway")
        
        return jsonify({
            'success': True,
            'diagnosis': diagnosis_result
        })
        
    except Exception as e:
        print(f"❌ Error in generate_icd_diagnosis: {str(e)}")
        return jsonify({'success': False, 'error': f'Diagnosis generation failed: {str(e)}'})

def generate_comprehensive_icd_diagnosis(step4_data, step5_data, step6_data, priorities):
    """Generate ICD disease codes using holistic medical analysis"""
    try:
        print("🔬 Starting comprehensive medical analysis...")
        
        # Extract and prioritize data from each step
        clinical_context = build_clinical_context(step4_data, step5_data, step6_data, priorities)
        
        if not clinical_context['has_sufficient_data']:
            print("⚠️ Insufficient clinical data for diagnosis")
            return generate_fallback_icd_diagnosis({})
        
        # Generate AI-powered ICD diagnosis
        icd_diagnosis = generate_ai_icd_diagnosis(clinical_context)
        
        if icd_diagnosis:
            print(f"✅ Generated {len(icd_diagnosis.get('top_diagnoses', []))} ICD diagnoses")
            return icd_diagnosis
        else:
            print("🔄 AI diagnosis failed, using fallback")
            return generate_fallback_icd_diagnosis(clinical_context)
            
    except Exception as e:
        print(f"❌ Error in comprehensive diagnosis generation: {str(e)}")
        return generate_fallback_icd_diagnosis({})

def build_clinical_context(step4_data, step5_data, step6_data, priorities):
    """Build comprehensive clinical context with weighted priorities"""
    try:
        print("📋 Building clinical context...")
        
        context = {
            'has_sufficient_data': False,
            'primary_symptoms': {},
            'follow_up_responses': {},
            'step6_qa_responses': {},
            'ai_insights': {},
            'vital_signs': {},
            'abnormal_findings': [],
            'priorities': priorities,
            'data_sources': []
        }
        
        # Process Step 5 data (60% priority) - Primary symptoms and AI insights
        if step5_data:
            form_data = step5_data.get('form_data', {})
            ai_data = step5_data.get('ai_data', {})
            
            context['primary_symptoms'] = {
                'complaint_text': form_data.get('complaint_text', ''),
                'primary_complaint': form_data.get('primary_complaint', ''),
                'complaint_description': form_data.get('complaint_description', ''),
                'symptom_duration': form_data.get('symptom_duration', ''),
                'pain_level': form_data.get('pain_level', ''),
                'additional_symptoms': form_data.get('additional_symptoms', '')
            }
            
            # AI insights from step 5
            symptom_insights = ai_data.get('symptom_insights', {})
            if symptom_insights:
                context['ai_insights'] = {
                    'medical_labels': symptom_insights.get('medical_labels', []),
                    'confidence_scores': symptom_insights.get('confidence_scores', {}),
                    'insights_metadata': symptom_insights.get('metadata', {})
                }
            
            context['data_sources'].append('step5_symptoms')
            print(f"   ✅ Step 5: Primary symptoms and AI insights extracted")
        
        # Process Step 6 data (30%/40% priority) - Follow-up Q&A responses
        if step6_data:
            ai_data = step6_data.get('ai_data', {})
            
            # Get organized Q&A pairs
            qa_pairs = ai_data.get('organized_qa_pairs', [])
            if qa_pairs:
                context['step6_qa_responses'] = qa_pairs
                print(f"   ✅ Step 6: {len(qa_pairs)} follow-up Q&A responses extracted")
            
            context['data_sources'].append('step6_followup_qa')
        
        # Process Step 4 data (10% priority) - Initial follow-up questions
        if step4_data and priorities['step4'] > 0:
            form_data = step4_data.get('form_data', {})
            ai_data = step4_data.get('ai_data', {})
            
            # Extract follow-up question responses
            followup_responses = {}
            for key, value in form_data.items():
                if key.startswith('followup_answer_'):
                    question_id = key.replace('followup_answer_', '')
                    followup_responses[question_id] = value
            
            if followup_responses:
                context['follow_up_responses'] = followup_responses
                print(f"   ✅ Step 4: {len(followup_responses)} initial follow-up responses extracted")
            
            context['data_sources'].append('step4_initial_followup')
        
        # Get vital signs from step 3 for context
        step3_data = get_step_data(3)
        if step3_data:
            form_data = step3_data.get('form_data', {})
            ai_data = step3_data.get('ai_data', {})
            
            context['vital_signs'] = form_data
            context['abnormal_findings'] = ai_data.get('abnormal_findings', [])
            context['data_sources'].append('step3_vitals')
            print(f"   ✅ Step 3: Vital signs and {len(context['abnormal_findings'])} abnormal findings")
        
        # Determine if we have sufficient data for diagnosis
        has_symptoms = bool(context['primary_symptoms'].get('complaint_text') or 
                           context['primary_symptoms'].get('primary_complaint'))
        has_followup = bool(context['step6_qa_responses'] or context['follow_up_responses'])
        has_ai_insights = bool(context['ai_insights'].get('medical_labels'))
        
        context['has_sufficient_data'] = has_symptoms and (has_followup or has_ai_insights)
        
        print(f"📊 Clinical context summary:")
        print(f"   🎯 Data sources: {', '.join(context['data_sources'])}")
        print(f"   📝 Has symptoms: {has_symptoms}")
        print(f"   🔍 Has follow-up data: {has_followup}")
        print(f"   🤖 Has AI insights: {has_ai_insights}")
        print(f"   ✅ Sufficient for diagnosis: {context['has_sufficient_data']}")
        
        return context
        
    except Exception as e:
        print(f"❌ Error building clinical context: {str(e)}")
        return {'has_sufficient_data': False}

def generate_ai_icd_diagnosis(clinical_context):
    """Generate ICD disease codes using AI with comprehensive clinical context"""
    try:
        print("🤖 Generating AI-powered ICD diagnosis...")
        
        # Build comprehensive prompt for AI diagnosis
        prompt = build_icd_diagnosis_prompt(clinical_context)
        
        if not prompt:
            print("❌ Failed to build diagnosis prompt")
            return None
        
        print(f"📝 Prompt length: {len(prompt)} characters")
        
        # Call OpenAI API for diagnosis
        response = openai_client.chat.completions.create(
            model="gpt-4o-mini",
            messages=[
                {
                    "role": "system",
                    "content": """You are an expert physician with extensive experience in diagnostic medicine and ICD-10 coding. 
                    You have access to comprehensive medical textbooks and diagnostic guidelines. 
                    Generate accurate disease ICD-10 codes based on the complete clinical picture.
                    Always respond with valid JSON format containing disease codes, not symptom codes."""
                },
                {
                    "role": "user", 
                    "content": prompt
                }
            ],
            temperature=0.3,  # Lower temperature for more accurate medical diagnosis
            max_tokens=2500
        )
        
        ai_response = response.choices[0].message.content.strip()
        print(f"🤖 AI Response received: {len(ai_response)} characters")
        
        # Parse AI response
        try:
            # Extract JSON from response
            json_start = ai_response.find('{')
            json_end = ai_response.rfind('}') + 1
            
            if json_start >= 0 and json_end > json_start:
                json_content = ai_response[json_start:json_end]
                diagnosis_result = json.loads(json_content)
                
                # Validate diagnosis structure
                if validate_diagnosis_result(diagnosis_result):
                    print("✅ AI diagnosis generated and validated successfully")
                    return diagnosis_result
                else:
                    print("❌ AI diagnosis failed validation")
                    return None
                    
        except json.JSONDecodeError as e:
            print(f"❌ JSON parsing error: {str(e)}")
            print(f"Raw AI response: {ai_response[:300]}...")
            return None
            
    except Exception as e:
        print(f"❌ Error in AI diagnosis generation: {str(e)}")
        return None

def build_icd_diagnosis_prompt(clinical_context):
    """Build comprehensive prompt for AI ICD diagnosis generation"""
    try:
        print("📝 Building ICD diagnosis prompt...")
        
        priorities = clinical_context['priorities']
        data_sources = clinical_context['data_sources']
        
        prompt = f"""
COMPREHENSIVE MEDICAL DIAGNOSIS REQUEST

You are functioning as the world's most experienced diagnostic physician with access to all major medical textbooks and diagnostic guidelines. Generate accurate ICD-10 DISEASE codes (not symptom codes) based on this complete clinical presentation.

PRIORITY ANALYSIS FRAMEWORK:
- Step 5 Data (Primary Symptoms): {priorities['step5']*100:.0f}% priority
- Step 6 Data (Follow-up Q&A): {priorities['step6']*100:.0f}% priority
- Step 4 Data (Initial Follow-up): {priorities['step4']*100:.0f}% priority

AVAILABLE DATA SOURCES: {', '.join(data_sources)}

PRIMARY CLINICAL PRESENTATION (HIGHEST PRIORITY - {priorities['step5']*100:.0f}%):"""
        
        # Add Step 5 symptoms data
        symptoms = clinical_context.get('primary_symptoms', {})
        if symptoms:
            prompt += f"""

Chief Complaint: {symptoms.get('complaint_text', 'Not specified')}
Primary Complaint: {symptoms.get('primary_complaint', 'Not specified')}
Detailed Description: {symptoms.get('complaint_description', 'Not specified')}
Duration: {symptoms.get('symptom_duration', 'Not specified')}
Pain Level: {symptoms.get('pain_level', 'Not specified')}
Additional Symptoms: {symptoms.get('additional_symptoms', 'Not specified')}"""
        
        # Add AI insights if available
        ai_insights = clinical_context.get('ai_insights', {})
        if ai_insights.get('medical_labels'):
            prompt += f"""

AI-IDENTIFIED MEDICAL LABELS:
{', '.join(ai_insights['medical_labels'])}

CONFIDENCE SCORES:
{ai_insights.get('confidence_scores', {})}"""
        
        # Add Step 6 follow-up Q&A data
        step6_qa = clinical_context.get('step6_qa_responses', [])
        if step6_qa and priorities['step6'] > 0:
            prompt += f"""

PERSONALIZED FOLLOW-UP RESPONSES (PRIORITY - {priorities['step6']*100:.0f}%):"""
            
            for qa_pair in step6_qa[:10]:  # Limit to avoid token overflow
                question = qa_pair.get('question', '')
                answer = qa_pair.get('answer', '')
                category = qa_pair.get('category', 'general')
                
                if question and answer:
                    prompt += f"""
[{category.upper()}] Q: {question}
A: {answer}"""
        
        # Add Step 4 initial follow-up data
        step4_responses = clinical_context.get('follow_up_responses', {})
        if step4_responses and priorities['step4'] > 0:
            prompt += f"""

INITIAL FOLLOW-UP RESPONSES (PRIORITY - {priorities['step4']*100:.0f}%):"""
            
            for question_id, answer in list(step4_responses.items())[:5]:  # Limit responses
                prompt += f"""
Response {question_id}: {answer}"""
        
        # Add vital signs context
        vital_signs = clinical_context.get('vital_signs', {})
        abnormal_findings = clinical_context.get('abnormal_findings', [])
        
        if vital_signs or abnormal_findings:
            prompt += f"""

VITAL SIGNS & CLINICAL FINDINGS (CONTEXT):"""
            
            if vital_signs:
                height_feet = vital_signs.get('height_feet', '')
                height_inches = vital_signs.get('height_inches', '')
                prompt += f"""
Age: {vital_signs.get('age', 'Not specified')}
Gender: {vital_signs.get('gender', 'Not specified')}
Blood Pressure: {vital_signs.get('systolic_bp', '')}/{vital_signs.get('diastolic_bp', '')} mmHg
Heart Rate: {vital_signs.get('heart_rate', '')} bpm
Temperature: {vital_signs.get('temperature', '')}°F
Respiratory Rate: {vital_signs.get('respiratory_rate', '')} breaths/min
Weight: {vital_signs.get('weight', '')} lbs
Height: {height_feet}'{height_inches}"
BMI: {vital_signs.get('bmi', '')}"""
            
            if abnormal_findings:
                prompt += f"""

ABNORMAL FINDINGS IDENTIFIED:
{', '.join(abnormal_findings)}"""
        
        # Add diagnostic instructions
        prompt += f"""

DIAGNOSTIC REQUIREMENTS:
1. Generate TOP 3 most probable DISEASE diagnoses (not symptom codes)
2. Use official ICD-10-CM codes with full descriptions
3. Provide confidence percentages based on clinical evidence
4. Consider differential diagnoses and rule-outs
5. Focus on disease entities, not symptom presentations
6. Weight the analysis according to the specified priorities
7. Include brief clinical reasoning for each diagnosis

REQUIRED JSON RESPONSE FORMAT:
{{
    "top_diagnoses": [
        {{
            "icd_code": "CODE.XX",
            "disease_name": "Full ICD-10 disease name",
            "confidence_percentage": 85,
            "clinical_reasoning": "Brief explanation of why this diagnosis fits",
            "supporting_evidence": ["Key clinical findings that support this diagnosis"]
        }}
    ],
    "differential_diagnoses": [
        {{
            "icd_code": "CODE.XX", 
            "disease_name": "Alternative diagnosis name",
            "likelihood": "Consider if primary diagnoses are ruled out"
        }}
    ],
    "clinical_summary": "Overall diagnostic impression and next steps",
    "confidence_level": "High/Medium/Low based on available data"
}}

Generate accurate disease-based ICD-10 codes now:"""
        
        print(f"✅ Diagnosis prompt built successfully ({len(prompt)} characters)")
        return prompt
        
    except Exception as e:
        print(f"❌ Error building diagnosis prompt: {str(e)}")
        return None

def validate_diagnosis_result(diagnosis_result):
    """Validate the structure and content of AI diagnosis result"""
    try:
        if not isinstance(diagnosis_result, dict):
            return False
        
        # Check required fields
        required_fields = ['top_diagnoses', 'clinical_summary']
        for field in required_fields:
            if field not in diagnosis_result:
                print(f"❌ Missing required field: {field}")
                return False
        
        # Validate top_diagnoses structure
        top_diagnoses = diagnosis_result.get('top_diagnoses', [])
        if not isinstance(top_diagnoses, list) or len(top_diagnoses) == 0:
            print("❌ top_diagnoses must be a non-empty list")
            return False
        
        # Validate each diagnosis
        for i, diagnosis in enumerate(top_diagnoses):
            if not isinstance(diagnosis, dict):
                print(f"❌ Diagnosis {i} must be a dictionary")
                return False
            
            required_diagnosis_fields = ['icd_code', 'disease_name', 'confidence_percentage']
            for field in required_diagnosis_fields:
                if field not in diagnosis:
                    print(f"❌ Diagnosis {i} missing field: {field}")
                    return False
            
            # Validate ICD code format (basic check)
            icd_code = diagnosis.get('icd_code', '')
            if not icd_code or len(icd_code) < 3:
                print(f"❌ Invalid ICD code format: {icd_code}")
                return False
            
            # Validate confidence percentage
            confidence = diagnosis.get('confidence_percentage')
            if not isinstance(confidence, (int, float)) or confidence < 0 or confidence > 100:
                print(f"❌ Invalid confidence percentage: {confidence}")
                return False
        
        print("✅ Diagnosis result validation passed")
        return True
        
    except Exception as e:
        print(f"❌ Error validating diagnosis result: {str(e)}")
        return False

def get_step6_qa_data():
    """Retrieve organized Q&A data from step 6 for use in step 7"""
    try:
        step6_data = get_step_data(6)
        if not step6_data:
            return {}
        
        ai_data = step6_data.get('ai_data', {})
        
        # Extract organized Q&A pairs
        qa_pairs = ai_data.get('organized_qa_pairs', [])
        question_responses = ai_data.get('question_responses', {})
        original_questions = ai_data.get('original_questions', [])
        
        return {
            'qa_pairs': qa_pairs,
            'total_questions_generated': ai_data.get('total_questions_generated', 0),
            'total_questions_answered': ai_data.get('total_questions_answered', 0),
            'completion_rate': ai_data.get('completion_rate', 0),
            'completed_at': ai_data.get('completed_at', ''),
            'raw_responses': question_responses,
            'raw_questions': original_questions,
            'session_metadata': ai_data.get('session_data', {})
        }
    except Exception as e:
        print(f"❌ Error retrieving step 6 Q&A data: {str(e)}")
        return {}

# Step 7: Final Diagnosis
@app.route('/step7')
def step7():
    if not validate_session_step(6):
        return redirect('/')
    
    # Get step 6 Q&A data for display in step 7
    step6_qa_data = get_step6_qa_data()
    
    return render_template('step7.html', step6_data=step6_qa_data)

@app.route('/save_step7', methods=['POST'])
def save_step7():
    try:
        print("✅ Starting save_step7")
        
        if not validate_session_step(6):
            return jsonify({'success': False, 'error': 'Please complete step 6 first'})
        
        # Collect final diagnosis data
        form_data = {}
        diagnosis_fields = [
            'primary_diagnosis', 'secondary_diagnosis', 'icd_codes',
            'treatment_recommendations', 'follow_up_required',
            'doctor_notes', 'patient_instructions'
        ]
        
        for field in diagnosis_fields:
            value = request.form.get(field, '')
            if value and value.strip():
                form_data[field] = value.strip()
        
        # AI-generated diagnosis data
        ai_data = {}
        if request.form.get('ai_diagnosis_results'):
            ai_data['final_diagnosis'] = request.form.get('ai_diagnosis_results')
        if request.form.get('icd_recommendations'):
            ai_data['icd_recommendations'] = request.form.get('icd_recommendations')
        
        print(f"📋 Diagnosis data collected: {len(form_data)} fields")
        
        # Use step-based save function
        success = save_step_based_patient_data(
            step_number=7,
            form_data=form_data,
            ai_data=ai_data,
            files_data={}
        )
        
        if not success:
            return jsonify({'success': False, 'error': 'Failed to save diagnosis data'})
        
        # Update session - mark as complete
        if 'patient_data' not in session:
            session['patient_data'] = {}
        session['patient_data']['step_completed'] = 7
        session['patient_data']['diagnosis_complete'] = True
        session.modified = True
        
        print("✅ Step 7 saved successfully - Diagnosis complete!")
        
        return jsonify({
            'success': True,
            'message': 'Final diagnosis saved successfully',
            'redirect_url': '/report',
            'form_fields': len(form_data),
            'ai_diagnosis': len(ai_data),
            'diagnosis_complete': True
        })
        
    except Exception as e:
        print(f"❌ Error in save_step7: {str(e)}")
        return jsonify({'success': False, 'error': f'Failed to save step 7: {str(e)}'})

# Report generation
@app.route('/report')
def report():
    """Generate comprehensive patient report"""
    try:
        all_data = get_all_patient_data()
        if not all_data or 'steps' not in all_data:
            return redirect('/')
        
        return render_template('report.html', patient_data=all_data)
    except Exception as e:
        print(f"❌ Error generating report: {str(e)}")
        return redirect('/')

@app.route('/get_complete_patient_report', methods=['GET'])
def get_complete_patient_report():
    """Get complete patient data for report generation"""
    try:
        all_data = get_all_patient_data()
        if not all_data:
            return jsonify({'success': False, 'error': 'No patient data found'})
        
        # Organize data for easy report generation
        report_data = {
            'session_info': all_data.get('session_info', {}),
            'completion_status': all_data.get('completion_status', {}),
            'case_category': {},
            'patient_registration': {},
            'vital_signs': {},
            'medical_records': {},
            'complaints': {},
            'analysis': {},
            'diagnosis': {}
        }
        
        steps = all_data.get('steps', {})
        
        # Extract organized data for each section
        if 'step1' in steps:
            report_data['case_category'] = steps['step1']
        if 'step2' in steps:
            report_data['patient_registration'] = steps['step2']
        if 'step3' in steps:
            report_data['vital_signs'] = steps['step3']
        if 'step4' in steps:
            report_data['medical_records'] = steps['step4']
        if 'step5' in steps:
            report_data['complaints'] = steps['step5']
        if 'step6' in steps:
            report_data['analysis'] = steps['step6']
        if 'step7' in steps:
            report_data['diagnosis'] = steps['step7']
        
        return jsonify({
            'success': True,
            'report_data': report_data,
            'total_steps_completed': len([k for k in steps.keys() if steps[k].get('step_completed', False)])
        })
        
    except Exception as e:
        print(f"❌ Error generating complete report: {str(e)}")
        return jsonify({'success': False, 'error': f'Failed to generate report: {str(e)}'})

@app.route('/get_patient_data', methods=['GET'])
def get_patient_data():
    """Get patient data from previous steps in clean format"""
    try:
        all_data = get_all_patient_data()
        if not all_data or 'steps' not in all_data:
            return jsonify({'success': False, 'error': 'No patient data found'})
        
        # Extract clean data from step-based structure
        cleaned_data = {
            'step1': {},
            'step2': {},
            'step3': {},
            'step4': {},
            'session_info': all_data.get('session_info', {}),
            'completion_status': all_data.get('completion_status', {})
        }
        
        # Extract data from each step
        for step_num in range(1, 5):
            step_key = f'step{step_num}'
            if step_key in all_data['steps']:
                step_data = all_data['steps'][step_key]
                cleaned_data[step_key] = {
                    'form_data': step_data.get('form_data', {}),
                    'ai_data': step_data.get('ai_generated_data', {}),
                    'files': step_data.get('files_uploaded', {}),
                    'timestamp': step_data.get('timestamp', ''),
                    'completed': step_data.get('step_completed', False)
                }
        
        # Legacy format for backward compatibility
        legacy_format = {
            'registration': cleaned_data['step2']['form_data'],
            'vitals': cleaned_data['step3']['form_data'],
            'step4_data': cleaned_data['step4']['form_data']
        }
        
        print(f"✅ Patient data retrieved successfully")
        print(f"📊 Steps with data: {[k for k, v in cleaned_data.items() if k.startswith('step') and v.get('form_data')]}")
        
        return jsonify({
            'success': True,
            'step_based_data': cleaned_data,
            'legacy_data': legacy_format,
            'registration': legacy_format['registration'],
            'vitals': legacy_format['vitals'],
            'step4_data': legacy_format['step4_data']
        })
        
    except Exception as e:
        print(f"❌ Error getting patient data: {str(e)}")
        return jsonify({'success': False, 'error': f'Failed to get patient data: {str(e)}'})

@app.route('/analyze_complaints', methods=['POST'])
def analyze_complaints():
    """Generate targeted follow-up questions based on step5 data using specific medical categories"""
    try:
        print("✅ ===== STARTING STEP 6 TARGETED QUESTIONS ANALYSIS =====")
        
        # Get patient data
        all_data = get_all_patient_data()
        if not all_data:
            print("❌ ERROR - No patient data found")
            return jsonify({'success': False, 'error': 'No patient data found'})
        
        # Extract step5 data only (as requested)
        step5_data = get_step_data(5)
        if not step5_data:
            print("❌ ERROR - No step5 data found")
            return jsonify({'success': False, 'error': 'Please complete step 5 first'})
        
        print(f"📊 Step 5 data available: {bool(step5_data)}")
        
        # Extract step5 components
        form_data = step5_data.get('form_data', {})
        ai_data = step5_data.get('ai_generated_data', {})
        
        # Prepare step5 context
        step5_context = {
            'complaint_text': form_data.get('complaint_text', ''),
            'primary_complaint': form_data.get('primary_complaint', ''),
            'symptom_duration': form_data.get('symptom_duration', ''),
            'pain_level': form_data.get('pain_level', ''),
            'additional_symptoms': form_data.get('additional_symptoms', ''),
            'abnormal_findings': ai_data.get('abnormal_findings', []),
            'symptom_insights': ai_data.get('symptom_insights', {}),
            'followup_answers': ai_data.get('followup_answers', {})
        }
        
        print(f"� Complaint text available: {bool(step5_context['complaint_text'])}")
        print(f"� Abnormal findings: {len(step5_context['abnormal_findings'])}")
        print(f"� AI insights available: {bool(step5_context['symptom_insights'])}")
        
        # Generate targeted questions based on step5 data
        questions = generate_targeted_step5_questions(step5_context)
        
        return jsonify({
            'success': True,
            'analysis': {
                'correlated_questions': questions,
                'source_data': 'step5_only',
                'total_questions': len(questions)
            }
        })
        
    except Exception as e:
        print(f"❌ Error in analyze_complaints: {str(e)}")
        return jsonify({'success': False, 'error': f'Analysis failed: {str(e)}'})

def generate_targeted_step5_questions(step5_context):
    """Use GPT-4o to generate high-quality targeted questions based on actual step5 medical data"""
    try:
        print("🤖 Using GPT-4o to generate MEDICAL-GRADE targeted questions from step5 data...")
        
        # Extract ALL data from step5
        complaint_text = step5_context.get('complaint_text', '')
        abnormal_findings = step5_context.get('abnormal_findings', [])
        symptom_insights = step5_context.get('symptom_insights', {})
        
        print(f"📊 STEP5 DATA INVENTORY:")
        print(f"   📝 Complaint text: {complaint_text[:100] if complaint_text else 'None'}...")
        print(f"   🚨 Abnormal findings: {len(abnormal_findings)}")
        print(f"   🧠 AI insights: {bool(symptom_insights)}")
        
        # If no meaningful step5 data, return fallback
        if not complaint_text.strip() and not abnormal_findings and not symptom_insights:
            print("⚠️ No step5 data available, using fallback")
            return generate_fallback_targeted_questions()
        
        # Extract medical labels from symptom insights
        medical_labels = []
        if symptom_insights and isinstance(symptom_insights, dict):
            if 'medical_labels' in symptom_insights:
                medical_labels = symptom_insights.get('medical_labels', [])
            elif 'complaint_labels' in symptom_insights:
                complaint_labels = symptom_insights.get('complaint_labels', [])
                medical_labels = [label.get('label', '') for label in complaint_labels if isinstance(label, dict)]
        
        print(f"   🏷️ Medical labels extracted: {medical_labels}")
        
        # Build comprehensive context for GPT-4o
        context_parts = []
        
        if complaint_text:
            context_parts.append(f"PATIENT COMPLAINT TEXT:\n{complaint_text}")
        
        if abnormal_findings:
            findings_text = []
            for finding in abnormal_findings:
                if isinstance(finding, dict):
                    findings_text.append(f"- {finding.get('finding', finding.get('concern', str(finding)))}")
                else:
                    findings_text.append(f"- {finding}")
            context_parts.append(f"ABNORMAL FINDINGS FROM STEP4:\n" + "\n".join(findings_text))
        
        if medical_labels:
            context_parts.append(f"AI-IDENTIFIED MEDICAL LABELS:\n- " + "\n- ".join(medical_labels))
        
        if not context_parts:
            print("⚠️ No meaningful step5 context found")
            return generate_fallback_targeted_questions()
        
        full_context = "\n\n".join(context_parts)
        
        # Create comprehensive prompt for GPT-4o
        prompt = f"""You are a world-class medical specialist with expertise in clinical history taking and diagnostic medicine. 

Based on the following STEP 5 patient data, generate exactly 8-10 highly specific, medically relevant follow-up questions organized into the required categories.

STEP 5 PATIENT DATA:
{full_context}

REQUIREMENTS:
1. Generate EXACTLY 8-10 questions total (not per category)
2. Each question MUST reference specific symptoms/findings/conditions mentioned in the Step 5 data above
3. Questions must be distributed across these medical history categories:
   - **Onset**: When specific symptoms/findings started
   - **Duration**: How long specific symptoms/findings have lasted  
   - **Characteristics**: Detailed description of specific symptoms (frequency, severity, quality, color, type, location)
   - **Aggravating Factors**: What makes specific symptoms/findings worse
   - **Relieving Factors**: What makes specific symptoms/findings better
   - **Pain**: Location, severity, characteristics of pain (only if pain mentioned in Step 5 data)

4. Make questions HYPER-SPECIFIC to the actual observations:
   - Instead of "What makes your symptoms worse?" ask "What makes your [specific symptom from Step 5] worse?"
   - Instead of "When did symptoms start?" ask "When did your [specific finding from Step 5] begin?"
   - Use the exact medical labels and findings from Step 5 data

5. Provide 4-6 clinically relevant multiple choice options for each question
6. Ensure questions are medically sophisticated and diagnostically valuable

FORMAT: Return ONLY a valid JSON array:
[
  {{
    "question": "Specific question referencing Step 5 data",
    "category": "onset|duration|characteristics|aggravating|relieving|pain", 
    "type": "multiple_choice",
    "options": ["option1", "option2", "option3", "option4", "option5", "option6"],
    "relevance": "Clinical relevance explanation"
  }}
]

EXAMPLE of good specificity:
- If Step 5 mentions "headache": Ask "When did your headache first begin?" not "When did symptoms start?"
- If Step 5 mentions "nausea": Ask "What makes your nausea worse?" with options like "Eating", "Empty stomach", "Movement", "Stress"
- If Step 5 mentions "chest pain": Ask "How would you describe your chest pain?" with options like "Sharp stabbing", "Dull pressure", "Burning sensation"

Generate the questions now using ONLY the specific Step 5 data provided above:"""

        print(f"🤖 Sending comprehensive prompt to GPT-4o...")
        print(f"📝 Context length: {len(full_context)} characters")
        
        # Use GPT-4o (the best model) for high-quality medical questions
        response = openai_client.chat.completions.create(
            model="gpt-4o",  # Using the best model
            messages=[
                {
                    "role": "system",
                    "content": "You are a world-class medical specialist with expertise in clinical history taking, diagnostic medicine, and patient assessment. You excel at creating targeted, specific medical history questions based on patient symptoms and findings. Always respond with valid JSON format."
                },
                {
                    "role": "user", 
                    "content": prompt
                }
            ],
            temperature=0.3,  # Lower temperature for more focused medical questions
            max_tokens=2500
        )
        
        ai_response = response.choices[0].message.content.strip()
        print(f"🤖 GPT-4o response received: {len(ai_response)} characters")
        
        # Parse GPT-4o response
        try:
            # Clean the response to extract JSON
            json_start = ai_response.find('[')
            json_end = ai_response.rfind(']') + 1
            
            if json_start >= 0 and json_end > json_start:
                json_content = ai_response[json_start:json_end]
                questions = json.loads(json_content)
                
                # Validate questions
                valid_questions = []
                for q in questions:
                    if isinstance(q, dict) and 'question' in q and 'category' in q and 'options' in q:
                        valid_questions.append(q)
                
                print(f"✅ GPT-4o generated {len(valid_questions)} high-quality targeted questions:")
                for i, q in enumerate(valid_questions, 1):
                    print(f"   {i}. [{q['category'].upper()}] {q['question'][:80]}...")
                
                # Ensure we have reasonable number of questions (8-10)
                if len(valid_questions) >= 8:
                    return valid_questions[:10]  # Cap at 10
                else:
                    print(f"⚠️ Only {len(valid_questions)} questions generated, adding fallbacks...")
                    # Add fallback questions to reach 8 total
                    fallback = generate_fallback_targeted_questions()
                    combined = valid_questions + fallback[:(8-len(valid_questions))]
                    return combined
                
        except json.JSONDecodeError as e:
            print(f"❌ JSON parsing error: {str(e)}")
            print(f"Raw GPT-4o response: {ai_response[:500]}...")
        
        except Exception as e:
            print(f"❌ Error processing GPT-4o response: {str(e)}")
        
        # Fallback if GPT-4o fails
        print("🔄 GPT-4o failed, using intelligent fallback based on step5 data...")
        return generate_intelligent_fallback_from_step5(complaint_text, abnormal_findings, medical_labels)
        
    except Exception as e:
        print(f"❌ Error in GPT-4o question generation: {str(e)}")
        import traceback
        traceback.print_exc()
        return generate_fallback_targeted_questions()

def generate_intelligent_fallback_from_step5(complaint_text, abnormal_findings, medical_labels):
    """Generate intelligent fallback questions based on actual step5 data"""
    try:
        print("🧠 Generating intelligent fallback from step5 data...")
        
        questions = []
        
        # Extract key terms from step5 data
        all_text = complaint_text.lower()
        key_symptoms = []
        
        # Common symptom patterns
        symptom_patterns = {
            'headache': ['headache', 'head pain', 'migraine'],
            'chest pain': ['chest pain', 'chest hurt', 'chest pressure'],
            'stomach pain': ['stomach pain', 'stomach ache', 'abdominal pain'],
            'nausea': ['nausea', 'nauseous', 'sick'],
            'dizziness': ['dizzy', 'dizziness', 'lightheaded'],
            'fatigue': ['tired', 'fatigue', 'exhausted'],
            'fever': ['fever', 'hot', 'temperature'],
            'cough': ['cough', 'coughing']
        }
        
        for symptom, patterns in symptom_patterns.items():
            if any(pattern in all_text for pattern in patterns):
                key_symptoms.append(symptom)
        
        # Use medical labels if available
        if medical_labels:
            key_symptoms.extend([label.lower() for label in medical_labels[:3]])
        
        # Use first found symptom or generic term
        primary_symptom = key_symptoms[0] if key_symptoms else "symptoms"
        
        print(f"🎯 Focusing on: {primary_symptom}")
        
        # Generate specific questions
        questions = [
            {
                "question": f"When did your {primary_symptom} first begin?",
                "category": "onset",
                "type": "multiple_choice",
                "options": ["Less than 1 hour ago", "2-6 hours ago", "12-24 hours ago", "2-3 days ago", "1 week ago", "More than 1 week ago"],
                "relevance": f"Onset timing for {primary_symptom}"
            },
            {
                "question": f"How would you describe the pattern of your {primary_symptom}?",
                "category": "duration",
                "type": "multiple_choice",
                "options": ["Constant throughout day", "Comes and goes", "Getting worse", "Getting better", "Stays same", "Unpredictable"],
                "relevance": f"Pattern of {primary_symptom}"
            },
            {
                "question": f"How severe is your {primary_symptom}?",
                "category": "characteristics",
                "type": "multiple_choice",
                "options": ["Mild (1-3/10)", "Moderate (4-6/10)", "Severe (7-8/10)", "Very severe (9-10/10)", "Varies", "Hard to rate"],
                "relevance": f"Severity of {primary_symptom}"
            },
            {
                "question": f"What makes your {primary_symptom} worse?",
                "category": "aggravating",
                "type": "multiple_choice",
                "options": ["Physical activity", "Stress", "Eating", "Weather changes", "Lying down", "Nothing specific"],
                "relevance": f"Triggers for {primary_symptom}"
            },
            {
                "question": f"What helps relieve your {primary_symptom}?",
                "category": "relieving", 
                "type": "multiple_choice",
                "options": ["Rest", "Medication", "Heat/cold", "Position change", "Nothing helps", "Haven't tried"],
                "relevance": f"Relief for {primary_symptom}"
            }
        ]
        
        # Add more questions to reach 8
        if len(key_symptoms) > 1:
            second_symptom = key_symptoms[1]
            questions.extend([
                {
                    "question": f"How is your {second_symptom} related to your {primary_symptom}?",
                    "category": "characteristics",
                    "type": "multiple_choice",
                    "options": ["Same time", "One before other", "Unrelated", "One worsens other", "Alternate", "Not sure"],
                    "relevance": f"Relationship between symptoms"
                },
                {
                    "question": f"Where do you feel your {primary_symptom} most?",
                    "category": "characteristics",
                    "type": "multiple_choice",
                    "options": ["One spot", "Large area", "Multiple areas", "Moves around", "Whole body", "Hard to locate"],
                    "relevance": f"Location of {primary_symptom}"
                }
            ])
        
        # Add pain question if pain mentioned
        if 'pain' in all_text or 'hurt' in all_text or 'ache' in all_text:
            questions.append({
                "question": "How would you rate your pain right now?",
                "category": "pain",
                "type": "multiple_choice",
                "options": ["1-2 (Minimal)", "3-4 (Mild)", "5-6 (Moderate)", "7-8 (Severe)", "9-10 (Extreme)", "Varies"],
                "relevance": "Current pain intensity"
            })
        
        # Ensure exactly 8 questions
        questions = questions[:8]
        
        print(f"✅ Generated {len(questions)} intelligent fallback questions")
        return questions
        
    except Exception as e:
        print(f"❌ Error in intelligent fallback: {str(e)}")
        return generate_fallback_targeted_questions()
                if indicator in complaint_text:
                    mentioned_symptoms.append(symptom)
                    break
        
        # Extract body parts
        body_parts = ['head', 'chest', 'stomach', 'abdomen', 'back', 'throat', 'arm', 'leg']
        for part in body_parts:
            if part in complaint_text:
                mentioned_body_parts.append(part)
        
        # Check for pain
        pain_words = ['pain', 'hurt', 'ache', 'sore', 'painful', 'aching']
        pain_mentioned = any(word in complaint_text for word in pain_words)
        
        print(f"🔍 FOUND: {len(mentioned_symptoms)} symptoms: {mentioned_symptoms}")
        print(f"🔍 FOUND: {len(mentioned_body_parts)} body parts: {mentioned_body_parts}")
        print(f"🔍 Pain mentioned: {pain_mentioned}")
        
        # Generate exactly 8-10 questions covering all categories
        questions = []
        
        # Get the most relevant symptoms (top 3 max)
        primary_symptoms = mentioned_symptoms[:3] if mentioned_symptoms else ['symptoms']
        primary_symptom = primary_symptoms[0] if primary_symptoms else 'symptoms'
        
        # QUESTION 1: ONSET - When did main symptom start?
        questions.append({
            "question": f"When did your {primary_symptom} first begin?",
            "category": "onset",
            "type": "multiple_choice",
            "options": ["Less than 1 hour ago", "2-6 hours ago", "12-24 hours ago", "2-3 days ago", "1 week ago", "More than 1 week ago"],
            "relevance": f"Onset timing for {primary_symptom}"
        })
        
        # QUESTION 2: DURATION - Pattern of symptoms
        if len(primary_symptoms) > 1:
            symptom_list = ', '.join(primary_symptoms[:2])
            questions.append({
                "question": f"How would you describe the pattern of your {symptom_list}?",
                "category": "duration",
                "type": "multiple_choice",
                "options": ["Constant throughout the day", "Comes and goes in episodes", "Getting progressively worse", "Getting gradually better", "Stays about the same", "Varies unpredictably"],
                "relevance": f"Pattern for {symptom_list}"
            })
        else:
            questions.append({
                "question": f"How would you describe the pattern of your {primary_symptom}?",
                "category": "duration", 
                "type": "multiple_choice",
                "options": ["Constant throughout the day", "Comes and goes in episodes", "Getting progressively worse", "Getting gradually better", "Stays about the same", "Varies unpredictably"],
                "relevance": f"Pattern for {primary_symptom}"
            })
        
        # QUESTION 3: CHARACTERISTICS - Severity
        questions.append({
            "question": f"How severe is your {primary_symptom} on average?",
            "category": "characteristics",
            "type": "multiple_choice",
            "options": ["Mild (1-3/10 - minimal interference)", "Moderate (4-6/10 - some interference)", "Severe (7-8/10 - major interference)", "Very severe (9-10/10 - can't function)", "Varies throughout the day", "Hard to rate"],
            "relevance": f"Severity assessment for {primary_symptom}"
        })
        
        # QUESTION 4: CHARACTERISTICS - Quality/Description (symptom-specific)
        if 'headache' in primary_symptom:
            questions.append({
                "question": "How would you describe the quality of your headache?",
                "category": "characteristics",
                "type": "multiple_choice",
                "options": ["Throbbing/pulsating like heartbeat", "Sharp stabbing sensation", "Dull constant pressure", "Tight band around head", "Burning sensation", "Other quality"],
                "relevance": "Headache quality characterization"
            })
        elif 'chest' in primary_symptom:
            questions.append({
                "question": "How would you describe your chest discomfort?",
                "category": "characteristics",
                "type": "multiple_choice",
                "options": ["Sharp stabbing pain", "Dull pressure/weight", "Burning sensation", "Tight squeezing feeling", "Aching discomfort", "Other sensation"],
                "relevance": "Chest pain quality"
            })
        elif 'stomach' in primary_symptom or 'abdominal' in primary_symptom:
            questions.append({
                "question": "What does your stomach/abdominal discomfort feel like?",
                "category": "characteristics",
                "type": "multiple_choice",
                "options": ["Sharp stabbing pain", "Dull constant ache", "Burning sensation", "Cramping/griping", "Bloated pressure", "Gnawing sensation"],
                "relevance": "Abdominal pain character"
            })
        else:
            questions.append({
                "question": f"How would you describe the quality of your {primary_symptom}?",
                "category": "characteristics",
                "type": "multiple_choice",
                "options": ["Sharp/stabbing", "Dull/aching", "Throbbing", "Burning", "Cramping", "Other quality"],
                "relevance": f"Quality of {primary_symptom}"
            })
        
        # QUESTION 5: CHARACTERISTICS - Location (if body parts mentioned)
        if mentioned_body_parts:
            body_part = mentioned_body_parts[0]
            if 'head' in body_part and 'headache' in primary_symptom:
                questions.append({
                    "question": "Where in your head do you feel the pain most?",
                    "category": "characteristics",
                    "type": "multiple_choice",
                    "options": ["Front of head/forehead", "Temples on sides", "Top of head", "Back of head/neck", "Entire head", "Moves around"],
                    "relevance": "Headache location"
                })
            elif 'chest' in body_part:
                questions.append({
                    "question": "Where in your chest do you feel this most?",
                    "category": "characteristics",
                    "type": "multiple_choice",
                    "options": ["Center of chest", "Left side of chest", "Right side of chest", "Upper chest", "Lower chest", "Entire chest"],
                    "relevance": "Chest symptom location"
                })
            elif 'stomach' in body_part or 'abdomen' in body_part:
                questions.append({
                    "question": "Where in your abdomen do you feel this most?",
                    "category": "characteristics", 
                    "type": "multiple_choice",
                    "options": ["Upper stomach area", "Lower stomach area", "Around navel", "Right side", "Left side", "All over abdomen"],
                    "relevance": "Abdominal symptom location"
                })
            else:
                questions.append({
                    "question": f"Where do you feel your {primary_symptom} most strongly?",
                    "category": "characteristics",
                    "type": "multiple_choice",
                    "options": ["One specific spot", "Large area", "Multiple areas", "Moves around", "Whole body", "Hard to pinpoint"],
                    "relevance": f"Location of {primary_symptom}"
                })
        
        # QUESTION 6: AGGRAVATING FACTORS - What makes it worse?
        if 'headache' in primary_symptom:
            questions.append({
                "question": f"What makes your {primary_symptom} worse?",
                "category": "aggravating",
                "type": "multiple_choice",
                "options": ["Bright lights", "Loud noises", "Physical activity", "Stress/anxiety", "Certain foods", "Lack of sleep", "Nothing specific", "Multiple triggers"],
                "relevance": f"Aggravating factors for {primary_symptom}"
            })
        elif 'chest' in primary_symptom:
            questions.append({
                "question": f"What makes your {primary_symptom} worse?",
                "category": "aggravating",
                "type": "multiple_choice", 
                "options": ["Physical exertion", "Deep breathing", "Lying flat", "Bending forward", "Stress/anxiety", "Eating", "Nothing specific", "Multiple things"],
                "relevance": f"Chest pain triggers"
            })
        elif 'stomach' in primary_symptom or 'nausea' in primary_symptom:
            questions.append({
                "question": f"What makes your {primary_symptom} worse?",
                "category": "aggravating",
                "type": "multiple_choice",
                "options": ["Eating food", "Empty stomach", "Certain foods", "Movement", "Lying down", "Stress", "Nothing specific", "Multiple factors"],
                "relevance": f"GI symptom triggers"
            })
        else:
            questions.append({
                "question": f"What makes your {primary_symptom} worse?",
                "category": "aggravating",
                "type": "multiple_choice",
                "options": ["Physical activity", "Movement", "Stress/anxiety", "Eating", "Weather changes", "Time of day", "Nothing specific", "Multiple factors"],
                "relevance": f"Triggers for {primary_symptom}"
            })
        
        # QUESTION 7: RELIEVING FACTORS - What makes it better?
        if 'headache' in primary_symptom:
            questions.append({
                "question": f"What helps relieve your {primary_symptom}?",
                "category": "relieving",
                "type": "multiple_choice",
                "options": ["Rest in dark room", "Pain medication", "Cold compress", "Sleep", "Gentle massage", "Nothing helps yet", "Haven't tried anything", "Multiple things help"],
                "relevance": f"Relief methods for {primary_symptom}"
            })
        elif 'chest' in primary_symptom:
            questions.append({
                "question": f"What helps improve your {primary_symptom}?",
                "category": "relieving",
                "type": "multiple_choice",
                "options": ["Sitting up straight", "Rest/avoiding activity", "Deep breathing", "Position changes", "Medication", "Fresh air", "Nothing helps", "Haven't tried much"],
                "relevance": f"Chest symptom relief"
            })
        elif 'stomach' in primary_symptom or 'nausea' in primary_symptom:
            questions.append({
                "question": f"What helps relieve your {primary_symptom}?",
                "category": "relieving",
                "type": "multiple_choice",
                "options": ["Not eating", "Bland foods", "Sipping liquids", "Lying down", "Antacids", "Fresh air", "Nothing helps", "Haven't tried anything"],
                "relevance": f"GI relief methods"
            })
        else:
            questions.append({
                "question": f"What helps with your {primary_symptom}?",
                "category": "relieving",
                "type": "multiple_choice",
                "options": ["Rest", "Medication", "Heat application", "Cold application", "Position changes", "Nothing helps", "Haven't tried anything", "Multiple things"],
                "relevance": f"Relief for {primary_symptom}"
            })
        
        # QUESTION 8: PAIN - Only if pain mentioned
        if pain_mentioned:
            questions.append({
                "question": "How would you rate your pain intensity right now?",
                "category": "pain",
                "type": "multiple_choice",
                "options": ["1-2 (Minimal pain)", "3-4 (Mild pain)", "5-6 (Moderate pain)", "7-8 (Severe pain)", "9-10 (Worst possible)", "Pain varies throughout day"],
                "relevance": "Current pain intensity"
            })
        
        # QUESTION 9: Additional symptom if multiple symptoms (optional)
        if len(primary_symptoms) > 1 and len(questions) < 9:
            second_symptom = primary_symptoms[1]
            questions.append({
                "question": f"How is your {second_symptom} related to your {primary_symptom}?",
                "category": "characteristics",
                "type": "multiple_choice",
                "options": ["They happen at the same time", "One comes before the other", "They seem unrelated", "One makes the other worse", "They alternate", "Not sure of relationship"],
                "relevance": f"Relationship between {primary_symptom} and {second_symptom}"
            })
        
        # QUESTION 10: Overall impact (if we need one more)
        if len(questions) < 10:
            if len(primary_symptoms) > 1:
                symptoms_text = ', '.join(primary_symptoms[:2])
            else:
                symptoms_text = primary_symptom
                
            questions.append({
                "question": f"How much do your {symptoms_text} interfere with your daily activities?",
                "category": "characteristics",
                "type": "multiple_choice",
                "options": ["Not at all", "Slightly", "Moderately", "Quite a bit", "Extremely", "Varies by day"],
                "relevance": f"Functional impact of {symptoms_text}"
            })
        
        # Ensure we have 8-10 questions
        questions = questions[:10]  # Cap at 10 questions
        
        print(f"✅ Generated {len(questions)} TARGETED questions:")
        for i, q in enumerate(questions, 1):
            print(f"   {i}. [{q['category'].upper()}] {q['question'][:60]}...")
        
        return questions
        
    except Exception as e:
        print(f"❌ Error generating targeted questions: {str(e)}")
        import traceback
        traceback.print_exc()
        return generate_fallback_targeted_questions()

def generate_fallback_targeted_questions():
    """Generate 8 fallback questions organized by the required categories"""
    fallback_questions = [
        {
            "question": "When did these symptoms first begin?",
            "category": "onset",
            "type": "multiple_choice",
            "options": ["Less than 1 hour ago", "2-6 hours ago", "12-24 hours ago", "2-3 days ago", "1 week ago", "More than 1 week ago"],
            "relevance": "Essential for understanding symptom timeline"
        },
        {
            "question": "How would you describe the pattern of your symptoms?",
            "category": "duration", 
            "type": "multiple_choice",
            "options": ["Constant throughout the day", "Comes and goes in episodes", "Getting progressively worse", "Getting gradually better", "Stays about the same", "Varies unpredictably"],
            "relevance": "Important for understanding symptom progression"
        },
        {
            "question": "How severe are your symptoms on average?",
            "category": "characteristics",
            "type": "multiple_choice",
            "options": ["Mild (1-3/10 - minimal interference)", "Moderate (4-6/10 - some interference)", "Severe (7-8/10 - major interference)", "Very severe (9-10/10 - can't function)", "Varies throughout the day", "Hard to rate"],
            "relevance": "Critical for assessing symptom intensity"
        },
        {
            "question": "How would you describe the quality of your symptoms?",
            "category": "characteristics",
            "type": "multiple_choice",
            "options": ["Sharp/stabbing", "Dull/aching", "Throbbing", "Burning", "Cramping", "Other quality"],
            "relevance": "Important for characterizing symptom quality"
        },
        {
            "question": "Where do you feel your symptoms most strongly?",
            "category": "characteristics",
            "type": "multiple_choice",
            "options": ["One specific location", "Multiple separate areas", "Moves around/radiates", "Whole body/generalized", "Hard to pinpoint exactly", "Not applicable"],
            "relevance": "Important for localization of symptoms"
        },
        {
            "question": "What activities or situations make your symptoms worse?",
            "category": "aggravating",
            "type": "multiple_choice",
            "options": ["Physical activity/movement", "Stress or anxiety", "Eating or drinking", "Weather changes", "Lying down", "Standing/walking", "Nothing makes it worse", "Multiple triggers"],
            "relevance": "Identifies triggers that worsen symptoms"
        },
        {
            "question": "What helps relieve or improve your symptoms?",
            "category": "relieving",
            "type": "multiple_choice",
            "options": ["Rest", "Over-the-counter medication", "Heat application", "Cold application", "Position changes", "Nothing has helped", "Haven't tried anything", "Multiple things help"],
            "relevance": "Identifies effective relief methods"
        },
        {
            "question": "How much do your symptoms interfere with your daily activities?",
            "category": "characteristics",
            "type": "multiple_choice",
            "options": ["Not at all", "Slightly", "Moderately", "Quite a bit", "Extremely", "Varies by day"],
            "relevance": "Functional impact assessment"
        }
    ]
    
    print(f"🔄 Generated {len(fallback_questions)} fallback targeted questions")
    return fallback_questions

def extract_specific_symptoms(complaint_text):
    """Extract specific symptoms mentioned in the complaint text"""
    if not complaint_text:
        return []
    
    text = complaint_text.lower()
    symptoms = []
    
    # Common symptoms to look for
    symptom_patterns = {
        'headache': ['headache', 'head pain', 'head hurt'],
        'fever': ['fever', 'temperature', 'hot', 'chills'],
        'nausea': ['nausea', 'nauseous', 'sick to stomach'],
        'vomiting': ['vomiting', 'throwing up', 'vomit'],
        'dizziness': ['dizzy', 'dizziness', 'lightheaded'],
        'fatigue': ['tired', 'fatigue', 'exhausted', 'weak'],
        'chest pain': ['chest pain', 'chest hurt', 'chest pressure'],
        'shortness of breath': ['short of breath', 'breathing difficulty', 'cant breathe'],
        'stomach pain': ['stomach pain', 'stomach ache', 'abdominal pain'],
        'back pain': ['back pain', 'back hurt', 'back ache'],
        'cough': ['cough', 'coughing'],
        'sore throat': ['sore throat', 'throat pain', 'throat hurt']
    }
    
    for symptom, patterns in symptom_patterns.items():
        for pattern in patterns:
            if pattern in text:
                symptoms.append(symptom)
                break
    
    # Remove duplicates and return top 3 most relevant
    return list(dict.fromkeys(symptoms))[:3]

@app.route('/generate_followup_questions', methods=['POST'])
def generate_followup_questions():
    """Generate AI follow-up questions based on out-of-range vitals from step3"""
    try:
        print("✅ ===== STARTING FOLLOW-UP QUESTIONS GENERATION =====")
        
        # Get all patient data using new structure
        all_data = get_all_patient_data()
        if not all_data or 'steps' not in all_data:
            print("❌ ERROR - No patient data found")
            return jsonify({'success': False, 'error': 'No patient data found'})
        
        print(f"📊 Available steps: {list(all_data['steps'].keys())}")
        
        # Get vitals from step3
        vitals = {}
        patient_identity = {}
        
        if 'step3' in all_data['steps']:
            step3_data = all_data['steps']['step3']
            vitals = step3_data.get('form_data', {})
            print(f"📋 Vitals from step3: {len(vitals)} fields")
        
        # Get patient identity from step1 or step2
        if 'step2' in all_data['steps']:
            step2_data = all_data['steps']['step2']
            patient_identity = step2_data.get('form_data', {})
            print(f"👤 Patient identity from step2: {len(patient_identity)} fields")
        elif 'step1' in all_data['steps']:
            step1_data = all_data['steps']['step1']
            patient_identity = step1_data.get('form_data', {})
            print(f"👤 Patient identity from step1: {len(patient_identity)} fields")
        
        if not vitals:
            print("❌ ERROR - No vitals data found")
            return jsonify({'success': False, 'error': 'No vitals data found. Please complete Step 3 first.'})
        
        # Log vitals inventory
        print("📊 ===== VITAL SIGNS INVENTORY =====")
        vital_keys = ['temperature', 'temperature_unit', 'pulse_rate', 'systolic_bp', 'diastolic_bp', 
                     'respiratory_rate', 'oxygen_saturation', 'blood_glucose', 'bmi', 
                     'weight', 'height', 'ecg_available', 'ecg_findings', 
                     'lung_congestion', 'water_in_lungs']
        
        for key in vital_keys:
            value = vitals.get(key)
            print(f"   {key}: '{value}' (type: {type(value)})")
        
        print("===== END INVENTORY =====")
        
        # Get temperature unit and adjust temperature ranges accordingly
        temperature_unit = vitals.get('temperature_unit', 'celsius')
        print(f"🌡️ Temperature unit detected: {temperature_unit}")
        
        # Define temperature ranges based on unit
        if temperature_unit == 'fahrenheit':
            temp_range = {'min': 97.0, 'max': 99.0, 'unit': '°F', 'name': 'Body Temperature'}
            temp_critical_low = 95.0
            temp_critical_high = 102.2
        else:  # celsius (default)
            temp_range = {'min': 36.1, 'max': 37.2, 'unit': '°C', 'name': 'Body Temperature'}
            temp_critical_low = 35.0
            temp_critical_high = 39.0
        
        print(f"🌡️ Using temperature range: {temp_range['min']}-{temp_range['max']} {temp_range['unit']}")
        
        # Define comprehensive normal ranges
        normal_ranges = {
            'temperature': temp_range,
            'pulse_rate': {'min': 60, 'max': 100, 'unit': 'bpm', 'name': 'Pulse Rate'},
            'systolic_bp': {'min': 90, 'max': 120, 'unit': 'mmHg', 'name': 'Systolic Blood Pressure'},
            'diastolic_bp': {'min': 60, 'max': 80, 'unit': 'mmHg', 'name': 'Diastolic Blood Pressure'},
            'respiratory_rate': {'min': 12, 'max': 20, 'unit': 'breaths/min', 'name': 'Respiratory Rate'},
            'oxygen_saturation': {'min': 95, 'max': 100, 'unit': '%', 'name': 'Oxygen Saturation'},
            'blood_glucose': {'min': 70, 'max': 140, 'unit': 'mg/dL', 'name': 'Blood Glucose'},
            'bmi': {'min': 18.5, 'max': 24.9, 'unit': 'kg/m²', 'name': 'Body Mass Index'},
            'weight': {'min': 40, 'max': 200, 'unit': 'kg', 'name': 'Weight'},
            'height': {'min': 140, 'max': 220, 'unit': 'cm', 'name': 'Height'}
        }
        
        # Analyze vitals for abnormalities
        abnormal_findings = []
        critical_findings = []
        
        print("🔍 Starting comprehensive vitals analysis...")
        
        for vital_name, ranges in normal_ranges.items():
            vital_value = vitals.get(vital_name)
            print(f"   Checking {vital_name}: '{vital_value}' (range: {ranges['min']}-{ranges['max']} {ranges['unit']})")
            
            if vital_value is not None and str(vital_value).strip():
                try:
                    value = float(vital_value)
                    
                    # Check if value is outside normal range
                    if value < ranges['min'] or value > ranges['max']:
                        print(f"   ⚠️ ABNORMAL - {vital_name}: {value} {ranges['unit']} outside range {ranges['min']}-{ranges['max']}")
                        
                        # Determine severity level
                        severity = 'abnormal'
                        
                        # Define critical thresholds
                        if vital_name == 'temperature' and (value < temp_critical_low or value > temp_critical_high):
                            severity = 'critical'
                        elif vital_name == 'pulse_rate' and (value < 50 or value > 120):
                            severity = 'critical'
                        elif vital_name == 'systolic_bp' and (value < 80 or value > 160):
                            severity = 'critical'
                        elif vital_name == 'diastolic_bp' and (value < 50 or value > 100):
                            severity = 'critical'
                        elif vital_name == 'oxygen_saturation' and value < 90:
                            severity = 'critical'
                        elif vital_name == 'blood_glucose' and (value < 60 or value > 200):
                            severity = 'critical'
                        elif vital_name == 'respiratory_rate' and (value < 8 or value > 30):
                            severity = 'critical'
                        
                        finding = {
                            'parameter': vital_name,
                            'parameter_name': ranges['name'],
                            'value': value,
                            'normal_range': f"{ranges['min']}-{ranges['max']}",
                            'unit': ranges['unit'],
                            'severity': severity,
                            'deviation': 'high' if value > ranges['max'] else 'low'
                        }
                        
                        if severity == 'critical':
                            critical_findings.append(finding)
                            print(f"   🚨 CRITICAL finding added: {finding}")
                        else:
                            abnormal_findings.append(finding)
                            print(f"   ⚠️ ABNORMAL finding added: {finding}")
                    else:
                        print(f"   ✅ NORMAL - {vital_name}: {value} {ranges['unit']}")
                except (ValueError, TypeError) as e:
                    print(f"   ❌ Could not convert {vital_name} value '{vital_value}' to float: {e}")
                    continue
            else:
                print(f"   ⚪ No value provided for {vital_name}")
        
        print(f"📊 Analysis complete - {len(abnormal_findings)} abnormal, {len(critical_findings)} critical findings")
        
        # Check for additional concerning clinical information
        concerning_findings = []
        
        # ECG findings
        if vitals.get('ecg_available') == 'yes':
            ecg_findings = vitals.get('ecg_findings', '').strip()
            if ecg_findings and ecg_findings.lower() not in ['normal', 'none', 'n/a', 'na']:
                concerning_findings.append({
                    'category': 'ECG',
                    'finding': ecg_findings,
                    'severity': 'concerning'
                })
                print(f"💓 ECG concern found: {ecg_findings}")
        
        # Respiratory findings
        lung_congestion = vitals.get('lung_congestion', '').strip()
        water_in_lungs = vitals.get('water_in_lungs', '').strip()
        
        if lung_congestion and lung_congestion.lower() not in ['no', 'none', 'normal']:
            concerning_findings.append({
                'category': 'Respiratory',
                'finding': f"Lung congestion: {lung_congestion}",
                'severity': 'concerning'
            })
            print(f"🫁 Lung congestion concern: {lung_congestion}")
            
        if water_in_lungs and water_in_lungs.lower() not in ['no', 'none', 'normal']:
            concerning_findings.append({
                'category': 'Respiratory', 
                'finding': f"Fluid in lungs: {water_in_lungs}",
                'severity': 'concerning'
            })
            print(f"🫁 Lung fluid concern: {water_in_lungs}")
        
        # Combine all findings
        all_findings = critical_findings + abnormal_findings
        total_concerns = len(all_findings) + len(concerning_findings)
        
        print(f"📊 Total medical concerns to address: {total_concerns}")
        
        # If NO abnormal findings at all, return no questions
        if total_concerns == 0:
            print("✅ No abnormal findings detected - patient appears healthy")
            return jsonify({
                'success': True,
                'questions': [],
                'message': 'All vital signs appear within normal ranges. No follow-up questions needed.',
                'findings_type': 'normal'
            })
        
        # Generate AI follow-up questions for abnormal findings
        patient_name = patient_identity.get('full_name', 'Patient')
        age = patient_identity.get('calculated_age', patient_identity.get('age', 'Unknown'))
        gender = patient_identity.get('gender', 'Unknown')
        
        print(f"👤 Patient info - Name: {patient_name}, Age: {age}, Gender: {gender}")
        
        # Build findings summary for AI
        findings_summary = []
        
        # Add vital sign abnormalities
        for finding in all_findings:
            deviation_text = "ELEVATED" if finding['deviation'] == 'high' else "LOW"
            findings_summary.append(
                f"{finding['parameter_name']}: {finding['value']} {finding['unit']} "
                f"({deviation_text} - Normal: {finding['normal_range']} {finding['unit']}) "
                f"[{finding['severity'].upper()}]"
            )
        
        # Add clinical concerns
        for concern in concerning_findings:
            findings_summary.append(f"{concern['category']}: {concern['finding']} [{concern['severity'].upper()}]")
        
        if not findings_summary:
            print("ℹ️ No findings to generate questions for")
            return jsonify({
                'success': True,
                'questions': [],
                'message': 'No abnormal findings detected.',
                'findings_type': 'normal'
            })
        
        findings_text = "\n".join([f"• {finding}" for finding in findings_summary])
        print(f"📝 Findings for AI analysis:\n{findings_text}")
        
        # Create AI prompt
        prompt = f"""
You are an experienced physician reviewing abnormal vital signs for a {age}-year-old {gender} patient named {patient_name}.

CRITICAL/ABNORMAL FINDINGS DETECTED:
{findings_text}

MEDICAL TASK: Generate specific follow-up questions that:
1. DIRECTLY REFERENCE the abnormal values found (cite the actual numbers)
2. Ask about symptoms related to these specific abnormalities
3. Investigate duration and onset of these conditions
4. Explore potential causes for each abnormal reading
5. Assess severity and associated symptoms

QUESTION REQUIREMENTS:
- Each question MUST cite the specific abnormal value found
- Ask about symptoms directly related to that abnormality
- Use medical terminology but ensure patient understanding
- Focus ONLY on the abnormal findings listed above
- NO generic health questions

RESPONSE: Return JSON array with this exact structure:
[
  {{
    "abnormal_finding": "Oxygen Saturation: 85% (Normal: 95-100%)",
    "question": "Your oxygen saturation is 85%, which is below the normal range of 95-100%. Are you experiencing shortness of breath, chest tightness, or difficulty breathing?",
    "priority": "critical",
    "medical_concern": "hypoxemia"
  }}
]

Generate questions for ALL abnormal findings listed above:
"""
        
        print(f"🤖 Sending prompt to AI (length: {len(prompt)} chars)")
        
        try:
            response = openai_client.chat.completions.create(
                model="gpt-4o",
                messages=[
                    {
                        "role": "system", 
                        "content": "You are an experienced physician generating targeted follow-up questions for abnormal medical findings. Always respond with valid JSON array format."
                    },
                    {"role": "user", "content": prompt}
                ],
                max_tokens=1200,
                temperature=0.2
            )
            
            questions_text = response.choices[0].message.content.strip()
            print(f"🤖 Raw AI response: {questions_text[:300]}...")
            
            # Clean JSON response
            if questions_text.startswith('```json'):
                questions_text = questions_text[7:]
            if questions_text.endswith('```'):
                questions_text = questions_text[:-3]
            questions_text = questions_text.strip()
            
            # Parse AI-generated questions
            try:
                ai_questions = json.loads(questions_text)
                print(f"✅ Successfully parsed {len(ai_questions)} AI questions")
                
                # Validate and limit questions
                valid_questions = []
                for q in ai_questions:
                    if isinstance(q, dict) and 'question' in q and 'abnormal_finding' in q:
                        valid_questions.append({
                            'abnormal_finding': q.get('abnormal_finding', 'Unknown finding'),
                            'question': q.get('question', ''),
                            'priority': q.get('priority', 'medium'),
                            'medical_concern': q.get('medical_concern', 'general')
                        })
                    if len(valid_questions) >= 8:
                        break
                
                print(f"✅ Final {len(valid_questions)} valid questions generated")
                
                return jsonify({
                    'success': True,
                    'questions': valid_questions,
                    'findings_count': len(all_findings),
                    'critical_count': len(critical_findings),
                    'concerning_count': len(concerning_findings),
                    'findings_type': 'critical' if critical_findings else 'abnormal'
                })
                
            except json.JSONDecodeError as e:
                print(f"❌ JSON parse error: {e}")
                
                # Generate fallback questions
                fallback_questions = []
                
                symptom_map = {
                    'temperature_high': 'fever, chills, sweating, or fatigue',
                    'temperature_low': 'chills, shivering, or feeling cold',
                    'pulse_rate_high': 'palpitations, chest racing, or anxiety',
                    'pulse_rate_low': 'dizziness, fatigue, or fainting',
                    'systolic_bp_high': 'headaches, chest pain, or vision changes',
                    'systolic_bp_low': 'dizziness, lightheadedness, or fainting',
                    'oxygen_saturation_low': 'shortness of breath, chest tightness, or difficulty breathing',
                    'blood_glucose_high': 'increased thirst, frequent urination, or blurred vision',
                    'blood_glucose_low': 'shakiness, sweating, confusion, or weakness'
                }
                
                for finding in all_findings[:4]:
                    param_name = finding['parameter_name']
                    value = finding['value']
                    unit = finding['unit']
                    normal_range = finding['normal_range']
                    deviation = "elevated" if finding['deviation'] == 'high' else "low"
                    severity = finding['severity']
                    
                    symptom_key = f"{finding['parameter']}_{deviation}"
                    symptoms = symptom_map.get(symptom_key, "any unusual symptoms")
                    
                    fallback_questions.append({
                        "abnormal_finding": f"{param_name}: {value} {unit} (Normal: {normal_range} {unit})",
                        "question": f"Your {param_name.lower()} is {value} {unit}, which is {deviation} compared to the normal range of {normal_range} {unit}. Are you experiencing any related symptoms like {symptoms}?",
                        "priority": "critical" if severity == 'critical' else "high",
                        "medical_concern": f"{deviation}_{finding['parameter']}"
                    })
                
                return jsonify({
                    'success': True,
                    'questions': fallback_questions[:8],
                    'findings_count': len(all_findings),
                    'critical_count': len(critical_findings),
                    'concerning_count': len(concerning_findings),
                    'findings_type': 'critical' if critical_findings else 'abnormal',
                    'note': 'Using fallback questions due to AI parsing error'
                })
                
        except Exception as e:
            print(f"❌ Error calling OpenAI API: {e}")
            return jsonify({
                'success': False, 
                'error': f'Failed to generate AI questions: {str(e)}',
                'findings_count': len(all_findings)
            })
            
    except Exception as e:
        print(f"❌ Error generating follow-up questions: {str(e)}")
        import traceback
        traceback.print_exc()
        return jsonify({'success': False, 'error': f'Failed to generate questions: {str(e)}'})

@app.route('/analyze_medical_document', methods=['POST'])
def analyze_medical_document():
    """Analyze uploaded medical documents using AI"""
    try:
        if 'file' not in request.files:
            return jsonify({'success': False, 'error': 'No file uploaded'})
        
        file = request.files['file']
        doc_type = request.form.get('type', 'unknown')
        
        if file.filename == '':
            return jsonify({'success': False, 'error': 'No file selected'})
        
        # In a real implementation, you would:
        # 1. Save the file securely
        # 2. Use OCR to extract text from images/PDFs
        # 3. Use AI to analyze the extracted text
        # 4. Return structured information
        
        # For now, return a mock analysis
        mock_analysis = {
            'lab': 'Blood glucose: 140 mg/dL (slightly elevated)\nHemoglobin: 12.5 g/dL (normal)\nChol: 220 mg/dL (borderline high)',
            'image': 'X-ray shows clear lung fields with no signs of infection or abnormalities. Heart size appears normal.',
            'signal': 'ECG shows normal sinus rhythm with heart rate of 72 bpm. No signs of arrhythmia or ischemia detected.'
        }
        
        analysis = mock_analysis.get(doc_type, 'Document uploaded successfully. Analysis pending.')
        
        return jsonify({
            'success': True,
            'extracted_info': analysis,
            'filename': file.filename
        })
        
    except Exception as e:
        print(f"Error analyzing medical document: {str(e)}")
        return jsonify({'success': False, 'error': f'Failed to analyze document: {str(e)}'})

# Step 4 has been re-implemented

@app.route('/step4_old')
def step4_old():
    """Old step 4 redirect - redirect to new step4"""
    return redirect('/step4')

# Enhanced Step 3 Routes
@app.route('/get_patient_summary', methods=['GET'])
def get_patient_summary():
    """Get patient summary from previous steps"""
    if not validate_session_step(3):
        return jsonify({'success': False, 'error': 'Please complete previous steps'})
    
    patient_data = session['patient_data']
    registration = patient_data.get('registration', {})
    
    # Extract patient name from multiple possible fields
    patient_name = (registration.get('full_name') or 
                   registration.get('name') or 
                   registration.get('patient_name') or 
                   'Not provided')
    
    # Extract contact information
    phone = registration.get('phone') or registration.get('phone_number') or ''
    email = registration.get('email') or ''
    patient_contact = f"{phone} {email}".strip() or 'Not provided'
    
    # Check if emergency contact already set
    emergency_contact = registration.get('emergency_contact') or 'Not set'
    
    return jsonify({
        'success': True,
        'patient_name': patient_name,
        'patient_contact': patient_contact,
        'emergency_contact': emergency_contact
    })

def create_fallback_analysis(content, category):
    """Create a fallback analysis structure when JSON parsing fails"""
    print(f"DEBUG: Creating fallback analysis for category: {category}")
    
    # Extract useful information from the text response
    lines = content.split('\n')
    summary_text = []
    findings = []
    recommendations = []
    
    current_section = None
    for line in lines:
        line = line.strip()
        if not line:
            continue
            
        # Detect section headers
        if any(keyword in line.lower() for keyword in ['summary', 'interpretation', 'conclusion']):
            current_section = 'summary'
        elif any(keyword in line.lower() for keyword in ['finding', 'observation', 'result']):
            current_section = 'findings'
        elif any(keyword in line.lower() for keyword in ['recommend', 'suggest', 'follow']):
            current_section = 'recommendations'
        elif line.startswith('•') or line.startswith('-') or line.startswith('*'):
            # Bullet point - add to current section
            clean_line = line.lstrip('•-* ').strip()
            if current_section == 'findings':
                findings.append(clean_line)
            elif current_section == 'recommendations':
                recommendations.append(clean_line)
            else:
                summary_text.append(clean_line)
        elif line and not line.startswith('{') and not line.startswith('}'):
            # Regular text line
            if current_section == 'summary':
                summary_text.append(line)
            elif current_section == 'findings':
                findings.append(line)
            elif current_section == 'recommendations':
                recommendations.append(line)
            else:
                summary_text.append(line)
    
    # Create structured response
    fallback_analysis = {
        "summary": ' '.join(summary_text) if summary_text else "AI analysis completed successfully.",
        "key_findings": findings if findings else ["Analysis results available in summary"],
        "abnormal_values": [],  # Will be populated if specific patterns found
        "recommendations": recommendations if recommendations else ["Consult with healthcare provider for detailed interpretation"],
        "follow_up": "Please review with your healthcare provider for clinical correlation",
        "confidence": "Medium"
    }
    
    # Look for abnormal values or concerning findings
    abnormal_patterns = ['abnormal', 'elevated', 'decreased', 'high', 'low', 'concerning', 'pathologic']
    for line in lines:
        if any(pattern in line.lower() for pattern in abnormal_patterns):
            fallback_analysis["abnormal_values"].append(line.strip())
    
    print(f"DEBUG: Fallback analysis created: {fallback_analysis}")
    return fallback_analysis

@app.route('/analyze_medical_report', methods=['POST'])
def analyze_medical_report():
    """Analyze uploaded medical reports using AI"""
    # Remove session validation for medical report analysis
    print("DEBUG: Medical report analysis requested")
    
    try:
        # Handle both FormData and JSON formats
        if request.content_type and 'multipart/form-data' in request.content_type:
            print("DEBUG: Processing FormData upload")
            # Handle FormData upload (from our new JavaScript)
            uploaded_file = request.files.get('file')
            report_type = request.form.get('report_type', '')
            
            print(f"DEBUG: Uploaded file: {uploaded_file}")
            print(f"DEBUG: Report type: {report_type}")
            
            if not uploaded_file:
                print("ERROR: No file uploaded")
                return jsonify({'success': False, 'error': 'No file uploaded'})
            
            # Read and encode file data
            file_content = uploaded_file.read()
            file_data = base64.b64encode(file_content).decode('utf-8')
            file_name = uploaded_file.filename
            file_type = uploaded_file.content_type or 'image/jpeg'
            
            print(f"DEBUG: File name: {file_name}")
            print(f"DEBUG: File type: {file_type}")
            print(f"DEBUG: File data length: {len(file_data)}")
            
            # Determine category from report_type with comprehensive mapping
            if report_type in ['lab', 'laboratory']:
                category = 'laboratory'
            elif report_type in ['image', 'medical_image', 'medical_images']:
                category = 'medical_image'
            elif report_type in ['pathology', 'pathology_report']:
                category = 'pathology'
            elif report_type in ['signaling', 'signal', 'signaling_report', 'ecg', 'eeg']:
                category = 'signal'
            else:
                # Fallback mapping
                category = report_type
                print(f"WARNING: Unknown report_type '{report_type}', using as category")
                
            print(f"DEBUG: Mapped category: {category} from report_type: {report_type}")
                
        else:
            print("DEBUG: Processing JSON upload")
            # Handle JSON format (existing functionality)
            data = request.get_json()
            file_data = data.get('file_data')
            file_name = data.get('file_name')
            file_type = data.get('file_type')
            category = data.get('category')  # laboratory, medical_image, signal, pathology
            report_type = data.get('report_type', '')
        
        if not file_data:
            return jsonify({'success': False, 'error': 'No file data provided'})
        
        # Create specialized prompt based on category
        if category in ['laboratory', 'lab']:
            prompt = f"""
            You are an educational AI assistant helping to describe what is visible in this laboratory test report image for learning purposes. This is NOT for diagnostic purposes but for educational observation and description.

            LAB REPORT IMAGE: {file_name}
            
            Please describe what you can observe in this laboratory report for educational purposes:
            1. Types of laboratory tests visible in the report
            2. Test values and measurements shown
            3. Reference ranges provided (if visible)
            4. Units of measurement used
            5. Notable patterns in the test results
            6. Educational observations about lab values
            7. General formatting and structure of the report
            8. Quality and readability of the document
            
            Please provide educational observations in JSON format for learning purposes only. This is NOT a medical diagnosis.
            
            IMPORTANT: Respond ONLY with valid JSON in this exact format:

            {{
                "summary": "Educational description of what is visible in the laboratory report",
                "key_findings": ["Observable test names, values, and patterns in the report"],
                "abnormal_values": ["Notable test values or patterns observed for educational reference"],
                "recommendations": ["Educational suggestions for understanding lab reports"],
                "follow_up": "Recommendation to consult healthcare providers for medical interpretation",
                "confidence": "High/Medium/Low"
            }}
            """
        elif category in ['medical_image', 'image']:
            prompt = f"""
            You are an educational AI assistant helping to describe what is visible in this medical imaging file for learning purposes. This is NOT for diagnostic purposes but for educational observation and description.

            IMAGE FILE: {file_name}
            IMAGE TYPE: {report_type}
            
            Please describe what you can observe in this medical image for educational purposes:
            1. Type of imaging study (X-ray, CT, MRI, ultrasound, etc.)
            2. Anatomical structures that are visible
            3. Image orientation and technical quality
            4. Observable features and structures
            5. Any notable visual characteristics
            6. Educational observations about the image
            7. General anatomical landmarks visible
            8. Image contrast and clarity assessment
            
            Please provide educational observations in JSON format for learning purposes only. This is NOT a medical diagnosis.
            
            IMPORTANT: Respond ONLY with valid JSON in this exact format:

            {{
                "summary": "Educational description of what is visible in the medical image",
                "key_findings": ["Observable anatomical structures and features in the image"],
                "abnormal_values": ["Notable visual characteristics or observations"],
                "recommendations": ["Educational suggestions for further learning"],
                "follow_up": "Recommendation to consult healthcare professionals for medical interpretation",
                "confidence": "High/Medium/Low"
            }}
            """
        elif category == 'pathology':
            prompt = f"""
            You are an educational AI assistant helping to describe what is visible in this pathology/microscopic image for learning purposes. This is NOT for diagnostic purposes but for educational observation and description.

            PATHOLOGY IMAGE: {file_name}
            
            Please describe what you can observe in this pathology image for educational purposes:
            1. Type of tissue or specimen visible
            2. Staining pattern and colors observed
            3. Cellular structures and organization
            4. Tissue architecture and patterns
            5. Notable visual characteristics
            6. Educational observations about cellular features
            7. General morphological observations
            8. Image quality and magnification assessment
            
            Please provide educational observations in JSON format for learning purposes only. This is NOT a medical diagnosis.
            
            IMPORTANT: Respond ONLY with valid JSON in this exact format:

            {{
                "summary": "Educational description of what is visible in the pathology image",
                "key_findings": ["Observable cellular structures and tissue features"],
                "abnormal_values": ["Notable visual characteristics or morphological observations"],
                "recommendations": ["Educational suggestions for further learning about tissue analysis"],
                "follow_up": "Recommendation to consult pathologists for medical interpretation",
                "confidence": "High/Medium/Low"
            }}
            """
        elif category in ['signal', 'signaling']:
            prompt = f"""
            You are an educational AI assistant helping to describe what is visible in this biomedical signal trace image for learning purposes. This is NOT for diagnostic purposes but for educational observation and description.

            SIGNAL IMAGE: {file_name}
            SIGNAL TYPE: {report_type}
            
            Please describe what you can observe in this signal trace image for educational purposes:
            1. Type of biomedical signal trace (ECG, EEG, EMG, etc.)
            2. Waveform patterns and characteristics visible
            3. Time scale and amplitude measurements
            4. Lead configuration or electrode placement
            5. Signal quality and clarity
            6. Notable wave patterns or rhythms
            7. Educational observations about the trace
            8. Technical aspects of the recording
            
            Please provide educational observations in JSON format for learning purposes only. This is NOT a medical diagnosis.
            
            IMPORTANT: Respond ONLY with valid JSON in this exact format:

            {{
                "summary": "Educational description of what is visible in the biomedical signal trace",
                "key_findings": ["Observable signal patterns and waveform characteristics"],
                "abnormal_values": ["Notable signal features or pattern observations"],
                "recommendations": ["Educational suggestions for further learning about signal analysis"],
                "follow_up": "Recommendation to consult medical professionals for clinical interpretation",
                "confidence": "High/Medium/Low"
            }}
            """
        else:
            return jsonify({'success': False, 'error': 'Invalid report category'})
        
        # Call OpenAI API for analysis
        response = openai_client.chat.completions.create(
            model="gpt-4o",  # Best model for image analysis
            messages=[
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": prompt},
                        {
                            "type": "image_url",
                            "image_url": {
                                "url": f"data:{file_type};base64,{file_data}",
                                "detail": "high"  # Use high detail for better analysis
                            }
                        }
                    ]
                }
            ],
            max_tokens=2000,  # Increased for more detailed analysis
            temperature=0.1   # Lower temperature for more consistent medical analysis
        )
        
        content = response.choices[0].message.content.strip()
        print(f"DEBUG: OpenAI Response for {file_name} (category: {category}, report_type: {report_type})")
        print(f"DEBUG: Raw response length: {len(content)} characters")
        print(f"DEBUG: Raw response preview: {content[:200]}...")
        
        # Check if content is empty
        if not content:
            print("ERROR: Empty response from OpenAI API")
            return jsonify({'success': False, 'error': 'Empty response from AI analysis'})
        
        # More robust JSON parsing
        analysis = None
        
        # First, try to parse as direct JSON
        try:
            analysis = json.loads(content)
            print("DEBUG: Successfully parsed direct JSON")
        except json.JSONDecodeError:
            print("DEBUG: Direct JSON parsing failed, trying markdown cleanup")
            
            # Remove markdown code blocks
            cleaned_content = content
            if content.startswith('```json'):
                cleaned_content = content[7:]
                if cleaned_content.endswith('```'):
                    cleaned_content = cleaned_content[:-3]
            elif content.startswith('```'):
                cleaned_content = content[3:]
                if cleaned_content.endswith('```'):
                    cleaned_content = cleaned_content[:-3]
            
            cleaned_content = cleaned_content.strip()
            
            try:
                analysis = json.loads(cleaned_content)
                print("DEBUG: Successfully parsed cleaned JSON")
            except json.JSONDecodeError as e:
                print(f"ERROR: JSON parsing failed after cleanup: {str(e)}")
                print(f"DEBUG: Cleaned content: {cleaned_content}")
                
                # Try to extract JSON from mixed content using regex
                import re
                json_match = re.search(r'\{[^{}]*(?:\{[^{}]*\}[^{}]*)*\}', cleaned_content, re.DOTALL)
                if json_match:
                    try:
                        analysis = json.loads(json_match.group())
                        print("DEBUG: Successfully extracted JSON using regex")
                    except json.JSONDecodeError:
                        print("ERROR: Regex-extracted JSON is still invalid")
                        # Create fallback analysis from the text response
                        analysis = create_fallback_analysis(content, category)
                else:
                    print("ERROR: No JSON pattern found in response")
                    # Create fallback analysis from the text response
                    analysis = create_fallback_analysis(content, category)
        
        if not analysis:
            return jsonify({'success': False, 'error': 'Failed to parse AI response'})
        
        print(f"DEBUG: Final analysis object: {analysis}")
        
        # Ensure patient_data exists in session
        if 'patient_data' not in session:
            session['patient_data'] = {}
            print("DEBUG: Initialized empty patient_data in session")
        
        # Store analysis in session
        if 'medical_reports_analysis' not in session['patient_data']:
            session['patient_data']['medical_reports_analysis'] = []
            print("DEBUG: Initialized medical_reports_analysis list")
        
        session['patient_data']['medical_reports_analysis'].append({
            'file_name': file_name,
            'category': category,
            'report_type': report_type,
            'analysis': analysis,
            'analyzed_at': datetime.now().isoformat()
        })
        session.modified = True
        
        return jsonify({
            'success': True,
            'insights': analysis
        })
        
    except Exception as e:
        print(f"ERROR: Exception in analyze_medical_report: {str(e)}")
        import traceback
        traceback.print_exc()
        return jsonify({'success': False, 'error': f'Analysis failed: {str(e)}'})

# API endpoints for patient data management

# API endpoints for patient data management
@app.route('/api/get_patient_data', methods=['GET'])
def api_get_patient_data():
    """API endpoint to get patient data from file storage"""
    try:
        patient_data = load_patient_data()
        if not patient_data:
            return jsonify({'success': False, 'error': 'No patient data found'})
        
        # Extract relevant data for frontend
        response_data = {
            'success': True,
            'patient_name': '',
            'phone': '',
            'email': '',
            'hospital_selection': ''
        }
        
        # Get patient name from registration data
        if 'registration' in patient_data:
            reg_data = patient_data['registration']
            first_name = reg_data.get('first_name', '')
            last_name = reg_data.get('last_name', '')
            response_data['patient_name'] = f"{first_name} {last_name}".strip()
            response_data['phone'] = reg_data.get('phone', '')
            response_data['email'] = reg_data.get('email', '')
            response_data['hospital_selection'] = reg_data.get('hospital_selection', '')
        
        return jsonify(response_data)
        
    except Exception as e:
        print(f"Error in api_get_patient_data: {str(e)}")
        return jsonify({'success': False, 'error': f'Failed to load patient data: {str(e)}'})

@app.route('/api/save_patient_data', methods=['POST'])
def api_save_patient_data():
    """API endpoint to save patient data to file storage"""
    try:
        request_data = request.get_json()
        if not request_data:
            return jsonify({'success': False, 'error': 'No data provided'})
        
        step = request_data.get('step')
        data = request_data.get('data')
        
        if not step or not data:
            return jsonify({'success': False, 'error': 'Missing step or data'})
        
        # Load existing patient data
        patient_data = load_patient_data()
        if not patient_data:
            patient_data = {'created_at': datetime.now().isoformat()}
        
        # Step 4 functionality has been removed
        if step == 'step4':
            return jsonify({'success': False, 'error': 'Step 4 has been removed from this application'})
        
        # Save to file
        if save_patient_data(patient_data):
            print(f"Patient data saved successfully for {step}")
            
            # Update data timestamp (only if not step4)
            if step != 'step4':
                update_data_timestamp(int(step.replace('step', '')))
            
            # Update session minimally (skip for step4)
            if step != 'step4' and 'patient_data' not in session:
                session['patient_data'] = {}
                session['patient_data']['step_completed'] = int(step.replace('step', ''))
                session.modified = True
            
            return jsonify({'success': True, 'message': f'Data saved successfully for {step}'})
        else:
            return jsonify({'success': False, 'error': 'Failed to save data to file'})
            
    except Exception as e:
        print(f"Error in api_save_patient_data: {str(e)}")
        return jsonify({'success': False, 'error': f'Failed to save data: {str(e)}'})

# Main application code continues here
if __name__ == '__main__':
    api_key = os.getenv('OPENAI_API_KEY')
    print(f"OpenAI API Key loaded: {'Yes' if api_key else 'No'}")
    if api_key:
        print(f"API Key starts with: {api_key[:10]}...")
    app.run(host='0.0.0.0', port=5006, debug=True)

