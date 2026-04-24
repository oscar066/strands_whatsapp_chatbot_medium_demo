import time
import json
import boto3
from botocore.exceptions import ClientError
from datetime import datetime
from config import (
    logger, 
    CONVERSATION_TABLE_NAME, 
    PROCESSED_MESSAGES_TABLE_NAME
)

# Initialize DynamoDB resources
dynamodb = boto3.resource('dynamodb')

conversation_table = None
if CONVERSATION_TABLE_NAME:
    conversation_table = dynamodb.Table(CONVERSATION_TABLE_NAME)

processed_messages_table = None
if PROCESSED_MESSAGES_TABLE_NAME:
    processed_messages_table = dynamodb.Table(PROCESSED_MESSAGES_TABLE_NAME)

# CONVERSATION HISTORY FUNCTIONS 
def get_conversation_history(user_id, limit=6):
    """
    Retrieves the last N messages from the conversation history.
    Returns a list of dicts: [{'role': 'user', 'message': '...'}, ...]
    """
    if not conversation_table:
        return []
        
    try:
        # We store the whole history in one item under the 'history' attribute
        response = conversation_table.get_item(Key={'user_id': user_id})
        item = response.get('Item', {})
        history = item.get('history', [])
        
        # Return the last N items (slicing from the end)
        return history[-limit:] if limit else history
    except ClientError as e:
        logger.error(f"Error getting conversation history for {user_id}: {e}")
        return []

def update_conversation_history(user_id, message, role):
    """
    Appends a new message to the user's conversation history.
    """
    if not conversation_table:
        return

    timestamp = datetime.now().isoformat()
    
    new_message = {
        'role': role,
        'message': message,
        'timestamp': timestamp
    }
    
    try:
        # Use list_append to add to the existing history list
        # if_not_exists creates a new list if the user doesn't exist yet
        conversation_table.update_item(
            Key={'user_id': user_id},
            UpdateExpression="SET #hist = list_append(if_not_exists(#hist, :empty_list), :msg)",
            ExpressionAttributeNames={"#hist": "history"},
            ExpressionAttributeValues={
                ":msg": [new_message], 
                ":empty_list": []
            }
        )
    except ClientError as e:
        logger.error(f"Error updating history for {user_id}: {e}")

# IDEMPOTENCY FUNCTIONS 
def has_message_been_processed(message_sid):
    """
    Checks if a Twilio Message SID exists in the processed table.
    Used to prevent the bot from replying twice to the same webhook.
    """
    if not processed_messages_table: 
        return False
    
    try:
        response = processed_messages_table.get_item(Key={'message_sid': message_sid})
        return 'Item' in response
    except ClientError as e:
        logger.error(f"Error checking message SID {message_sid}: {e}")
        return False

def mark_message_as_processed(message_sid):
    """
    Marks a message SID as processed with a 24-hour TTL (Time To Live).
    """
    if not processed_messages_table: 
        return
    
    try:
        # TTL = Current Time + 24 hours (in seconds)
        ttl_timestamp = int(time.time()) + 86400 
        
        processed_messages_table.put_item(
            Item={
                'message_sid': message_sid,
                'processed_at': datetime.now().isoformat(),
                'ttl': ttl_timestamp
            }
        )
    except ClientError as e:
        logger.error(f"Error marking message SID {message_sid}: {e}")