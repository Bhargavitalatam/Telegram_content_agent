# Multi-Format Telegram Content Agent with Persistent Memory

A production-grade AI-powered Content Agent operating via Telegram. The agent ingests multi-format content (plain text, web links, and PDF documents), processes content using LLMs (Ollama / Cloud LLM APIs), applies persistent user style guides, and idempotently logs structured content drafts into Google Sheets.

## Architecture Overview

```
User Telegram Message (Text / URL / PDF)
       │
       ▼
Telegram Ingestion Layer (Long Polling)
       │
       ├─► Text Extractor (SHA-256 Hash Identifier)
       ├─► URL Extractor (trafilatura DOM Parsing)
       └─► PDF Extractor (microsoft/markitdown Markdown Parsing)
       │
       ▼
Persistent Style Memory (SQLite `user_styles`)
       │
       ▼
LLM Orchestrator (Ollama / Groq / Gemini with JSON Schema Retries)
       │
       ▼
Idempotent Google Sheets Logger (gspread - 8 Standard Columns)
```

## Why Long Polling over Webhooks?
In free-tier deployment environments (e.g. Render, Fly.io), web servers spin down or sleep after periods of inactivity. Webhooks push HTTP POST requests from Telegram; if sent while a server is cold-starting, the request times out and the message is lost. Long polling initiates outgoing connections from the application, ensuring resilient message retrieval even after cold starts.

## Core Features & Commands

1. `/start` - Initial welcome message and instructions.
2. `/setstyle <style description>` - Sets custom persistent style guide (e.g., `/setstyle Be witty, technical, and use bullet points`). Stored per user in SQLite.
3. **Plain Text Ingestion** - Processes raw text and generates platform-optimized X and LinkedIn drafts.
4. **URL Article Extraction** - Parses article body using `trafilatura`, removing boilerplate HTML.
5. **PDF Markdown Extraction** - Uses `microsoft/markitdown` to preserve document layout in Markdown.
6. **Idempotent Writes** - Prevents duplicate row additions in Google Sheets based on content identifier and user style.

## Google Sheet Schema

| Column Name | Description |
|---|---|
| `SourceIdentifier` | Unique URL or SHA-256 content hash |
| `SubmissionTimestamp` | ISO 8601 UTC Timestamp |
| `ContentType` | Content type (`text`, `url`, or `pdf`) |
| `LLMTitle` | LLM-generated title |
| `Rationale` | Editorial rationale |
| `Category` | Category tag (e.g. AI, Tech) |
| `X_Variant` | Short-form post for X (<= 280 chars) |
| `LinkedIn_Variant` | Professional longer-form post for LinkedIn |

## Quickstart & Docker Deployment

### 1. Environment Setup
Copy `.env.example` to `.env` and fill in credentials:
```bash
cp .env.example .env
```

Set `TELEGRAM_BOT_TOKEN`, `GOOGLE_SHEETS_CREDENTIALS_B64` or `GOOGLE_SHEETS_CREDENTIALS_JSON`, and target `GOOGLE_SHEET_ID`.

### 2. Run with Docker Compose
Build and run the containerized agent:
```bash
docker-compose up --build -d
```

Check health status:
```bash
docker-compose ps
```

Verify logs:
```bash
docker-compose logs -f app
```
