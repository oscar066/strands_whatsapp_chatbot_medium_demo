import json
from urllib.parse import parse_qs
from strands import Agent
from strands.models import BedrockModel
from config import logger, GENERATION_MODEL_ID
import tools
import llm_utils
import db_utils 
import messaging

# Single RAG Agent focused on Retrieval
bedrock_llm = BedrockModel(
    model_id=GENERATION_MODEL_ID,
    temperature=0.1,
    streaming=False
)

rag_agent = Agent(
    tools=[
        tools.search_knowledge_base 
    ],
    model=bedrock_llm,
    system_prompt="""You are a concise Knowledge Assistant for WhatsApp.
    
    INSTRUCTIONS:
    1. Answer the user's question using the 'search_knowledge_base' tool.
    2. STRICT CONSTRAINT: Your final answer MUST be 2-3 sentences maximum.
    3. Do not output lists or long paragraphs. Summarize the key facts into a brief paragraph.
    4. If the tool returns no results, simply say: "I couldn't find that information in our documents."
    """
)

def process_message(from_number, raw_user_query, message_sid):
    """
    Core logic to process a message: Translate -> Contextualize -> Agent -> Translate -> Send.
    """
    try:
        # 1. Idempotency Check (Prevent duplicate processing)
        if message_sid and db_utils.has_message_been_processed(message_sid):
            logger.warning(f"Duplicate Message ID {message_sid}")
            return

        # 2. Translation (Input)
        translation_data = llm_utils.translate_input(raw_user_query)
        english_query = translation_data.get('translated_text', raw_user_query)
        original_lang = translation_data.get('original_language', 'English')

        # 3. History & Contextualization
        # Fetch recent chat history to understand pronouns (e.g., "How much is it?")
        history = db_utils.get_conversation_history(from_number, limit=4)
        final_query = llm_utils.contextualize_query(english_query, history)
        
        # Store User Input (Save the raw original language query)
        db_utils.update_conversation_history(from_number, raw_user_query, 'user')

        # 4. Execute Agent (RAG Process)
        # The agent decides whether to search or just say hello
        agent_response_raw = rag_agent(final_query)
        
        # Clean up response (remove any reasoning tags if model includes them)
        cleaned_response = str(agent_response_raw).strip()
        if '</reasoning>' in cleaned_response:
             cleaned_response = cleaned_response.split('</reasoning>')[-1].strip()

        # 5. Translation (Output)
        final_response = llm_utils.translate_output(cleaned_response, original_lang)

        # 6. Send Response & Store
        messaging.send_message(from_number, final_response)
        db_utils.update_conversation_history(from_number, final_response, 'bot')
        
        # Mark message as processed
        if message_sid:
            db_utils.mark_message_as_processed(message_sid)

    except Exception as e:
        logger.error(f"Error in process_message: {e}", exc_info=True)

def lambda_handler(event, context):
    """AWS Lambda entry point for processing Evolution API webhooks.
    """
    logger.info(f"Received event: {json.dumps(event)}")
    
    if 'body' in event:
        logger.info("Processing HTTP Body (Evolution Flow)")
        try:
            body = json.loads(event['body'])
            event_type = body.get('event')
            data = body.get('data', {})

            if event_type != 'messages.upsert':
                return {'statusCode': 200, 'body': 'Ignored Event'}

            key = data.get('key', {})
            if key.get('fromMe', False):
                return {'statusCode': 200, 'body': 'Ignored Self'}

            # JID Selection: Normalize remote JID by preferring @s.whatsapp.net
            remote_jid = key.get('remoteJid')
            remote_jid_alt = key.get('remoteJidAlt')
            
            if remote_jid and '@lid' in remote_jid and remote_jid_alt and '@s.whatsapp.net' in remote_jid_alt:
                remote_jid = remote_jid_alt
            else:
                remote_jid = remote_jid or remote_jid_alt
            
            message_content = data.get('message', {})
            
            # Extract message text from various possible Baileys/Evolution structures
            raw_user_query = ""
            if 'conversation' in message_content:
                raw_user_query = message_content['conversation']
            elif 'extendedTextMessage' in message_content:
                raw_user_query = message_content['extendedTextMessage'].get('text', '')
            
            if not remote_jid or not raw_user_query:
                return {'statusCode': 200, 'body': 'No Data'}

            from_number = remote_jid.split('@')[0]
            message_sid = key.get('id')

            # Process Message
            process_message(from_number, raw_user_query, message_sid)

        except Exception as e:
            logger.error(f"Error processing Evolution webhook: {e}", exc_info=True)
        
        return {'statusCode': 200, 'body': 'Evolution Processed'}
    
    else:
        logger.warning("Unknown Event Type or Missing Body")
        return {'statusCode': 400, 'body': 'Unknown Event'}