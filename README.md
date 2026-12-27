# Homunculy

Homunculy is an AI companion that remembers earlier conversations. It answers
messages from LINE and from an HTTP API. This repository also holds a document
search service and text-to-speech code, which the companion does not use yet.

## What it does

- Receives text messages from a LINE webhook or from `POST /api/v1/agents/chat`.
- Saves the history of each conversation in SQLite, so it can use earlier
  messages after a restart.
- For LINE, picks one of three agents for each message: conversation, math or
  research. The research agent's search is still a placeholder.
- For long LINE conversations, writes a short summary in the background and adds
  it to later prompts.
- For LINE groups, tells the model who sent the message and which members it
  knows about.
- In a separate service, stores text, Markdown and PDF documents in Pinecone and
  searches them by meaning.

## How a message flows

```
    LINE user                              HTTP client
        |                                       |
        | webhook                               | POST /api/v1/agents/chat
        v                                       v
+------------------ homunculy (FastAPI, port 8000) ------------------+
| check signature, find the session      |  one model call,          |
| supervisor picks an agent:             |  no agent routing         |
| conversation, math or research         |                           |
+---------+----------------------+-----------------------------------+
          |                      |
          | prompts              | read and save history
          v                      v
      OpenAI API          SQLite files in data/

LINE answers go back through the LINE reply or push API.
rag-service (port 8001) runs on its own. homunculy does not call it.
```

## Folders

| Folder | Contents |
| --- | --- |
| [`homunculy/`](./homunculy/) | The companion service: Python, FastAPI, LangGraph |
| [`rag-service/`](./rag-service/) | Document search service: Python, FastAPI, Pinecone |
| [`management-service/`](./management-service/) | User, quota and agent API in Go (Fiber), not finished |
| [`chat-client/`](./chat-client/) | Blazor web and .NET MAUI clients, not connected yet |
| [`aspire/`](./aspire/) | .NET Aspire host for local development |
| [`infra/`](./infra/) | Terraform and Kubernetes files for Azure |
| [`homunculy-db/`](./homunculy-db/) | Liquibase PostgreSQL schema, which no service reads yet |
| [`management-service-db/`](./management-service-db/) | Liquibase schema for the management service |
| [`docs/`](./docs/) | Design notes |

## Current state

- Speech: there is an ElevenLabs adapter and a voice use case, but no endpoint
  calls them.
- Search: the companion does not call `rag-service`.
- Clients: the web and MAUI clients expect endpoints that `homunculy` does not
  serve, so you cannot chat through them.
- Management service: it starts, but its routes have no working handlers.
  Calling an agent route crashes it.

## Run the companion

You need Python 3.12 or 3.13, Poetry 2 and an OpenAI API key.

```bash
git clone https://github.com/Jakkapat-Chongsuwat/homunculy.git
cd homunculy/homunculy
cp .env.example .env    # set LLM_OPENAI_API_KEY
poetry install
poetry run uvicorn main:app --app-dir src --port 8000
```

Send a message. Use the same `thread_id` to continue a conversation.

```bash
curl -X POST http://localhost:8000/api/v1/agents/chat \
  -H "Content-Type: application/json" \
  -d '{"message": "My name is Sam.", "thread_id": "demo"}'
```

The API reference is at http://localhost:8000/docs.

To use LINE, set `LINE_CHANNEL_ACCESS_TOKEN` and `LINE_CHANNEL_SECRET` in `.env`,
then point the channel's webhook to `/api/v1/channels/line/webhook` on a public
HTTPS address.

## Run with .NET Aspire

You need the .NET 10 SDK and Docker. Run these from the repository root.

```bash
cd aspire/Homunculy.AppHost
dotnet user-secrets set "Parameters:openai-api-key" "<value>"
dotnet user-secrets set "Parameters:elevenlabs-api-key" "<value>"
dotnet user-secrets set "Parameters:management-db-password" "<value>"
dotnet user-secrets set "Line:ChannelAccessToken" "<value>"
dotnet user-secrets set "Line:ChannelSecret" "<value>"
dotnet run
```

The two `Line` settings are only needed for LINE. You can also set them as the
environment variables `Line__ChannelAccessToken` and `Line__ChannelSecret`.

The console prints a link to the Aspire dashboard. The companion starts on port
8000. The web client and the management service only start when you start them
from the dashboard.

## Run the document search service

You need Docker, Python 3.12 or later, Poetry 2 and an OpenAI API key.

```bash
docker run -d -p 5081:5081 -e PORT=5081 -e INDEX_TYPE=serverless \
  -e DIMENSION=1536 -e METRIC=cosine \
  ghcr.io/pinecone-io/pinecone-index:latest

cd rag-service
cp .env.example .env    # set OPENAI_API_KEY
poetry install
poetry run pip install protoc-gen-openapiv2
poetry run uvicorn main:app --app-dir src --port 8001
```

The fourth command is needed because this service has no lock file, and Poetry
currently picks a Pinecone release that leaves that package out.

The API reference is at http://localhost:8001/docs.

## Tests

Run each block from the repository root.

The companion tests need Docker, because some of them start PostgreSQL and
WireMock containers. One or two LINE message-flow tests currently fail,
depending on whether `homunculy/.env` exists.

```bash
cd homunculy
poetry install
mkdir -p data
poetry run pytest --no-cov --maxfail=0
```

`--no-cov` is there because the coverage settings ask for `gevent`, which is not a
dependency.

```bash
cd rag-service
poetry install
poetry run pip install protoc-gen-openapiv2
poetry run pytest
```

```bash
dotnet test chat-client/tests/ChatClient.Presentation.Web.Tests
```

## License

MIT. See [LICENSE](./LICENSE).
