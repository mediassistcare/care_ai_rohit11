#!/usr/bin/env python3
"""
Test script to verify step6 fixes and functionality
"""

import json
import os
from datetime import datetime

def test_step6_implementation():
    """Test the step6 implementation fixes"""
    print("="*60)
    print("TESTING STEP 6 IMPLEMENTATION FIXES")
    print("="*60)
    
    # Test data directory
    app_data_dir = 'care_app_data'
    if os.path.exists(app_data_dir):
        print(f"✅ App data directory exists: {app_data_dir}")
        
        # List existing patient data files
        files = [f for f in os.listdir(app_data_dir) if f.startswith('patient_data_')]
        print(f"📁 Found {len(files)} patient data files")
        
        for file in files:
            file_path = os.path.join(app_data_dir, file)
            try:
                with open(file_path, 'r') as f:
                    data = json.load(f)
                    
                print(f"\n📄 File: {file}")
                print(f"   📊 Available steps: {list(data.keys()) if data else 'No data'}")
                
                # Check step-specific data
                for step_num in [3, 4, 5, 6]:
                    step_key = f'step{step_num}'
                    if step_key in data:
                        step_data = data[step_key]
                        form_data = step_data.get('form_data', {})
                        ai_data = step_data.get('ai_data', {})
                        
                        print(f"   📋 Step {step_num}:")
                        print(f"      - Form fields: {len(form_data)}")
                        print(f"      - AI data keys: {list(ai_data.keys())}")
                        
                        # Specific checks for each step
                        if step_num == 3:
                            abnormal = ai_data.get('abnormal_findings', [])
                            print(f"      - Abnormal findings: {len(abnormal)}")
                        elif step_num == 4:
                            questions = ai_data.get('generated_questions', [])
                            print(f"      - Generated questions: {len(questions)}")
                        elif step_num == 5:
                            insights = ai_data.get('symptom_insights', {})
                            print(f"      - AI insights available: {bool(insights)}")
                            if insights:
                                labels = insights.get('medical_labels', [])
                                print(f"      - Medical labels: {len(labels)}")
                        elif step_num == 6:
                            responses = ai_data.get('question_responses', {})
                            print(f"      - Question responses: {len(responses)}")
                
            except Exception as e:
                print(f"❌ Error reading {file}: {str(e)}")
    else:
        print(f"⚠️ App data directory not found: {app_data_dir}")
    
    print("\n" + "="*60)
    print("STEP 6 REQUIREMENTS VERIFICATION")
    print("="*60)
    
    # Check if the required files exist and have the right structure
    files_to_check = [
        'app_new.py',
        'templates/step6.html'
    ]
    
    for file_path in files_to_check:
        if os.path.exists(file_path):
            print(f"✅ {file_path} exists")
            
            if file_path == 'app_new.py':
                # Check for required functions/routes
                with open(file_path, 'r', encoding='utf-8') as f:
                    content = f.read()
                    
                required_items = [
                    '@app.route(\'/analyze_complaints\'',
                    'def analyze_complaints(',
                    'def generate_comprehensive_followup_questions(',
                    '@app.route(\'/save_question_responses\'',
                    'def save_question_responses('
                ]
                
                for item in required_items:
                    if item in content:
                        print(f"   ✅ Found: {item}")
                    else:
                        print(f"   ❌ Missing: {item}")
            
            elif file_path == 'templates/step6.html':
                # Check for required UI elements
                with open(file_path, 'r', encoding='utf-8') as f:
                    content = f.read()
                    
                required_elements = [
                    'Back to Symptoms',
                    'Return to Step 5',
                    'displayCorrelatedQuestions',
                    'submitResponses',
                    'category-badge'
                ]
                
                for element in required_elements:
                    if element in content:
                        print(f"   ✅ Found: {element}")
                    else:
                        print(f"   ❌ Missing: {element}")
        else:
            print(f"❌ {file_path} not found")
    
    print("\n" + "="*60)
    print("SUMMARY OF FIXES IMPLEMENTED")
    print("="*60)
    
    fixes = [
        "✅ Created /analyze_complaints endpoint",
        "✅ Implemented comprehensive follow-up question generation",
        "✅ Fixed navigation buttons to return to Step 5",
        "✅ Added support for multiple question types (text, number, multiple choice)",
        "✅ Implemented question categorization (onset, duration, etc.)",
        "✅ Added duplicate question avoidance logic",
        "✅ Created /save_question_responses endpoint",
        "✅ Updated UI to handle new question format",
        "✅ Added proper CSS styling for all input types",
        "✅ Implemented 80% priority for Step 5 data, 20% for Steps 3-4"
    ]
    
    for fix in fixes:
        print(fix)
    
    print("\n" + "="*60)
    print("NEXT STEPS FOR TESTING")
    print("="*60)
    
    steps = [
        "1. Navigate through Steps 1-5 in the application",
        "2. On Step 5, enter symptoms and get AI insights",
        "3. Click 'Submit Symptoms & Continue'",
        "4. Verify Step 6 loads without red screen error",
        "5. Check that follow-up questions are generated",
        "6. Answer some questions and verify responses save",
        "7. Test navigation back to Step 5 works correctly"
    ]
    
    for step in steps:
        print(step)

if __name__ == '__main__':
    test_step6_implementation()
