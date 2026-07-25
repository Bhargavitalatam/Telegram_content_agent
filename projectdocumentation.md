# Project Documentation: Multi-Format Telegram Content Agent

This document provides a comprehensive end-to-end guide detailing the objective, implementation details, integration layers, and problem-solving approaches of the Multi-Format Telegram Content Agent.

---

## 📖 Project Objective
Social media content teams frequently handle source articles, whitepapers, and raw text drafts. Standardizing these formats and drafting unique variants for LinkedIn and X (Twitter) is a repetitive and time-consuming process.

The **Multi-Format Telegram Content Agent** automates this lifecycle. The agent allows team members to submit raw text, article links, or PDF reports directly through Telegram. The agent handles extracting the main text structure, evaluating it against the user's active house style memory, running constrained LLM copy generation, and writing the final structured results idempotently to a shared Google Sheet.

---

## 🎨 Tech Stack & Choices

*   **Runtime:** Python 3.10 (Slim Base)
*   **Telegram Bot Driver:** `python-telegram-bot` (v20+ Async)
*   **Web Scraper:** `trafilatura`
*   **PDF to Markdown Converter:** `microsoft/markitdown` (powered by `pdfminer.six`)
*   **Database Management:** SQLite (native Python engine)
*   **Spreadsheet Logging:** `gspread` (connecting to Google Sheets v4 API)
*   **LLM Connectivity:** Raw `requests` calls to Ollama Local endpoint, Groq Developer API, or Google Gemini Beta API.

### Tech Stack Justification
By building direct raw HTTP `requests` payloads for Groq and Gemini rather than forcing the installation of heavy proprietary SDKs, the project size remains minimal, dependency conflicts are eliminated, and execution reliability is maximized. Using `trafilatura` ensures that we do not waste LLM input tokens on HTML headers, navigation links, and footers. `markitdown` is chosen over simple PDF text extraction tools like `PyPDF2` because it converts document layout features (such as lists, headers, and tables) directly into semantic Markdown, preserving structural context for the LLM.

---

## 🔍 Key Modules & Integration Details

### 1. Persistent User Style Memory
The `/setstyle <prompt>` command writes to the SQLite database `user_styles` table. Before passing any text content to the LLM Client, the ingestion engine queries this table:
```python
current_style = db.get_user_style(user_id)
```
If a style exists, it is dynamically appended as an instruction inside the LLM system prompt:
```text
Apply the following style guide to the generated drafts:
{style_prompt}
```

### 2. Idempotency Flow
To avoid writing duplicate drafts to the Google Sheet, the bot verifies content uniqueness based on the calculated `SourceIdentifier`:
*   **Web URLs:** The raw URL string acts as the identifier.
*   **Text/PDF Content:** The identifier is the SHA-256 hash of the extracted Markdown text.

```python
source_identifier = hashlib.sha256(extracted_text.encode('utf-8')).hexdigest()
```

The bot queries both SQLite and Google Sheets. If the ID exists in Google Sheets, the SQLite table is inspected to determine if the user has changed their house style guide. If the guide is identical, the content is classified as a duplicate and ignored. If the style guide has changed, the write is treated as a new request variation, creating a new row in Google Sheets.

### 3. LLM Schema Constraints & Corrective Retries
To ensure that open-source models (like Llama 3.1 via Ollama) and cloud APIs consistently output the correct JSON structure, the system uses schema-constrained prompting combined with active validation.
The system prompt contains the following schema:
```json
{
  "title": "A concise title",
  "rationale": "An editorial explanation",
  "category": "A single category",
  "variants": {
    "x_post": "Optimized post under 280 characters",
    "linkedin_post": "Professional longer post"
  }
}
```

When the raw output is returned, the client cleans any markdown enclosures (e.g. ` ```json ` blocks), loads the dictionary, and runs validation checks (ensuring all keys are present, type-correct, and that `x_post` is <= 280 characters). If validation fails, the client triggers a corrective retry:
```python
feedback_msg = f"Your previous response was invalid. Error: {str(e)}. Please correct the JSON..."
current_user_content = f"{user_content}\n\n[Correction Required]: {feedback_msg}"
```
This loop runs up to 3 times, allowing the LLM to fix its own syntax or length errors.

---

## 🔄 Ingestion & Extraction Workflow

```mermaid
graph TD
    A[Telegram Message Inbound] --> B{Check Message Type}
    B -->|Document| C{Is PDF?}
    B -->|Text| D{Is URL?}
    
    C -->|No| E[Reply: Format Unsupported]
    C -->|Yes| F[Download File & Convert via MarkItDown]
    
    D -->|Yes| G[Fetch and Scrape via Trafilatura]
    D -->|No| H[Direct Pass-Through]
    
    F --> I[Calculate SHA-256 Hash]
    H --> I
    G --> J[Identifier = URL]
    
    I --> K{Uniqueness Check}
    J --> K
    
    K -->|Duplicate & Same Style| L[Notify User: Duplicate Ignored]
    K -->|New Content or Style Changed| M[Retrieve Active House Style]
    
    M --> N[Invoke LLM Client with Corrective Retries]
    N --> O[Write Rows to Google Sheet]
    O --> P[Record Processed state in SQLite]
    P --> Q[Reply to User with Completed Drafts]
```

---

## 📈 Advantages and Disadvantages

### Advantages
*   **Decoupled & Asynchronous Design:** Runs heavy extraction processes using Python thread executors, keeping the Telegram event loop responsive.
*   **Resilience to Cold Starts:** Long polling prevents lost updates on server sleep cycles.
*   **Robust Error Handling:** Protects against Google Sheets API rate-limiting via exponential backoff.
*   **Strict Layout Preservation:** Translates PDF report tables and structures into clean markdown.

### Disadvantages
*   **SQLite Storage Coupling:** If the SQLite DB database volume is not mapped, user style guidance and processed histories will be wiped on container rebuilds (solved by mapping SQLite file to a Docker volume).
*   **External Model Dependency:** Relies on the external LLM provider's capacity. Handled by supporting fallback provider choices (`LLM_PROVIDER=gemini` or `groq`).
