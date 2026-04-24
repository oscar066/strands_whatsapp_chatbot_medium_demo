# Strands WhatsApp Chatbot: Knowledge Base Edition

A professional-grade, serverless WhatsApp AI assistant powered by **Amazon Bedrock**, **Amazon OpenSearch**, and the **Evolution API**. This project demonstrates a production-ready RAG (Retrieval-Augmented Generation) architecture for building intelligent chatbots that can answer questions based on your own documents.

## 🚀 Overview

This chatbot is designed to handle complex queries by retrieving relevant context from a vector database (OpenSearch) and generating concise, accurate responses using large language models on Bedrock. It features:

- **RAG Architecture**: Intelligent document retrieval from OpenSearch.
- **Multi-language Support**: Automatic translation of user inputs and bot responses.
- **Contextual Awareness**: Maintains conversation history for follow-up questions.
- **Serverless Scaling**: Built on AWS Lambda, DynamoDB, and S3 using AWS SAM.
- **Evolution API Integration**: Seamless WhatsApp connectivity via the Evolution API instance.

---

## 📂 Project Structure

```text
.
├── Chatbot-KB
│   ├── evolution-api
│   │   └── compose.yaml            # Docker setup for local Evolution API instance
│   ├── layers
│   │   ├── common-deps
│   │   │   └── requirements.txt    # Shared Python dependencies (requests, opensearch-py, etc.)
│   │   └── shared-logic
│   │       ├── config.py           # Centralized configuration and AWS client initialization
│   │       ├── db_utils.py         # DynamoDB helpers for history and idempotency
│   │       ├── llm_utils.py        # Bedrock wrappers for generation and translation
│   │       ├── messaging.py        # Evolution API communication logic
│   │       └── tools.py            # Custom tools for the AI Agent (e.g., Knowledge Base Search)
│   ├── samconfig.toml              # SAM CLI configuration for deployments
│   ├── scripts
│   │   └── test_fulfillment.sh     # Bash script to test the webhook logic locally
│   ├── src
│   │   ├── document_processor_lambda
│   │   │   ├── app.py              # S3-triggered Lambda to chunk and index documents
│   │   │   └── requirements.txt
│   │   ├── index_initializer_lambda
│   │   │   ├── app.py              # Custom resource to initialize OpenSearch indices
│   │   │   └── requirements.txt
│   │   └── whatsapp-chatbot
│   │       └── app.py              # Main Webhook handler (The "Brain" of the bot)
│   └── template.yaml               # CloudFormation/SAM infrastructure definition
└── README.md
```

### Key Components

- **Evolution API**: Acts as the bridge between WhatsApp and our AWS infrastructure.
- **OpenSearch Service**: Stores vector embeddings of your knowledge base for fast semantic search.
- **Bedrock**: Provides the intelligence for query contextualization, translation, and final answer generation.
- **DynamoDB**: Ensures idempotency (no double-replies) and stores user chat history.

---

## 🛠️ Getting Started

### Prerequisites
- AWS Account with Bedrock model access (Claude 3, Titan Embeddings).
- SAM CLI installed and configured.
- Docker (for running Evolution API locally or via ECS).

### Deployment
1. Navigate to the `Chatbot-KB` directory.
2. Build the project: `sam build`.
3. Deploy: `sam deploy --guided`.

### Configuration
Update the `EvolutionApiUrl` and `EvolutionApiKey` in your deployment parameters to point to your Evolution API instance.

---

## 🧪 Testing
Use the provided script in `scripts/test_fulfillment.sh` to simulate a WhatsApp message and verify the bot's response logic.

```bash
./scripts/test_fulfillment.sh "How do I reset my password?"
```
