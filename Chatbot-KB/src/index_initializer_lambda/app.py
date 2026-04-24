import boto3
import requests
from requests_aws4auth import AWS4Auth
import os
import json
import logging

# Configure logging
logger = logging.getLogger()
logger.setLevel(logging.INFO)

def send_cfn_response(event, context, response_status, response_data, physical_resource_id=None):
    """
    Sends a response to CloudFormation to signal success or failure.
    """
    response_url = event['ResponseURL']
    response_body = {
        'Status': response_status,
        'Reason': f"See the details in CloudWatch Log Stream: {context.log_stream_name}",
        'PhysicalResourceId': physical_resource_id or context.log_stream_name,
        'StackId': event['StackId'],
        'RequestId': event['RequestId'],
        'LogicalResourceId': event['LogicalResourceId'],
        'Data': response_data
    }
    json_response_body = json.dumps(response_body)
    headers = {'content-type': '', 'content-length': str(len(json_response_body))}
    try:
        response = requests.put(response_url, data=json_response_body, headers=headers)
        logger.info(f"Status code: {response.status_code}")
    except Exception as e:
        logger.error(f"send_cfn_response error: {e}")

def lambda_handler(event, context):
    """
    Handles index creation/deletion for the OpenSearch domain via CloudFormation.
    """
    physical_resource_id = None
    response_data = {}
    try:
        request_type = event['RequestType']
        props = event['ResourceProperties']
        host = props['OpenSearchEndpoint']
        index_name = props['IndexName']
        # Add https:// if not present
        if not host.startswith('https://'):
            host = f"https://{host}"
        physical_resource_id = f"{host}/{index_name}"
        region = os.environ.get('AWS_REGION')
        service = 'es'
        credentials = boto3.Session().get_credentials()
        awsauth = AWS4Auth(
            credentials.access_key, 
            credentials.secret_key, 
            region, 
            service, 
            session_token=credentials.token
        )
        url = f"{host}/{index_name}"
        headers = {"Content-Type": "application/json"}
        if request_type == 'Create' or request_type == 'Update':
            logger.info(f"Request to CREATE/UPDATE index '{index_name}' on '{host}'")
            mapping = {
                "settings": {
                    "index": {
                        "number_of_shards": 1,
                        "number_of_replicas": 1,
                        "knn": True,
                        "knn.algo_param.ef_search": 100
                    }
                },
                "mappings": {
                    "properties": {
                        "document_id": { "type": "keyword" },
                        "chunk_id": { "type": "integer" },
                        "content": { "type": "text" },
                        "embedding": {
                            "type": "knn_vector",
                            "dimension": 1024,
                            "method": {
                                "name": "hnsw",
                                "space_type": "l2",
                                "engine": "faiss"
                            }
                        },
                        "timestamp": { "type": "date" }
                    }
                }
            }
            response = requests.put(url, auth=awsauth, json=mapping, headers=headers)
            response.raise_for_status()
            logger.info(f"Index creation/update successful: {response.text}")
        elif request_type == 'Delete':
            logger.info(f"Request to DELETE index '{index_name}' from '{host}'")
            # To be safe, check if index exists before deleting
            check_response = requests.get(url, auth=awsauth)
            if check_response.status_code == 200:
                response = requests.delete(url, auth=awsauth)
                response.raise_for_status()
                logger.info(f"Index deletion successful: {response.text}")
            elif check_response.status_code == 404:
                logger.info("Index does not exist, delete operation skipped.")
            else:
                check_response.raise_for_status()
        send_cfn_response(event, context, 'SUCCESS', response_data, physical_resource_id)
    except Exception as e:
        logger.error(f"Error: {e}", exc_info=True)
        send_cfn_response(event, context, 'FAILED', response_data, physical_resource_id)