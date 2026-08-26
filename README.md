# FastAPI + FastMCP + LangGraph + PostgreSQL

A proof-of-concept that exposes a FastAPI CRUD API as an [MCP (Model Context Protocol)](https://modelcontextprotocol.io/) server, so an LLM agent can operate the API through tools and resources instead of hand-written HTTP calls.

Based on [Simplify LLM Integration: Convert FastAPI Endpoints to MCP Server with FastMCP](https://medium.com/@sajith_k/simplify-llm-integration-convert-fastapi-endpoints-to-mcp-server-with-fastmcp-2f0f5e39f6dc).

## Concept

The project demonstrates three layers working together:

1. **FastAPI + SQLAlchemy + PostgreSQL** — a standard User CRUD REST API (`POST/GET/PUT/DELETE /users/`), protected by Bearer token authentication.
2. **FastMCP** — wraps the FastAPI app into an MCP server mounted at `/llm/mcp`. A custom route map decides how each REST endpoint is exposed:
   - `GET` with path params → **Resource Template** (e.g. `resource://read_user_users/{user_id}`)
   - Other `GET`s → **Resource** (e.g. `resource://read_users_users`)
   - `POST`/`PUT`/`DELETE` → **Tools** (e.g. `create_user_users`, `update_user_users`, `delete_user_users`)
3. **LangGraph + Gemini** — an agent (`langgraph_demo.py`) that loads the MCP tools via `langchain-mcp-adapters`, binds them to a Gemini chat model, and answers natural-language requests by calling the tools in a tool-calling loop.

```mermaid
graph TD
    A[langgraph_demo.py<br/>LangGraph agent + Gemini] -->|MCP tools| B[FastMCP server<br/>mounted at /llm/mcp]
    C[client.py<br/>FastMCP test client] -->|MCP| B
    B -->|ASGI + Bearer token| D[FastAPI CRUD API<br/>Bearer auth]
    D -->|SQLAlchemy| E[(PostgreSQL)]
```

## Project Structure

| File | Purpose |
|---|---|
| `server.py` | FastAPI app + Bearer auth + FastMCP server (route maps, mounted at `/llm/mcp`) |
| `client.py` | MCP test client — lists tools/resources and runs a full create → read → update → delete cycle |
| `langgraph_demo.py` | Interactive LangGraph agent that uses the MCP tools via Gemini |
| `model.py` | SQLAlchemy `User` model |
| `schema.py` | Pydantic request/response schemas |
| `database.py` | SQLAlchemy engine/session for PostgreSQL |
| `.env` | Runtime configuration (API key, model, server URL, auth token) — gitignored |
| `.env.example` | Template for `.env` |

## Configuration

Copy `.env.example` to `.env` and fill in your values:

```env
GEMINI_API_KEY=your-gemini-api-key   # from https://aistudio.google.com/apikey
AI_MODEL=gemini-3.6-flash
MCP_SERVER_URL=http://127.0.0.1:8090/llm/mcp/
AUTH_TOKEN=secret-token              # Bearer token required by the REST API
```

The database connection is configured in `database.py` (defaults to `postgresql+psycopg2://postgres:password@localhost:5432/pocdb`). Create the `pocdb` database before running.

## How the Code Works

### REST API with auth (`server.py`)

Four CRUD endpoints over the `users` table. Every endpoint requires a valid Bearer token:

```python
security = HTTPBearer()

def verify_token(credentials: HTTPAuthorizationCredentials = Depends(security)):
    if credentials.credentials != AUTH_TOKEN:
        raise HTTPException(status_code=401, detail="Invalid authentication")
    return credentials.credentials

@app.post("/users/", response_model=UserResponse, dependencies=[Depends(verify_token)])
async def create_user(user: UserCreate, db: Session = Depends(get_db)):
    ...
```

### Exposing the API as MCP (`server.py`)

`FastMCP.from_fastapi` inspects the OpenAPI spec and maps routes to MCP components:

```python
mcp = FastMCP.from_fastapi(
    app=app,
    # The provider calls the routes via ASGI, so it must send the auth token
    httpx_client_kwargs={"headers": {"Authorization": f"Bearer {AUTH_TOKEN}"}},
    route_maps=[
        RouteMap(methods=["GET"], pattern=r".*\{.*\}.*", mcp_type=MCPType.RESOURCE_TEMPLATE),
        RouteMap(methods=["GET"], pattern=r".*", mcp_type=MCPType.RESOURCE),
        RouteMap(methods=["POST", "PUT", "DELETE"], pattern=r".*", mcp_type=MCPType.TOOL),
    ],
)

mcp_app = mcp.http_app(path="/mcp")
app.mount("/llm", mcp_app)
```

Note: the MCP provider invokes the FastAPI routes through ASGI, so it is configured with the Bearer token header — otherwise every tool call would return 401.

### MCP test client (`client.py`)

Connects to the MCP server, lists tools/resources/templates/prompts, then runs a CRUD cycle. The id returned by `create_user_users` is parsed from the result and reused for the read/update/delete calls. GET endpoints are consumed as resources (`read_resource`), mutations as tools (`call_tool`).

### LangGraph agent (`langgraph_demo.py`)

Builds a simple tool-calling graph:

1. Loads the MCP tools with `load_mcp_tools`
2. Binds them to `ChatGoogleGenerativeAI` (model from `AI_MODEL`)
3. `chat_node` invokes the LLM; `tools_condition` routes to `tool_node` when the model requests a tool, then loops back
4. `MemorySaver` keeps conversation state per `thread_id`

## Running and Testing

Install dependencies (uses [uv](https://docs.astral.sh/uv/)):

```bash
uv sync
```

### 1. Start the server

```bash
uv run server.py
```

The REST API is on `http://127.0.0.1:8090` and the MCP server on `http://127.0.0.1:8090/llm/mcp/`.

### 2. Test the REST API auth

```bash
# No token -> 401
curl http://127.0.0.1:8090/users/

# Valid token -> 200
curl -H "Authorization: Bearer secret-token" http://127.0.0.1:8090/users/
```

### 3. Test the MCP server

With the server running, in a second terminal:

```bash
uv run client.py
```

This prints the available tools/resources and executes a full user CRUD cycle through MCP.

### 4. Chat with the LangGraph agent

```bash
uv run langgraph_demo.py
```

Then try natural-language requests, e.g.:

```
User: Create a user named Alice with email alice@example.com
User: Show me all users
User: Update Alice's email to alice.smith@example.com
User: Delete Alice
```

## Notes

- The server's lifespan drops all tables on shutdown (`Base.metadata.drop_all`) — this is a demo convenience, remove it for real use.
- `.env` is gitignored; never commit real API keys.
