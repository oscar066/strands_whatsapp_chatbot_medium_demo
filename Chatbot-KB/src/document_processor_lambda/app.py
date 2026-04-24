import json
import boto3
import os
import logging
import io
import csv
from datetime import datetime
import urllib.parse
from opensearchpy import OpenSearch, RequestsHttpConnection
from requests_aws4auth import AWS4Auth
import PyPDF2
import time
import random
from botocore.exceptions import ClientError
from opensearchpy import helpers

# Configure logging
logger = logging.getLogger()
logger.setLevel(logging.INFO)

# Initialize clients and variables from environment
s3 = boto3.client('s3')
bedrock = boto3.client('bedrock-runtime')
session = boto3.Session()
credentials = session.get_credentials()
region = session.region_name or 'eu-west-1'
service = 'es'
opensearch_host = os.environ.get('OPENSEARCH_ENDPOINT')
opensearch_index = os.environ.get('OPENSEARCH_INDEX')

# Validate environment variables
if not opensearch_host or not opensearch_index:
    logger.error("Missing required environment variables: OPENSEARCH_ENDPOINT, OPENSEARCH_INDEX")
    raise ValueError("Missing required environment variables.")

# Set up AWS authentication for OpenSearch
awsauth = AWS4Auth(
    credentials.access_key, 
    credentials.secret_key, 
    region, 
    service, 
    session_token=credentials.token
)

# Initialize OpenSearch client
opensearch = OpenSearch(
    hosts=[{'host': opensearch_host, 'port': 443}],
    http_auth=awsauth,
    use_ssl=True,
    verify_certs=True,
    connection_class=RequestsHttpConnection,
    timeout=30
)

# Function to generate embeddings
def get_embedding(text, max_retries=5):
    """
    Generates an embedding for the given text using Amazon Titan,
    with exponential backoff for throttling.
    """
    body = json.dumps({"inputText": text})
    for attempt in range(max_retries):
        try:
            response = bedrock.invoke_model(
                body=body,
                modelId='amazon.titan-embed-text-v2:0',
                contentType='application/json',
                accept='application/json'
            )
            response_body = json.loads(response.get('body').read())
            return response_body.get('embedding')
        except ClientError as e:
            if e.response['Error']['Code'] == 'ThrottlingException':
                wait_time = (2 ** attempt) + random.uniform(0, 1)
                logger.warning(f"ThrottlingException caught. Retrying in {wait_time:.2f} seconds...")
                time.sleep(wait_time)
            else:
                logger.error(f"A non-throttling error occurred: {e}")
                raise e
        except Exception as e:
            logger.error(f"Error generating embedding: {e}")
            return None
    logger.error("Max retries reached for get_embedding. Aborting.")
    return None

# Function to process PDF content and extract text
def process_pdf(pdf_content):
    """Extracts text from PDF content."""
    try:
        pdf_file = io.BytesIO(pdf_content)
        reader = PyPDF2.PdfReader(pdf_file)
        text = ""
        for page in reader.pages:
            page_text = page.extract_text()
            if page_text:
                text += page_text + "\n"
        return text.strip()
    except Exception as e:
        logger.error(f"Error processing PDF: {e}")
        return ""

# Function to process CSV content and extract text
def process_csv(csv_content):
    """Extracts text from CSV content (assumes question, answer columns)."""
    try:
        csv_string = csv_content.decode('utf-8')
        reader = csv.reader(io.StringIO(csv_string))
        faqs = []
        next(reader, None)
        for row in reader:
            if len(row) >= 2 and row[0].strip() and row[1].strip():
                faqs.append(f"Q: {row[0].strip()}\nA: {row[1].strip()}")
        return "\n\n".join(faqs)
    except Exception as e:
        logger.error(f"Error processing CSV: {e}")
        return ""

# Function to split text into smaller chunks
def chunk_text(text, chunk_size=400, overlap=50):
    """Splits text into smaller, overlapping chunks based on word count."""
    words = text.split()
    if not words: return []
    # Create chunks by sliding a window over the words
    chunks = [" ".join(words[i:i + chunk_size]) for i in range(0, len(words), chunk_size - overlap)]
    return [chunk for chunk in chunks if chunk.strip()]


# Function to index content in OpenSearch
def index_in_opensearch(document_id, content, index_name):
    """
    Deletes old entries, then efficiently chunks, generates embeddings,
    and bulk-indexes new content in OpenSearch.
    """
    # Step 1: Delete existing documents with the same document_id
    logger.info(f"Deleting existing documents for document_id: {document_id}")

    try:
        delete_query = {"query": {"term": {"document_id": document_id}}}
        opensearch.delete_by_query(
            index=index_name,
            body=delete_query,
            refresh=True,
            conflicts='proceed'
        )
    except Exception as e:
        logger.error(f"Error deleting existing documents for {document_id}: {e}")

    # Step 2: Chunk the text
    chunks = chunk_text(content)
    if not chunks:
        logger.warning(f"No valid chunks to index for document {document_id}")
        return False

    # Step 3: Prepare documents for bulk indexing
    actions = []
    for i, chunk in enumerate(chunks):
        # Get embedding for the chunk
        embedding = get_embedding(chunk)
        if embedding:
            action = {
                "_op_type": "index",
                "_index": index_name,
                "_id": f"{document_id}-{i}",
                "_source": {
                    'document_id': document_id,
                    'chunk_id': i,
                    'content': chunk,
                    'embedding': embedding,
                    'timestamp': datetime.now().isoformat()
                }
            }
            actions.append(action)
        # Slight delay to respect rate limits during embedding generation
        time.sleep(0.1)

    # Step 4: Execute the bulk indexing operation
    if not actions:
        logger.warning(f"No actions to perform for document {document_id}")
        return False
    logger.info(f"Attempting to bulk index {len(actions)} chunks for document {document_id}...")
    try:
        success, failed = helpers.bulk(
            opensearch, 
            actions, 
            chunk_size=100,
            request_timeout=60,
            max_retries=3,          
            initial_backoff=2,      
            max_backoff=60
        )
        logger.info(f"Bulk indexing complete. Success: {success}, Failed: {failed}")
        if failed:
            logger.error(f"Failed to index {len(failed)} documents.")
        return success > 0 and not failed
    except Exception as e:
        logger.error(f"An error occurred during bulk indexing: {e}")
        return False

def lambda_handler(event, context):
    """
    Main handler to process S3 documents.
    """
    bucket = event['Records'][0]['s3']['bucket']['name']
    key = urllib.parse.unquote_plus(event['Records'][0]['s3']['object']['key'])
    logger.info(f"Processing document: {bucket}/{key}")
    try:
        s3_object = s3.get_object(Bucket=bucket, Key=key)
        file_content = s3_object['Body'].read()
        if key.lower().endswith('.pdf'):
            extracted_text = process_pdf(file_content)
        elif key.lower().endswith('.txt'):
            extracted_text = file_content.decode('utf-8')
        elif key.lower().endswith('.csv'):
            extracted_text = process_csv(file_content)
        else:
            logger.warning(f"Unsupported file type: {key}")
            return {'statusCode': 400, 'body': json.dumps('Unsupported file type')}
        if not extracted_text or not extracted_text.strip():
            logger.warning(f"No content extracted from {key}")
            return {'statusCode': 200, 'body': json.dumps('No content extracted from file.')}
        # Pass the index name from the environment variable
        index_in_opensearch(key, extracted_text, opensearch_index)
        return {'statusCode': 200, 'body': json.dumps(f'Successfully processed {key}')}
    except Exception as e:
        logger.error(f"Error processing document: {e}", exc_info=True)
        raise e