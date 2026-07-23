import unittest
import os
import shutil
import tempfile
from src.db import Database
from src.extractors.text_extractor import extract_text_content
from src.extractors.url_extractor import extract_url_content
from src.extractors.pdf_extractor import extract_pdf_content
from src.llm.prompts import build_user_prompt
from src.llm.client import LLMClient
from src.sheets import REQUIRED_HEADERS, SheetsWriter

class TestContentAgent(unittest.TestCase):

    def setUp(self):
        self.tmp_dir = tempfile.mkdtemp()
        self.db_path = os.path.join(self.tmp_dir, "test_memory.db")
        self.db = Database(self.db_path)

    def tearDown(self):
        shutil.rmtree(self.tmp_dir, ignore_errors=True)

    def test_database_style_memory(self):
        user_id = 12345
        self.assertIsNone(self.db.get_user_style(user_id))
        
        style = "Write in the style of a pirate."
        self.db.set_user_style(user_id, style)
        self.assertEqual(self.db.get_user_style(user_id), style)

    def test_database_deduplication(self):
        user_id = 12345
        src_id = "https://example.com/article"
        style = "Standard"

        self.assertFalse(self.db.is_duplicate(src_id, style))
        self.db.record_processed(user_id, src_id, "url", style)
        self.assertTrue(self.db.is_duplicate(src_id, style))

    def test_extractors(self):
        # Text
        text, text_id = extract_text_content("AI is transforming software development.")
        self.assertTrue(text_id.startswith("text_"))
        self.assertEqual(text, "AI is transforming software development.")

        # URL
        url = "https://example.com"
        extracted_url_text, url_id = extract_url_content(url)
        self.assertEqual(url_id, url)
        self.assertTrue(len(extracted_url_text) > 0)

    def test_llm_json_validation(self):
        llm = LLMClient()
        valid_json_text = '''
        {
          "title": "AI in 2026",
          "rationale": "Great read on modern AI.",
          "category": "Technology",
          "variants": {
            "x_post": "AI is changing everything fast!",
            "linkedin_post": "Comprehensive analysis on AI transformation in 2026."
          }
        }
        '''
        parsed = llm._parse_and_validate_json(valid_json_text)
        self.assertIsNotNone(parsed)
        self.assertEqual(parsed["title"], "AI in 2026")
        self.assertTrue(len(parsed["x_variant"]) <= 280)

    def test_required_headers(self):
        expected = [
            "SourceIdentifier",
            "SubmissionTimestamp",
            "ContentType",
            "LLMTitle",
            "Rationale",
            "Category",
            "X_Variant",
            "LinkedIn_Variant"
        ]
        self.assertEqual(REQUIRED_HEADERS, expected)

if __name__ == "__main__":
    unittest.main()
