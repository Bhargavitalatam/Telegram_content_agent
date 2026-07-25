# 🤖 Multi-Format Telegram Content Agent with Persistent Memory

An advanced, production-minded content team bot that operates via Telegram. The agent ingests plain text, web articles (URLs), and PDF reports, extracts and structures the content, processes it using Large Language Models (Ollama, Groq, or Gemini), and logs formatted, platform-specific social media drafts (optimized for X and LinkedIn) to a Google Sheet.

The service is fully containerized, resilient to free-tier infrastructure cold starts, features persistent write protection (idempotency), and maintains user-specific writing style preferences.

---

## 🎨 Tech Stack

The application is built using a lightweight, efficient, and decoupled Python stack:
*   **Core Logic:** Python 3.10 (Slim)
*   **Telegram Bot Driver:** `python-telegram-bot` (v20+ Async)
*   **Web Scraping & Parsing:** `trafilatura` (DOM boilerplates remover)
*   **Document Parsing:** `microsoft/markitdown` (PDF layout-to-markdown converter)
*   **Database Memory:** SQLite (native Python engine)
*   **Sheet Storage:** `gspread` (Google Sheets v4 API client)
*   **AI Inference:** Ollama (Llama 3.1 / Mistral), Groq (Developer Cloud), or Google Gemini (Cloud API)

---

## 📁 Project Structure & Code Organization

```text
telegram-content-agent/
├── .env.example          # Environment variables template
├── .gitignore            # Git exclusion definitions
├── Dockerfile            # Container definition (python:3.10-slim)
├── README.md             # Project overview and deployment guide (This file)
├── architecture.md       # Detailed system design and design choices
├── projectdocumentation.md# Technical details, workflow charts, and API integrations
├── app.py                # Main application ingestion layer & health check server
├── db.py                 # SQLite database memory and duplicate logic
├── llm_client.py         # LLM client orchestrator with corrective retries
├── requirements.txt      # Python runtime dependencies manifest
└── test_agent.py         # End-to-end local validation and unit tests
```

---

## 🔄 Workflow & Execution Flows

### 1. Ingestion Routing & Processing
This diagram details how the incoming Telegram message is parsed, processed, checked for duplicates, and logged:

```mermaid
graph TD
    User([Telegram User]) -->|Sends Message| Bot[Telegram Bot Engine]
    Bot -->|Extract House Style| DB[(SQLite DB)]
    Bot --> Routing{Content Router}
    
    Routing -->|URL link| Scrap[Scraper: Trafilatura]
    Routing -->|PDF file| Mark[Converter: MarkItDown]
    Routing -->|Raw Text| Pass[Direct Pass-Through]
    
    Scrap --> IdentURL[SourceIdentifier = URL]
    Mark --> IdentHash[SourceIdentifier = SHA-256 Hash]
    Pass --> IdentHash
    
    IdentURL --> Check{Uniqueness Check}
    IdentHash --> Check
    
    Check -->|Duplicate Found| Block[Ignore / Warn User]
    Check -->|New Content or Style Change| LLM[LLM Orchestrator]
    
    LLM -->|Dynamic Prompt + Style| Generator[LLM Client]
    Generator -->|Generate Content| API{LLM API}
    API -->|Local| Ollama[Ollama Local]
    API -->|Cloud| Groq[Groq API]
    API -->|Cloud| Gemini[Gemini API]
    
    Ollama --> Parse{JSON Parser & Validator}
    Groq --> Parse
    Gemini --> Parse
    
    Parse -->|Validation Error| Retry[Corrective Feedback Retry]
    Retry --> Generator
    
    Parse -->|Valid Structured JSON| Sheet[Google Sheets Writer]
    Sheet -->|Idempotent Write| GSheets[(Google Sheet Spreadsheet)]
    Sheet -->|Success Alert| User
```

### 2. Webhook vs. Long Polling Resilience
A comparison of the network paths explaining why long polling was selected for resilience:

```mermaid
grid
    %% Webhook Sequence
    subgraph Webhook Pattern (Fragile on Free Tier)
        Telegram1[Telegram Server] -->|POST Request| Container1[Cold Container]
        Container1 -->|Starts Booting...| Container1
        Telegram1 -->|Timeout after 5s| Drop[Dropped/Lost Message]
    end
    
    %% Long Polling Sequence
    subgraph Long Polling Pattern (Resilient)
        Container2[Polling Container] -->|GET updates| Telegram2[Telegram Server]
        Telegram2 -->> Container2: Return Queued Messages
        Container2 -->|Process immediately| Process[Successful Processing]
    end
```

---

## 🚀 Setup & Local Installation

### 1. Register a Telegram Bot
1. Chat with [@BotFather](https://t.me/BotFather) on Telegram.
2. Run `/newbot` and follow instructions to acquire your **TELEGRAM_BOT_TOKEN**.

### 2. Configure Google Sheets API
1. Navigate to the [Google Cloud Console](https://console.cloud.google.com/).
2. Create a project and enable both the **Google Sheets API** and **Google Drive API**.
3. Create a **Service Account** under Credentials, and download a new **JSON Private Key** (name it `credentials.json`).
4. Share your target Google Sheet with the `client_email` listed in `credentials.json` as an **Editor**.
5. Copy your spreadsheet URL's sheet ID (the segment between `/d/` and `/edit`).

### 3. Setup Configurations
Copy the environment variables template and customize it:
```bash
cp .env.example .env
```
Open `.env` and fill in:
*   `TELEGRAM_BOT_TOKEN`
*   `GOOGLE_SHEET_ID` or `GOOGLE_SHEET_NAME`
*   Provide your service account credentials (either place `credentials.json` in the root folder, or set the environment variables `GOOGLE_SHEETS_CREDENTIALS_JSON` / `GOOGLE_SHEETS_CREDENTIALS_B64`).
*   Select your `LLM_PROVIDER` (`ollama`, `groq`, or `gemini`) and supply their respective endpoints/keys.

---

## 🐳 Running with Docker

This application is fully containerized. Start the container in the background:

```bash
docker-compose up --build -d
```

### Automatic Health Checking
The container includes a daemon thread listening on port `8080` (or `PORT`). Docker performs automated health queries using Python's internal HTTP client:
```bash
# Verify container health
docker-compose ps
```
The status column will display `(healthy)` when running correctly.

---

## 🕹️ Bot Usage

*   **Initialize:** Send `/start` to the bot. It will respond with a welcome message explaining usage.
*   **Define House Style:** Message `/setstyle Witty, informal, use emojis.` or `/setstyle Write in the style of a pirate.`
*   **Ingest Text:** Type and send raw text (e.g. *"Artificial intelligence is transforming coding workflow."*)
*   **Ingest URLs:** Send a web link. The bot fetches the article body, filters out boilerplate advertisements, and summarizes the text.
*   **Ingest PDFs:** Upload a PDF document. The bot downloads the file, converts it to clean markdown, and processes the text.
*   **Google Sheet Output:** Written to the first worksheet tab `Content` with headers:
    `SourceIdentifier | SubmissionTimestamp | ContentType | LLMTitle | Rationale | Category | X_Variant | LinkedIn_Variant`
