import json
import boto3
from strands import tool
from opensearchpy import OpenSearch, RequestsHttpConnection
from requests_aws4auth import AWS4Auth
from botocore.config import Config
from config import (
    logger, 
    session,
    OPENSEARCH_ENDPOINT, 
    OPENSEARCH_INDEX_NAME, 
    REGION,
    EMBEDDING_MODEL_ID,
    RERANKER_MODEL_ID
)
import llm_utils

# --- AWS CLIENTS ---
boto_config = Config(connect_timeout=5, read_timeout=15, retries={'max_attempts': 2})
bedrock_runtime = boto3.client('bedrock-runtime', config=boto_config)

# --- OPENSEARCH CLIENT ---
opensearch_client = None
if OPENSEARCH_ENDPOINT:
    try:
        credentials = session.get_credentials()
        # Use 'es' for provisioned domains, 'aoss' for serverless
        service = 'es' 
        awsauth = AWS4Auth(credentials.access_key, credentials.secret_key, REGION, service, session_token=credentials.token)
        
        host = OPENSEARCH_ENDPOINT.replace("https://", "").replace("http://", "")
        opensearch_client = OpenSearch(
            hosts=[{'host': host, 'port': 443}],
            http_auth=awsauth,
            use_ssl=True,
            verify_certs=True,
            connection_class=RequestsHttpConnection,
            timeout=10
        )
    except Exception as e:
        logger.error(f"Failed to init OpenSearch client: {e}")

# --- INTERNAL HELPERS ---

def _get_embedding(text):
    """Generates vector embedding via Bedrock."""
    try:
        body = json.dumps({"inputText": text})
        response = bedrock_runtime.invoke_model(
            body=body,
            modelId=EMBEDDING_MODEL_ID,
            contentType='application/json',
            accept='application/json'
        )
        response_body = json.loads(response.get('body').read())
        return response_body.get('embedding')
    except Exception as e:
        logger.error(f"Embedding generation failed: {e}")
        return None

def _rerank_results(query, contexts):
    """
    Uses a small LLM to filter out irrelevant search results.
    """
    if not contexts: return []
    
    candidates = "\n".join([f"[{i}] {doc[:200]}..." for i, doc in enumerate(contexts)])
    
    system_prompt = f"""
    You are a relevance filter. Select the indices of documents that answer the QUERY.
    QUERY: {query}
    DOCUMENTS:
    {candidates}
    
    Return ONLY a JSON array of indices, e.g., [0, 2]. If none are relevant, return [].
    """
    
    try:
        # Using temperature 0.0 for strict logic
        response = llm_utils._invoke_bedrock(system_prompt, "Filter", model_id=RERANKER_MODEL_ID, temperature=0.0)
        indices = json.loads(response)
        if isinstance(indices, list):
            return [contexts[i] for i in indices if 0 <= i < len(contexts)]
    except:
        pass 
    
    return contexts[:3] # Fallback: return top 3

# --- AGENT TOOLS ---

@tool
def search_knowledge_base(query: str) -> str:
    """
    Searches the internal knowledge base / documents to find answers to user questions.
    ALWAYS use this tool when the user asks for information, definitions, or procedures.
    """
    if not opensearch_client: 
        return "[System Error: Knowledge base unavailable.]"

    try:
        # 1. Generate Embedding
        embedding = _get_embedding(query)
        if not embedding: return "Could not interpret query."

        # 2. Vector Search
        # Check index existence to avoid crashes
        if not opensearch_client.indices.exists(index=OPENSEARCH_INDEX_NAME):
            return "Knowledge base is currently empty."

        search_body = {
            "size": 5, 
            "query": {"knn": {"embedding": {"vector": embedding, "k": 5}}}
        }
        
        response = opensearch_client.search(index=OPENSEARCH_INDEX_NAME, body=search_body)
        hits = response['hits']['hits']
        
        if not hits: return "No relevant documents found."

        # 3. Extract & Rerank
        raw_contexts = [hit['_source']['content'] for hit in hits]
        refined_contexts = _rerank_results(query, raw_contexts)
        
        if not refined_contexts: return "No relevant details found in the docs."
        
        return "\n\n---\n\n".join(refined_contexts)

    except Exception as e:
        logger.error(f"Vector search failed: {e}")
        return "Technical error during search."