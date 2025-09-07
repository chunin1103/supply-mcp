# Supply Planner MCP Connector

This server provides two tools for ChatGPT to interact with a Postgres database:
1.  `query_db`: Runs a SQL query.
2.  `store_rule`: Saves a purchasing rule.

## Local Setup

1.  **Clone the repository**
    ```bash
    # (Assuming you have initialized a git repo)
    git clone <your-repo-url>
    cd supply-planner-mcp
    ```

2.  **Create a virtual environment**
    ```bash
    python -m venv venv
    source venv/bin/activate
    # On Windows: venv\Scripts\activate
    ```

3.  **Install dependencies**
    ```bash
    pip install -r requirements.txt
    ```

4.  **Configure environment variables**
    Copy the example file and edit it with your settings.
    ```bash
    cp .env.example .env
    nano .env
    ```

## Running the Server

```bash
uvicorn main:app --reload --port 8000