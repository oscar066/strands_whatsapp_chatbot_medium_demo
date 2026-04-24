import os
import logging
import boto3
from botocore.config import Config
from requests_aws4auth import AWS4Auth
from opensearchpy import OpenSearch, RequestsHttpConnection

# --- Logging ---
LOG_LEVEL = os.environ.get('LOG_LEVEL', 'INFO')
logger = logging.getLogger()
logger.setLevel(LOG_LEVEL)

# --- Environment Variables ---
REGION = os.environ.get('AWS_REGION', 'eu-west-1')

# DynamoDB Tables
CONVERSATION_TABLE_NAME = os.environ.get('CONVERSATION_TABLE')
PROCESSED_MESSAGES_TABLE_NAME = os.environ.get('PROCESSED_MESSAGES_TABLE')

# OpenSearch (Vector DB)
OPENSEARCH_ENDPOINT = os.environ.get('OPENSEARCH_ENDPOINT')
OPENSEARCH_INDEX_NAME = os.environ.get('OPENSEARCH_INDEX_NAME', 'knowledge-base-index')

# Evolution API Configuration
EVOLUTION_API_URL = os.environ.get('EVOLUTION_API_URL')
EVOLUTION_API_KEY = os.environ.get('EVOLUTION_API_KEY')
EVOLUTION_INSTANCE_NAME = os.environ.get('EVOLUTION_INSTANCE_NAME')

# --- Model IDs ---
# Using standard Bedrock IDs as defaults, but overrideable via Env Vars
GENERATION_MODEL_ID = os.environ.get('GENERATION_MODEL_ID')
RERANKER_MODEL_ID = os.environ.get('RERANKER_MODEL_ID')
EMBEDDING_MODEL_ID = os.environ.get('EMBEDDING_MODEL_ID')

# --- Initialize AWS Session ---
session = boto3.Session()
credentials = session.get_credentials()

# --- Bedrock Client ---
# Optimized configuration for Agent/LLM workloads
boto_config = Config(
    connect_timeout=10, 
    read_timeout=120, # Increased for longer Chain-of-Thought responses
    retries={'max_attempts': 3}
)
bedrock_runtime = boto3.client('bedrock-runtime', config=boto_config, region_name=REGION)

# --- DynamoDB Resources ---
dynamodb = boto3.resource('dynamodb', region_name=REGION)

conversation_table = None
if CONVERSATION_TABLE_NAME:
    conversation_table = dynamodb.Table(CONVERSATION_TABLE_NAME)

processed_messages_table = None
if PROCESSED_MESSAGES_TABLE_NAME:
    processed_messages_table = dynamodb.Table(PROCESSED_MESSAGES_TABLE_NAME)

# --- OpenSearch Client ---
opensearch_client = None
try:
    if OPENSEARCH_ENDPOINT:
        clean_host = OPENSEARCH_ENDPOINT.replace("https://", "").replace("http://", "")
        service = 'es' 
        
        awsauth = AWS4Auth(
            credentials.access_key, 
            credentials.secret_key, 
            REGION, 
            service, 
            session_token=credentials.token
        )
        
        opensearch_client = OpenSearch(
            hosts=[{'host': clean_host, 'port': 443}],
            http_auth=awsauth,
            use_ssl=True,
            verify_certs=True,
            connection_class=RequestsHttpConnection,
            timeout=20
        )
        logger.info("OpenSearch client initialized successfully.")
except Exception as e:
    logger.error(f"Error initializing OpenSearch: {e}")