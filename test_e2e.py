import os
import sys
import unittest
import hashlib
import json
import tempfile
from unittest.mock import MagicMock, AsyncMock, patch

import db
import app
import llm_client

class TestEndToEnd(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        # Configure temporary SQLite database
        self.db_fd, self.db_path = tempfile.mkstemp()
        os.environ["DATABASE_PATH"] = self.db_path
        db.DB_PATH = self.db_path
        db.init_db()

        # Setup mock environment configurations
        os.environ["TELEGRAM_BOT_TOKEN"] = "mock_token"
        os.environ["GOOGLE_SHEET_NAME"] = "Test Sheet"
        os.environ["LLM_PROVIDER"] = "ollama"

    async def asyncTearDown(self):
        # Close database handle and delete temp file
        os.close(self.db_fd)
        if os.path.exists(self.db_path):
            os.remove(self.db_path)

    @patch("app.get_gspread_client")
    @patch("requests.post")
    async def test_text_ingestion_e2e(self, mock_post, mock_gspread):
        # 1. Mock LLM JSON output
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {
            "message": {
                "content": json.dumps({
                    "title": "Mock Title",
                    "rationale": "Mock Rationale",
                    "category": "Technology",
                    "variants": {
                        "x_post": "Short X tweet draft.",
                        "linkedin_post": "Professional LinkedIn post draft."
                    }
                })
            }
        }
        mock_post.return_value = mock_response

        # 2. Mock Google Sheets
        mock_sheet = MagicMock()
        mock_worksheet = MagicMock()
        mock_worksheet.col_values.return_value = []  # No duplicates initially
        mock_sheet.worksheet.return_value = mock_worksheet
        mock_gspread.return_value.open.return_value = mock_sheet

        # 3. Mock Telegram Update for plain text
        mock_update = MagicMock()
        mock_update.effective_user.id = 12345
        mock_update.message.text = "This is a plain text post about artificial intelligence."
        mock_update.message.document = None
        mock_update.message.reply_text = AsyncMock()

        # Mock context
        mock_context = MagicMock()

        # 4. Trigger message handler
        await app.message_handler(mock_update, mock_context)

        # 5. Assertions
        # Check that user style was requested from db
        style = db.get_user_style(12345)
        self.assertEqual(style, "")

        # Check that Google Sheet was appended to
        mock_worksheet.append_row.assert_called_once()
        row_data = mock_worksheet.append_row.call_args[0][0]
        
        # Check matching schema row content
        self.assertEqual(row_data[2], "text")  # ContentType
        self.assertEqual(row_data[3], "Mock Title")  # LLMTitle
        self.assertEqual(row_data[4], "Mock Rationale")  # Rationale
        self.assertEqual(row_data[5], "Technology")  # Category
        self.assertEqual(row_data[6], "Short X tweet draft.")  # X_Variant
        self.assertEqual(row_data[7], "Professional LinkedIn post draft.")  # LinkedIn_Variant

        # Verify identifier has been stored as processed in SQLite
        source_id = row_data[0]
        self.assertTrue(db.is_duplicate(12345, source_id, ""))

    @patch("app.get_gspread_client")
    @patch("requests.post")
    @patch("app.run_trafilatura")
    async def test_url_ingestion_e2e(self, mock_scrape, mock_post, mock_gspread):
        # 1. Mock Scraper return
        mock_scrape.return_value = "Scraped web page body content here."

        # 2. Mock LLM JSON output
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {
            "message": {
                "content": json.dumps({
                    "title": "URL Title",
                    "rationale": "URL Rationale",
                    "category": "AI",
                    "variants": {
                        "x_post": "X tweet for URL.",
                        "linkedin_post": "LinkedIn post for URL."
                    }
                })
            }
        }
        mock_post.return_value = mock_response

        # 3. Mock Google Sheets
        mock_sheet = MagicMock()
        mock_worksheet = MagicMock()
        mock_worksheet.col_values.return_value = []
        mock_sheet.worksheet.return_value = mock_worksheet
        mock_gspread.return_value.open.return_value = mock_sheet

        # 4. Mock Telegram Update for URL link
        mock_update = MagicMock()
        mock_update.effective_user.id = 12345
        mock_update.message.text = "https://example.com/blog-post"
        mock_update.message.document = None
        mock_update.message.reply_text = AsyncMock()

        # Mock context
        mock_context = MagicMock()

        # 5. Trigger message handler
        await app.message_handler(mock_update, mock_context)

        # 6. Assertions
        mock_worksheet.append_row.assert_called_once()
        row_data = mock_worksheet.append_row.call_args[0][0]
        
        self.assertEqual(row_data[0], "https://example.com/blog-post")  # SourceIdentifier is the URL
        self.assertEqual(row_data[2], "url")  # ContentType
        self.assertEqual(row_data[3], "URL Title")
        self.assertEqual(row_data[6], "X tweet for URL.")

        # Check duplicate check in SQLite works
        self.assertTrue(db.is_duplicate(12345, "https://example.com/blog-post", ""))

    @patch("app.get_gspread_client")
    @patch("requests.post")
    @patch("app.run_markitdown")
    async def test_duplicate_check_e2e(self, mock_markdown, mock_post, mock_gspread):
        # 1. Mock LLM output
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {
            "message": {
                "content": json.dumps({
                    "title": "Dup Title",
                    "rationale": "Dup Rationale",
                    "category": "Dup",
                    "variants": {
                        "x_post": "Short tweet.",
                        "linkedin_post": "LinkedIn post."
                    }
                })
            }
        }
        mock_post.return_value = mock_response

        # 2. Mock Google Sheets
        mock_sheet = MagicMock()
        mock_worksheet = MagicMock()
        mock_worksheet.col_values.return_value = []
        mock_sheet.worksheet.return_value = mock_worksheet
        mock_gspread.return_value.open.return_value = mock_sheet

        # 3. Mock Telegram Update for duplicate plain text
        mock_update = MagicMock()
        mock_update.effective_user.id = 55555
        mock_update.message.text = "Duplicate check content."
        mock_update.message.document = None
        mock_update.message.reply_text = AsyncMock()

        mock_context = MagicMock()

        # First ingestion
        await app.message_handler(mock_update, mock_context)
        self.assertEqual(mock_worksheet.append_row.call_count, 1)

        # Reset mocks
        mock_worksheet.append_row.reset_mock()
        mock_update.message.reply_text.reset_mock()

        # Second ingestion with the same content (Duplicate)
        await app.message_handler(mock_update, mock_context)

        # Verify that append_row was NOT called, and duplicate reply message was sent
        self.assertEqual(mock_worksheet.append_row.call_count, 0)
        mock_update.message.reply_text.assert_called_once_with(
            "ℹ️ This content is a duplicate and has already been processed with your active style."
        )

        # Third ingestion: change style first
        db.set_user_style(55555, "Write as a pirate")
        mock_update.message.reply_text.reset_mock()

        # Run again with new style
        await app.message_handler(mock_update, mock_context)
        
        # Verify it processed again (append_row is called) since style changed
        self.assertEqual(mock_worksheet.append_row.call_count, 1)

if __name__ == '__main__':
    unittest.main()
