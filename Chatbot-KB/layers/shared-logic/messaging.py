import json
import urllib.request
import urllib.error
import boto3
from botocore.exceptions import ClientError
from config import logger, EVOLUTION_API_URL, EVOLUTION_API_KEY, EVOLUTION_INSTANCE_NAME

def send_message(to_number, message_body):
    """Sends a text message to a WhatsApp user via the Evolution API.
    
    Args:
        to_number (str): The recipient's phone number or JID.
        message_body (str): The text content of the message.
    """
    if not EVOLUTION_API_URL or not EVOLUTION_API_KEY:
        logger.error("Evolution API Config missing.")
        return
    
    if not EVOLUTION_INSTANCE_NAME:
        logger.error("Evolution Instance Name missing.")
        return

    # Sanitize the number by removing common prefixes and characters
    clean_number = to_number.replace('whatsapp:', '').replace('+', '').strip()
    
    # Build the Evolution API URL
    url = f"{EVOLUTION_API_URL}/message/sendText/{EVOLUTION_INSTANCE_NAME}"
    headers = {"apikey": EVOLUTION_API_KEY, "Content-Type": "application/json"}
    payload = {"number": clean_number, "text": message_body}
    
    logger.info(f"Sending Evolution message to {clean_number} via instance {EVOLUTION_INSTANCE_NAME}")
    
    try:
        data = json.dumps(payload).encode('utf-8')
        req = urllib.request.Request(url, data=data, headers=headers, method='POST')
        with urllib.request.urlopen(req) as response:
            response_body = response.read().decode('utf-8')
            logger.info(f"Evolution message sent successfully: Status={response.status}, Response={response_body}")
    except urllib.error.HTTPError as e:
        error_body = e.read().decode('utf-8') if e.fp else 'No error body'
        logger.error(f"Evolution HTTP Error: Status={e.code}, Reason={e.reason}, Body={error_body}")
    except Exception as e:
        logger.error(f"Evolution Send Error: {e}", exc_info=True)