import os
import re
import tempfile
from telegram import Update
from telegram.ext import (
    ApplicationBuilder,
    CommandHandler,
    MessageHandler,
    ContextTypes,
    filters
)

from src.config import config
from src.db import db
from src.extractors.text_extractor import extract_text_content
from src.extractors.url_extractor import extract_url_content
from src.extractors.pdf_extractor import extract_pdf_content
from src.llm.client import llm_client
from src.sheets import sheets_writer

async def start_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handler for /start command."""
    welcome_text = (
        "👋 **Welcome to Content Team Agent!**\n\n"
        "I am your multi-format content ingestion bot. Send me text, links, or PDF files, "
        "and I will generate platform-optimized social media drafts (X and LinkedIn) "
        "and log them into Google Sheets.\n\n"
        "📌 **Available Commands:**\n"
        "• `/start` - Show this welcome message\n"
        "• `/setstyle <instructions>` - Set custom tone/style guide (e.g. `/setstyle Be witty and technical`)\n\n"
        "🚀 Send or forward any message, link, or document to get started!"
    )
    await update.message.reply_text(welcome_text, parse_mode="Markdown")

async def setstyle_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handler for /setstyle command."""
    user_id = update.effective_user.id
    style_text = " ".join(context.args).strip() if context.args else ""

    if not style_text:
        current_style = db.get_user_style(user_id)
        if current_style:
            reply = f"✨ Your current style guide is:\n`{current_style}`\n\nTo update it, type `/setstyle <new style description>`."
        else:
            reply = "⚠️ Please provide a style description. Example:\n`/setstyle Write in a witty, professional tone with emojis.`"
        await update.message.reply_text(reply, parse_mode="Markdown")
        return

    # Save to SQLite database
    db.set_user_style(user_id, style_text)
    confirmation = (
        f"✅ **Style preference saved!**\n\n"
        f"**Style Guide:** `{style_text}`\n\n"
        f"All future content generations will apply this style guide."
    )
    await update.message.reply_text(confirmation, parse_mode="Markdown")

async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Primary message handler for text and URLs."""
    if not update.message or not update.message.text:
        return

    text = update.message.text.strip()
    user_id = update.effective_user.id
    user_style = db.get_user_style(user_id)

    # Check if message is a URL
    url_pattern = re.compile(r'https?://[^\s]+')
    url_match = url_pattern.search(text)

    await update.message.reply_text("🔄 Processing your content...", parse_mode="Markdown")

    if url_match:
        target_url = url_match.group(0)
        content_type = "url"
        extracted_content, source_identifier = extract_url_content(target_url)
    else:
        content_type = "text"
        extracted_content, source_identifier = extract_text_content(text)

    # Check for duplicate entry before calling LLM
    if sheets_writer.is_duplicate_in_sheet(source_identifier, user_style):
        await update.message.reply_text("⚠️ This content has already been processed and logged. Skipping duplicate entry.")
        return

    # Generate LLM content drafts
    llm_output = llm_client.generate_content_drafts(extracted_content, content_type, user_style)

    # Log to Google Sheets
    sheets_writer.append_row(user_id, source_identifier, content_type, llm_output, user_style)

    # Format response for user
    response_msg = (
        f"✅ **Content Processed & Logged!**\n\n"
        f"📌 **Title:** {llm_output['title']}\n"
        f"🏷️ **Category:** {llm_output['category']}\n"
        f"💡 **Rationale:** {llm_output['rationale']}\n\n"
        f"📱 **X (Twitter) Draft ({len(llm_output['x_variant'])} chars):**\n{llm_output['x_variant']}\n\n"
        f"💼 **LinkedIn Draft:**\n{llm_output['linkedin_variant']}"
    )
    await update.message.reply_text(response_msg, parse_mode="Markdown")

async def handle_document(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handler for document/PDF uploads."""
    if not update.message or not update.message.document:
        return

    doc = update.message.document
    mime_type = doc.mime_type or ""
    file_name = doc.file_name or "document.pdf"

    if "pdf" not in mime_type.lower() and not file_name.lower().endswith(".pdf"):
        await update.message.reply_text("⚠️ Please upload a valid PDF document.")
        return

    user_id = update.effective_user.id
    user_style = db.get_user_style(user_id)

    await update.message.reply_text("📄 Downloading and converting PDF with MarkItDown...", parse_mode="Markdown")

    with tempfile.TemporaryDirectory() as tmp_dir:
        file_path = os.path.join(tmp_dir, file_name)
        telegram_file = await context.bot.get_file(doc.file_id)
        await telegram_file.download_to_drive(file_path)

        extracted_content, source_identifier = extract_pdf_content(file_path)

    content_type = "pdf"

    # Check for duplicate entry
    if sheets_writer.is_duplicate_in_sheet(source_identifier, user_style):
        await update.message.reply_text("⚠️ This PDF document has already been logged. Skipping duplicate entry.")
        return

    # Generate LLM content drafts
    llm_output = llm_client.generate_content_drafts(extracted_content, content_type, user_style)

    # Log to Google Sheets
    sheets_writer.append_row(user_id, source_identifier, content_type, llm_output, user_style)

    response_msg = (
        f"✅ **PDF Content Processed & Logged!**\n\n"
        f"📌 **Title:** {llm_output['title']}\n"
        f"🏷️ **Category:** {llm_output['category']}\n"
        f"💡 **Rationale:** {llm_output['rationale']}\n\n"
        f"📱 **X Draft:**\n{llm_output['x_variant']}\n\n"
        f"💼 **LinkedIn Draft:**\n{llm_output['linkedin_variant']}"
    )
    await update.message.reply_text(response_msg, parse_mode="Markdown")

def build_application():
    """Build python-telegram-bot application instance."""
    token = config.TELEGRAM_BOT_TOKEN
    if not token or token.startswith("123456789"):
        token = "MOCK_TOKEN_FOR_TESTING"
        
    app = ApplicationBuilder().token(token).build()

    app.add_handler(CommandHandler("start", start_command))
    app.add_handler(CommandHandler("setstyle", setstyle_command))
    app.add_handler(MessageHandler(filters.TEXT & (~filters.COMMAND), handle_message))
    app.add_handler(MessageHandler(filters.Document.ALL, handle_document))

    return app
