import json
import re
from config import logger, bedrock_runtime, GENERATION_MODEL_ID, RERANKER_MODEL_ID

def _invoke_bedrock(system_prompt, user_prompt, model_id=GENERATION_MODEL_ID, max_tokens=1024, temperature=0.0):
    """Generic function to invoke a Bedrock model."""
    try:
        body = json.dumps({
            "messages": [
                {"role": "system", "content": system_prompt}, 
                {"role": "user", "content": user_prompt}
            ],
            "max_tokens": max_tokens,
            "temperature": temperature
        })
        
        response = bedrock_runtime.invoke_model(body=body, modelId=model_id)
        result = json.loads(response['body'].read().decode('utf-8'))
        
        # Robust parsing to handle different model output structures
        raw_text = ""
        if 'choices' in result:
            raw_text = result['choices'][0]['message']['content'].strip()
        elif 'content' in result:
             raw_text = result['content'][0]['text'].strip()
             
        # Strip reasoning tags if present (common in R1 or Chain-of-thought models)
        if '</reasoning>' in raw_text:
            return raw_text.split('</reasoning>')[-1].strip()
        return raw_text
        
    except Exception as e:
        logger.error(f"Error invoking Bedrock ({model_id}): {e}")
        return None

def translate_input(user_query):
    """
    Detects language and translates to English if necessary.
    Returns dict: {'original_language': str, 'translated_text': str}
    """
    system_prompt = """You are an expert linguist. 
    1. Identify the language of the user's text.
    2. If it is NOT English, translate it into standard English.
    3. If it IS English, keep it unchanged.
    
    Your response MUST be a valid JSON object with keys:
    - "original_language": e.g., "Spanish", "English", "Hindi"
    - "translated_text": The English version.
    """
    
    # Use RERANKER_MODEL_ID (usually Haiku) for faster translation
    response_text = _invoke_bedrock(system_prompt, user_query, model_id=RERANKER_MODEL_ID, temperature=0.0)
    
    try:
        json_match = re.search(r'\{.*\}', response_text, re.DOTALL)
        if json_match:
            return json.loads(json_match.group(0))
    except Exception as e:
        logger.error(f"Error parsing translation JSON: {e}")
        
    # Fallback: Assume English
    return {"original_language": "English", "translated_text": user_query}

def translate_output(text, target_language):
    """Translates English text back to the target language."""
    if not target_language or target_language.lower() in ['english', 'unknown']:
        return text
        
    system_prompt = f"""Translate the following text into natural, fluent {target_language}.
    Maintain the professional yet friendly tone. Output ONLY the translation."""
    
    translated = _invoke_bedrock(system_prompt, text, model_id=GENERATION_MODEL_ID)
    return translated if translated else text

def contextualize_query(current_query, history_items):
    """
    Rewrites the current query to be standalone based on conversation history.
    """
    if not history_items:
        return current_query

    # Format history
    history_text = ""
    for item in history_items:
        role = "User" if item['role'] == 'user' else "Assistant"
        msg = item.get('message', '')
        history_text += f"{role}: {msg}\n"

    system_prompt = """You are a Contextualization Assistant. 
    Rewrite the 'Current User Input' into a standalone question incorporating context from 'Conversation History'.
    Rules:
    1. Replace pronouns (it, that, they) with specific nouns from history.
    2. If input is already complete/standalone, return it exactly as is.
    3. Do NOT answer the question. ONLY rewrite it.
    """
    
    user_message = f"Conversation History:\n{history_text}\n\nCurrent User Input: \"{current_query}\"\n\nRewritten Standalone Query:"

    cleaned_response = _invoke_bedrock(system_prompt, user_message, model_id=GENERATION_MODEL_ID, temperature=0.0)
    
    if not cleaned_response:
        return current_query

    logger.info(f"Original: {current_query} | Rewritten: {cleaned_response}")
    return cleaned_response