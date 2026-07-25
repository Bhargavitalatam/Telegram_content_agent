# Project Questionnaire: Multi-Format Telegram Content Agent

This document contains answers to the technical questions regarding deployment, reliability, style guide persistence, and idempotency logic.

---

### 1. Explain your choice between long-polling and webhooks for the Telegram bot, considering your deployment environment and the potential for cold starts.

I chose **long polling** because my deployment environment on free-tier hosting platforms (such as Render or Fly.io) has characteristics where containers idle and go to sleep after 15–30 minutes of inactivity. 

*   **The Webhook Constraint:** When using webhooks, the Telegram server initiates an HTTP POST request to the container. If the container is cold-starting, the request will time out before the container boots up. Telegram does not guarantee retries for timed-out webhooks, meaning messages sent during the boot period are lost forever.
*   **The Long Polling Benefit:** In long polling, the container initiates the request. When the container wakes up, it actively pulls all queued messages from the Telegram Bot API. This ensures that no incoming posts, URLs, or documents are ever dropped or lost, providing a much higher degree of resilience on sleeping free-tier hosting servers.

---

### 2. Compare the reliability of the different LLM backends you integrated in generating valid, structured JSON. What strategies did you use to handle malformed outputs?

The local Ollama model (e.g. Llama 3.1) was **less** reliable than the cloud APIs (Groq and Google Gemini) in consistently outputting valid, schema-compliant JSON. Ollama would occasionally wrap its output in Markdown blocks (such as ` ```json ` tags) or add introductory text.

To handle errors and ensure system resilience, I implemented three strategies:
1.  **JSON Format Constraints:** Formulated schema-constrained system prompts. For Ollama and Groq, the requests enable JSON format mode (`"format": "json"` for Ollama, `"response_format": {"type": "json_object"}` for Groq). For Gemini, we pass `"responseMimeType": "application/json"`.
2.  **Corrective Parsing:** Created a string-cleaning routine to strip out any markdown block wraps (like ` ```json ` or ` ``` `) from the LLM content before running `json.loads`.
3.  **Corrective Feedback Retry Loop:** Added a validator checking all keys (`title`, `rationale`, `category`, `variants.x_post`, `variants.linkedin_post`) and variant length constraints (X tweet <= 280 characters). If validation fails, a retry handler catches the exception, attaches the validation error log to the prompt, and queries the LLM again up to 3 times to let it correct itself.

---

### 3. Describe your implementation for ensuring idempotent writes to Google Sheets. What are the trade-offs of your approach?

I implemented idempotency by combining local SQLite checks and Google Sheets column queries:
*   **Content Identification:** When content arrives, a unique `SourceIdentifier` is resolved (the raw URL for web links, or a SHA-256 hash of the extracted Markdown text for text/PDF files).
*   **Duplicate Validation:** Before logging, the bot fetches the first column of the Google Sheet containing all processed identifiers. It also queries SQLite to verify if the content has already been processed under the *current active user style guide*.
*   **Style Modification Handling:** If the user updates their style (using `/setstyle`), the request is treated as a new draft variant. The bot permits a new row generation and updates the style state in SQLite.

**Trade-offs:**
*   **Pros:** It is simple, requires zero external database services, and is extremely robust at handling style guide updates.
*   **Cons:** Fetching the entire `SourceIdentifier` column from the Google Sheet takes $O(N)$ cells over the API, which works fast for datasets up to ~1000 rows but consumes API read quota and delays response times as the sheet grows. For large-scale datasets, it is better to offload this uniqueness check to a central database table with unique constraint indexes.

---

### 4. Discuss the design of the persistent style memory. Why did you choose your storage solution (e.g., SQLite vs. a 'Config' tab in Google Sheets)?

I chose to store the style memory in **SQLite** because of its transactional reliability, simplicity, and zero network latency.

*   **Network Latency & Quota Conservation:** Storing user preferences inside a 'Config' tab in Google Sheets would require additional API read operations on every message. This increases latency and consumes Google Sheets API quotas.
*   **Decoupled Complexity:** A SQLite database running inside the Docker container is completely local, handles concurrent reads and writes, and operates instantly without dependency on cloud network availability.
*   **Considered Alternative:** An alternative I considered was storing style templates inside a Google Sheets 'Config' worksheet. While this would offer a user-editable configuration panel inside the sheet UI, the trade-off of higher API latencies and rate-limit risks outweighed the benefits.

---

### 5. Which free-tier limitation (e.g., LLM rate limits, hosting cold starts, Sheets API quota) do you believe is the most likely bottleneck for this system at scale?

The most significant bottleneck at scale is likely to be the **Google Sheets API quota** (which is limited to 100 requests per minute per project).

*   **Mitigation Strategy:** To mitigate this bottleneck under high concurrent usage:
    1.  **Buffered Writing:** Rather than appending rows immediately on every message, store the generated copy drafts inside the local SQLite database.
    2.  **Batch Appends:** Set up a cron timer or background job that performs a single batch write (e.g., `append_rows()`) every few minutes, writing multiple records in a single API call to minimize quota consumption.
