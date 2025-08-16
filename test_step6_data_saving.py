#!/usr/bin/env python3
"""
Test script to verify step 6 Q&A data saving functionality
"""

import json
import os
from datetime import datetime

def test_step6_data_saving():
    """Test the step 6 data saving implementation"""
    print("="*60)
    print("TESTING STEP 6 Q&A DATA SAVING")
    print("="*60)
    
    # Check if patient data files exist
    app_data_dir = 'care_app_data'
    if not os.path.exists(app_data_dir):
        print(f"❌ No patient data directory found: {app_data_dir}")
        return
    
    files = [f for f in os.listdir(app_data_dir) if f.startswith('patient_data_')]
    if not files:
        print("ℹ️ No patient data files found yet - test by going through the application flow")
        return
    
    print(f"📁 Found {len(files)} patient data files")
    
    for file in files:
        file_path = os.path.join(app_data_dir, file)
        try:
            with open(file_path, 'r') as f:
                data = json.load(f)
            
            print(f"\n📄 Analyzing file: {file}")
            
            # Check if step6 data exists
            if 'step6' in data:
                step6_data = data['step6']
                form_data = step6_data.get('form_data', {})
                ai_data = step6_data.get('ai_data', {})
                
                print(f"✅ Step 6 data found")
                print(f"   📋 Form data keys: {list(form_data.keys())}")
                print(f"   🤖 AI data keys: {list(ai_data.keys())}")
                
                # Check for Q&A data
                if 'organized_qa_pairs' in ai_data:
                    qa_pairs = ai_data['organized_qa_pairs']
                    print(f"   ✅ Found {len(qa_pairs)} organized Q&A pairs")
                    
                    # Show sample Q&A pair
                    if qa_pairs:
                        sample = qa_pairs[0]
                        print(f"   📝 Sample Q&A:")
                        print(f"      Q: {sample.get('question_text', '')[:50]}...")
                        print(f"      A: {sample.get('answer', '')}")
                        print(f"      Category: {sample.get('question_category', '')}")
                
                if 'question_responses' in ai_data:
                    responses = ai_data['question_responses']
                    print(f"   ✅ Found {len(responses)} raw question responses")
                
                if 'original_questions' in ai_data:
                    questions = ai_data['original_questions']
                    print(f"   ✅ Found {len(questions)} original questions")
                
                # Check completion data
                completion_data = {
                    'total_generated': ai_data.get('total_questions_generated', 0),
                    'total_answered': ai_data.get('total_questions_answered', 0),
                    'completion_rate': ai_data.get('completion_rate', 0),
                    'completed_at': ai_data.get('completed_at', 'N/A')
                }
                
                print(f"   📊 Completion stats:")
                for key, value in completion_data.items():
                    print(f"      {key}: {value}")
                
            else:
                print(f"⚠️ No step 6 data found in {file}")
        
        except Exception as e:
            print(f"❌ Error reading {file}: {str(e)}")
    
    print("\n" + "="*60)
    print("EXPECTED DATA STRUCTURE")
    print("="*60)
    
    expected_structure = {
        "step6": {
            "form_data": {
                "question_responses_completed": True,
                "questions_answered": "number",
                "questions_generated": "number"
            },
            "ai_data": {
                "question_responses": {"0": {"question": "...", "answer_value": "..."}},
                "original_questions": [{"question": "...", "category": "...", "type": "...", "options": [...]}],
                "organized_qa_pairs": [{"question_index": 0, "question_text": "...", "answer": "..."}],
                "total_questions_generated": "number",
                "total_questions_answered": "number", 
                "completion_rate": "decimal",
                "completed_at": "ISO timestamp",
                "session_data": {"questions_generated_from": "..."}
            }
        }
    }
    
    print("Expected step 6 data structure:")
    print(json.dumps(expected_structure, indent=2))
    
    print("\n" + "="*60)
    print("TESTING INSTRUCTIONS")
    print("="*60)
    
    instructions = [
        "1. Navigate to the application in your browser",
        "2. Complete steps 1-5 with sample data", 
        "3. On step 6, answer the follow-up questions",
        "4. Click 'Submit Responses'",
        "5. Check that data is saved before redirecting to step 7",
        "6. Run this test script again to verify data structure",
        "7. Verify step 7 can access the saved Q&A data"
    ]
    
    for instruction in instructions:
        print(instruction)

if __name__ == '__main__':
    test_step6_data_saving()
