# System Architecture: Multi-Format Telegram Content Agent

This document detail the system architecture, design decisions, and execution flows for the Multi-Format Telegram Content Agent.

---

## 🎯 Project Objective
The main objective of this project is to build an automated, intelligent Content Ingestion and Creation Agent operating via Telegram. The agent is designed to receive multi-format inputs (text, web links, and PDF files), clean and extract the core content, execute LLM-based structured generation to output platform-optimized social media drafts (X and LinkedIn), and log them idempotently to Google Sheets.

---

## 🏗️ System Architecture Design

The system is structured as a decoupled, multi-module backend service running inside a containerized Docker environment. It coordinates with three external systems:
1. **Telegram Bot API:** Inbound message delivery and user interaction.
2. **LLM APIs (Ollama, Groq, Gemini):** Generative copy production and schema evaluation.
3. **Google Sheets API:** Persistent, structured spreadsheet logging.

### Architecture Diagram
```mermaid
graph TD
    %% User Interaction
    User([Telegram User]) -->|Sends Text, URL, or PDF| Telegram[Telegram Bot API]
    
    %% Ingestion
    Telegram -->|Long Polling Pulls| App[app.py Ingestion Engine]
    
    %% Storage & Memory
    App <-->|Read/Write Style & Runs| DB[(SQLite Database)]
    
    %% Extraction Routing
    App --> Router{Content Router}
    
    Router -->|Plain Text| TextPath[Plain Text Pass-Through]
    Router -->|URL Link| HTMLPath[HTML Extractor: Trafilatura]
    Router -->|PDF File| PDFPath[PDF Converter: MarkItDown]
    
    %% Hashing & Idempotency
    TextPath --> HashGen[SHA-256 Hashing]
    HTMLPath --> URLGen[URL Identifier]
    PDFPath --> HashGen
    
    HashGen --> IdempCheck{Idempotency Engine}
    URLGen --> IdempCheck
    
    IdempCheck -->|Duplicate Found| Block[Ignore/Notify User]
    IdempCheck -->|New/Updated Style| Orchestrator[LLM Orchestrator]
    
    %% AI Core
    Orchestrator -->|Dynamic Prompt + Style| Client[llm_client.py]
    Client -->|Generate JSON| LLM{LLM Provider}
    LLM -->|Local| Ollama[Ollama Local API]
    LLM -->|Cloud| Groq[Groq API]
    LLM -->|Cloud| Gemini[Gemini API]
    
    %% Validation & Retries
    Ollama --> ResponseCheck{JSON Validator}
    Groq --> ResponseCheck
    Gemini --> ResponseCheck
    
    ResponseCheck -->|Invalid/Too Long| Feedback[Feedback Correction Loop]
    Feedback --> Client
    
    %% Storage Output
    ResponseCheck -->|Valid JSON| GoogleWriter[Google Sheets Writer]
    GoogleWriter -->|Idempotent Append| Sheet[Google Sheets API]
    GoogleWriter -->|Notify Success| Telegram
```

---

## 📦 Key Modules and Responsibilities

| Module | Filename | Key Responsibilities |
| :--- | :--- | :--- |
| **Ingestion & Router** | `app.py` | Runs the Telegram bot loops, starts the HTTP health server on port `8080`, routes input types, and coordinates the execution thread pools. |
| **Database Memory** | `db.py` | Initializes and queries the SQLite database tables. Tracks user preferences and manages content idempotency states under style guidance. |
| **AI Client Core** | `llm_client.py` | Constructs system and instruction prompts, formats API payloads for Ollama/Groq/Gemini, validates output schemas, and executes error recovery retries. |
| **Dependency Manifest** | `requirements.txt` | Lists python runtimes: `python-telegram-bot`, `gspread`, `trafilatura`, `markitdown`, `requests`. |
| **Container Runtime** | `Dockerfile` | Defines the container build steps, copies files, and creates sandbox volumes. |
| **Composer** | `docker-compose.yml` | Sets environment variables, specifies volumes for SQLite persistence, and defines health checks. |

---

## 🔄 Data Flow & Execution Flow

### Content Extraction and Logging Sequence
```mermaid
sequenceDiagram
    autonumber
    actor User as Telegram User
    participant Bot as Telegram Bot (app.py)
    participant DB as SQLite DB (db.py)
    participant LLM as LLM Client (llm_client.py)
    participant Sheets as Google Sheets API (gspread)

    User->>Bot: Sends message (Text/URL/PDF)
    Bot->>DB: Query user's current house style
    DB-->>Bot: Returns style prompt (e.g. "casual")
    
    alt Content is URL
        Bot->>Bot: Extract core article body via Trafilatura
        Bot->>Bot: SourceIdentifier = URL
    else Content is Text or PDF
        Bot->>Bot: Extract text (use MarkItDown for PDFs)
        Bot->>Bot: SourceIdentifier = SHA256(Text)
    end
    
    Bot->>Sheets: Query SourceIdentifier column for duplicates
    Sheets-->>Bot: Returns existing IDs
    Bot->>DB: Check if processed under active style guide
    DB-->>Bot: Returns style match status
    
    alt Content is Duplicate (Same style & ID exists)
        Bot-->>User: Reply: Content already processed
    else Content is New OR Style Guide Updated
        Bot->>LLM: Send content + system prompt + style instruction
        LLM->>LLM: Formulate payload & query LLM provider
        LLM-->>Bot: Returns structured JSON output
        
        alt Schema Validation Fails (or X post > 280 chars)
            Bot->>LLM: Feedback retry (faulty JSON + error trace)
            LLM-->>Bot: Returns corrected structured JSON
        end
        
        Bot->>Sheets: Append row to Google Sheets
        Bot->>DB: Record processed identifier + active style guide
        Bot-->>User: Send success message + copy drafts
    end
```

---

## 🛠️ Tech Stack & Justifications

*   **Python 3.10-slim:** Chosen as the programming language for its robust support of scraping, PDF parsing, and SDK bindings for Telegram, Google Sheets, and LLMs.
*   **python-telegram-bot (v20+):** Utilizes asyncio-native long-polling. This is resilient to container idling on free tiers and prevents dropped messages.
*   **gspread:** Python's standard API client for Google Sheets. It allows fast, programmatically checkable cell reads/writes.
*   **trafilatura:** High-performance DOM parser that excels at removing boilerplate text (navigation bars, footers, ads) from web links, reducing input token counts.
*   **microsoft/markitdown:** High-quality PDF document parser that preserves text layout structures (like lists and tables) as markdown, improving LLM generation context.
*   **SQLite:** Light, self-contained relational database used to store persistent styles and processed history.
*   **Docker & Docker Compose:** Guarantees environment reproducibility and simplifies multi-variable configuration via `.env` templates.

---

## 📈 Advantages, Benefits, Pros & Cons

### Pros
*   **Robust to Sleeping Runtimes:** Long polling eliminates the problem of missing webhook payloads during container cold starts.
*   **Idempotency Protection:** The combined SQLite and Sheets check prevents redundant LLM calls and duplicate rows while remaining responsive to style configuration changes.
*   **Adaptive Persona (Style Memory):** Adapts to different users and house styles automatically.
*   **Self-Correcting LLM Loop:** If the LLM generates bad JSON or long tweets, the agent automatically retries with corrective error messages.

### Cons
*   **SQLite Volume Dependency:** Requires a persistent docker volume to retain history between container recreations.
*   **Synchronous Scraping Blocking:** Parsing heavy PDFs takes time; handled via python threads to prevent bot blocking.
