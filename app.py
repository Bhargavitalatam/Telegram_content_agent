import os
import json
import base64
import logging
import hashlib
import tempfile
import asyncio
import threading
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer
from concurrent.futures import ThreadPoolExecutor

import requests
import gspread
import trafilatura
from markitdown import MarkItDown

from telegram import Update
from telegram.ext import ApplicationBuilder, CommandHandler, MessageHandler, filters, ContextTypes

import db
from llm_client import LLMClient

# Setup logging
logging.basicConfig(
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    level=logging.INFO
)
logger = logging.getLogger(__name__)

# Load configurations
TELEGRAM_BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN")
GOOGLE_SHEET_NAME = os.environ.get("GOOGLE_SHEET_NAME", "Telegram Content Agent")
GOOGLE_SHEET_ID = os.environ.get("GOOGLE_SHEET_ID")
HEALTH_PORT = int(os.environ.get("PORT", "8080"))

# Thread pool executor for blocking operations
executor = ThreadPoolExecutor(max_workers=5)
llm_client = LLMClient()

# Helper: Google Sheets Authentication
def get_gspread_client():
    creds_b64 = os.environ.get("GOOGLE_SHEETS_CREDENTIALS_B64")
    creds_json = os.environ.get("GOOGLE_SHEETS_CREDENTIALS_JSON")
    
    if creds_b64:
        try:
            creds_dict = json.loads(base64.b64decode(creds_b64).decode('utf-8'))
            return gspread.service_account_from_dict(creds_dict)
        except Exception as e:
            logger.error(f"Error loading credentials from GOOGLE_SHEETS_CREDENTIALS_B64: {e}")
            
    if creds_json:
        try:
            if os.path.exists(creds_json):
                return gspread.service_account(filename=creds_json)
            else:
                creds_dict = json.loads(creds_json)
                return gspread.service_account_from_dict(creds_dict)
        except Exception as e:
            logger.error(f"Error loading credentials from GOOGLE_SHEETS_CREDENTIALS_JSON: {e}")
            
    if os.path.exists("credentials.json"):
        try:
            return gspread.service_account(filename="credentials.json")
        except Exception as e:
            logger.error(f"Error loading local credentials.json: {e}")
            
    raise ValueError("No Google Sheets credentials provided. Please set GOOGLE_SHEETS_CREDENTIALS_B64 or GOOGLE_SHEETS_CREDENTIALS_JSON.")

# Helper: Get or create the worksheet
def get_worksheet(spreadsheet) -> gspread.Worksheet:
    try:
        return spreadsheet.worksheet("Content")
    except gspread.exceptions.WorksheetNotFound:
        headers = [
            "SourceIdentifier",
            "SubmissionTimestamp",
            "ContentType",
            "LLMTitle",
            "Rationale",
            "Category",
            "X_Variant",
            "LinkedIn_Variant"
        ]
        logger.info("Worksheet 'Content' not found. Creating a new one.")
        worksheet = spreadsheet.add_worksheet("Content", rows=1000, cols=len(headers))
        worksheet.append_row(headers)
        return worksheet

# Helper: Exponential backoff wrapper
def retry_api_call(func, *args, max_retries=5, base_delay=2, max_delay=30, **kwargs):
    for attempt in range(max_retries):
        try:
            return func(*args, **kwargs)
        except Exception as e:
            err_str = str(e).lower()
            # Retry on rate limits (429), quota limits, or network connectivity issues
            is_retriable = any(
                term in err_str 
                for term in ["429", "quota", "too many requests", "503", "502", "connection", "timeout", "socket"]
            )
            
            if attempt == max_retries - 1:
                logger.error(f"API call failed after max retries: {e}")
                raise e
                
            delay = min(base_delay * (2 ** attempt) + (attempt * 0.5), max_delay)
            logger.warning(f"API call failed: {e}. Retrying in {delay:.2f} seconds (Attempt {attempt+1}/{max_retries})...")
            import time
            time.sleep(delay)
    raise RuntimeError("API call failed after max retries")

# Sheets operations
def check_duplicate_in_sheet(identifier: str) -> bool:
    try:
        gc = get_gspread_client()
        if GOOGLE_SHEET_ID:
            spreadsheet = gc.open_by_key(GOOGLE_SHEET_ID)
        else:
            spreadsheet = gc.open(GOOGLE_SHEET_NAME)
        worksheet = get_worksheet(spreadsheet)
        existing = worksheet.col_values(1)[1:] # Skip header
        return identifier in existing
    except Exception as e:
        logger.error(f"Error checking duplicate in sheet: {e}")
        # If sheet check fails, we fallback to false so we don't block processing, or raise
        raise e

def write_to_sheet_sync(row_data: list):
    gc = get_gspread_client()
    if GOOGLE_SHEET_ID:
        spreadsheet = gc.open_by_key(GOOGLE_SHEET_ID)
    else:
        spreadsheet = gc.open(GOOGLE_SHEET_NAME)
    worksheet = get_worksheet(spreadsheet)
    worksheet.append_row(row_data)

# Content extraction operations
def run_trafilatura(url: str) -> str:
    downloaded = trafilatura.fetch_url(url)
    if not downloaded:
        raise ValueError("Could not download the webpage. Please verify the URL.")
    extracted = trafilatura.extract(downloaded)
    if not extracted:
        raise ValueError("Could not extract main article content from the webpage.")
    return extracted

def run_markitdown(file_path: str) -> str:
    md = MarkItDown()
    result = md.convert(file_path)
    if not result or not result.text_content:
        raise ValueError("Could not convert PDF to Markdown.")
    return result.text_content

# Check if a text string is a single valid URL
def is_single_url(text: str) -> bool:
    text = text.strip()
    if ' ' in text or '\n' in text:
        return False
    import urllib.parse
    try:
        result = urllib.parse.urlparse(text)
        return all([result.scheme, result.netloc])
    except Exception:
        return False

# Telegram bot command handlers
async def start_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    welcome_text = (
        "👋 Welcome to the **Multi-Format Telegram Content Agent**!\n\n"
        "Send me any of the following to generate optimized drafts for X and LinkedIn:\n"
        "1. 📝 **Plain Text:** Directly send your thoughts or post drafts.\n"
        "2. 🔗 **Web URL:** Send a single link to pull and summarize the article.\n"
        "3. 📄 **PDF Document:** Upload a PDF to parse and digest it.\n\n"
        "⚙️ **Commands:**\n"
        "• `/setstyle <style description>` - Define a persistent house style memory (e.g. `/setstyle Witty, casual, use emojis`)\n"
        "• `/start` - Show this welcome message"
    )
    await update.message.reply_text(welcome_text, parse_mode="Markdown")

async def setstyle_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    style_text = " ".join(context.args).strip()
    
    if not style_text:
        await update.message.reply_text(
            "⚠️ Please specify a style guide description.\n"
            "Example: `/setstyle Witty, informal, always include one emoji`"
        )
        return
        
    db.set_user_style(user_id, style_text)
    await update.message.reply_text(f"✅ House style preference saved successfully:\n\"{style_text}\"")

# Main message processor
async def message_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    
    # 1. Determine Content Type and Initial Data
    content_type = ""
    source_content = ""
    
    # Check for document first
    if update.message.document:
        doc = update.message.document
        if doc.mime_type != "application/pdf":
            await update.message.reply_text("⚠️ Only PDF documents are supported.")
            return
        content_type = "pdf"
        # Download will happen in the processing phase
    elif update.message.text:
        text_content = update.message.text.strip()
        if is_single_url(text_content):
            content_type = "url"
            source_content = text_content
        else:
            content_type = "text"
            source_content = text_content
    else:
        await update.message.reply_text("⚠️ Unrecognized format. Please send plain text, a URL link, or a PDF document.")
        return

    # 2. Retrieve Stored User Style
    current_style = db.get_user_style(user_id)
    
    # 3. Generate preliminary SourceIdentifier (for text/URL, we can compute it now; for PDF, we need the extracted text)
    source_identifier = ""
    if content_type == "url":
        source_identifier = source_content
    elif content_type == "text":
        source_identifier = hashlib.sha256(source_content.encode('utf-8')).hexdigest()

    # 4. Check for duplicates if we already know the source_identifier
    loop = asyncio.get_event_loop()
    if source_identifier:
        # SQLite check
        if db.is_duplicate(user_id, source_identifier, current_style):
            await update.message.reply_text("ℹ️ This content is a duplicate and has already been processed with your active style.")
            return
            
        # Google Sheet check
        try:
            is_dup_sheet = await loop.run_in_executor(
                executor,
                retry_api_call,
                check_duplicate_in_sheet,
                source_identifier
            )
            if is_dup_sheet and db.is_duplicate(user_id, source_identifier, current_style):
                await update.message.reply_text("ℹ️ This content is a duplicate and exists in Google Sheets under the same style.")
                return
        except Exception as e:
            logger.error(f"Google sheet duplicate check failed: {e}")

    # 5. Extract Content / Download if PDF
    processing_status = await update.message.reply_text("⏳ Processing content Ingestion & Extraction...")
    
    extracted_text = ""
    try:
        if content_type == "text":
            extracted_text = source_content
        elif content_type == "url":
            extracted_text = await loop.run_in_executor(
                executor,
                retry_api_call,
                run_trafilatura,
                source_content
            )
        elif content_type == "pdf":
            # Download PDF file safely
            pdf_file = await doc.get_file()
            # Generate a temporary file path
            temp_dir = tempfile.gettempdir()
            local_pdf_path = os.path.join(temp_dir, f"{doc.file_id}.pdf")
            await pdf_file.download_to_drive(local_pdf_path)
            
            try:
                # Convert PDF to markdown
                extracted_text = await loop.run_in_executor(
                    executor,
                    run_markitdown,
                    local_pdf_path
                )
            finally:
                # Clean up local file
                if os.path.exists(local_pdf_path):
                    os.remove(local_pdf_path)
                    
            # Compute SourceIdentifier based on extracted text hash
            source_identifier = hashlib.sha256(extracted_text.encode('utf-8')).hexdigest()
            
            # Since PDF source identifier was just computed, check duplicates now
            if db.is_duplicate(user_id, source_identifier, current_style):
                await processing_status.edit_text("ℹ️ This content is a duplicate and has already been processed with your active style.")
                return
                
            try:
                is_dup_sheet = await loop.run_in_executor(
                    executor,
                    retry_api_call,
                    check_duplicate_in_sheet,
                    source_identifier
                )
                if is_dup_sheet and db.is_duplicate(user_id, source_identifier, current_style):
                    await processing_status.edit_text("ℹ️ This content is a duplicate and exists in Google Sheets under the same style.")
                    return
            except Exception as e:
                logger.error(f"Google sheet duplicate check for PDF failed: {e}")
                
    except Exception as e:
        logger.error(f"Extraction failed: {e}")
        await processing_status.edit_text(f"❌ Extraction failed: {str(e)}")
        return

    # 6. Call LLM for generation
    await processing_status.edit_text("🤖 Synthesizing content strategy and writing drafts...")
    try:
        llm_response = await loop.run_in_executor(
            executor,
            llm_client.generate_content,
            extracted_text,
            current_style
        )
    except Exception as e:
        logger.error(f"LLM generation failed: {e}")
        await processing_status.edit_text(f"❌ LLM Generation failed: {str(e)}")
        return

    # 7. Write to Google Sheets
    await processing_status.edit_text("📊 Logging structured data to Google Sheets...")
    submission_timestamp = datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
    row_data = [
        source_identifier,
        submission_timestamp,
        content_type,
        llm_response["title"],
        llm_response["rationale"],
        llm_response["category"],
        llm_response["variants"]["x_post"],
        llm_response["variants"]["linkedin_post"]
    ]
    
    try:
        await loop.run_in_executor(
            executor,
            retry_api_call,
            write_to_sheet_sync,
            row_data
        )
    except Exception as e:
        logger.error(f"Google Sheet append failed: {e}")
        await processing_status.edit_text(f"❌ Google Sheet write failed: {str(e)}")
        return

    # 8. Update SQLite processed_content
    db.mark_as_processed(user_id, source_identifier, current_style)

    # 9. Formulate Success Response to user
    style_indicator = f"\n🎨 **Applied Style:** \"{current_style}\"" if current_style else ""
    success_msg = (
        f"✅ **Success! Content processed and logged.**\n"
        f"📂 **Category:** {llm_response['category']}\n"
        f"🏷️ **Title:** {llm_response['title']}\n"
        f"📝 **Rationale:** {llm_response['rationale']}{style_indicator}\n\n"
        f"🐦 **X Variant (Twitter):**\n"
        f"_{llm_response['variants']['x_post']}_\n\n"
        f"💼 **LinkedIn Variant:**\n"
        f"_{llm_response['variants']['linkedin_post']}_"
    )
    await processing_status.delete()
    await update.message.reply_text(success_msg, parse_mode="Markdown")

# Background Health Server definition
class HealthCheckHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == '/health':
            self.send_response(200)
            self.send_header('Content-type', 'application/json')
            self.end_headers()
            self.wfile.write(b'{"status": "healthy"}')
        else:
            self.send_response(404)
            self.end_headers()
            
    def log_message(self, format, *args):
        # Suppress logging health check calls to prevent docker logs spam
        pass

def start_health_server(port):
    try:
        server = HTTPServer(('0.0.0.0', port), HealthCheckHandler)
        logger.info(f"Health check server listening on port {port}")
        server.serve_forever()
    except Exception as e:
        logger.error(f"Failed to start health check server: {e}")

# Application Entry Point
def main():
    # Initialize SQLite database
    db.init_db()
    
    # Start healthcheck server in a background daemon thread
    health_thread = threading.Thread(target=start_health_server, args=(HEALTH_PORT,), daemon=True)
    health_thread.start()
    
    # Verify Telegram Bot Token
    if not TELEGRAM_BOT_TOKEN:
        logger.error("TELEGRAM_BOT_TOKEN environment variable is missing. Exiting.")
        return
        
    # Start Telegram Bot Long Polling
    logger.info("Initializing Telegram Bot...")
    app = ApplicationBuilder().token(TELEGRAM_BOT_TOKEN).build()
    
    # Register handlers
    app.add_handler(CommandHandler("start", start_handler))
    app.add_handler(CommandHandler("setstyle", setstyle_handler))
    
    # Handler for documents (PDF) and messages
    app.add_handler(MessageHandler(filters.TEXT | filters.Document.ALL, message_handler))
    
    logger.info("Starting Telegram Bot Long Polling...")
    app.run_polling()

if __name__ == '__main__':
    main()
