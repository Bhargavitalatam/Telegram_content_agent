import os
import unittest
import hashlib
import json
import db
import llm_client

class TestAgent(unittest.TestCase):
    def setUp(self):
        # Use a temporary database for testing
        os.environ["DATABASE_PATH"] = "test_agent_data.db"
        db.DB_PATH = "test_agent_data.db"
        db.init_db()

    def tearDown(self):
        # Remove the temporary database
        if os.path.exists("test_agent_data.db"):
            os.remove("test_agent_data.db")

    def test_database_style_memory(self):
        user_id = 999
        style = "Write in the style of a pirate"
        
        # Test initial style is empty
        self.assertEqual(db.get_user_style(user_id), "")
        
        # Set and get style
        db.set_user_style(user_id, style)
        self.assertEqual(db.get_user_style(user_id), style)

    def test_database_duplicates(self):
        user_id = 123
        source_id = "https://example.com/article"
        style = "pirate"
        
        # Initially not a duplicate
        self.assertFalse(db.is_duplicate(user_id, source_id, style))
        
        # Mark as processed
        db.mark_as_processed(user_id, source_id, style)
        
        # Now it is a duplicate
        self.assertTrue(db.is_duplicate(user_id, source_id, style))
        
        # Under a different style, it is NOT a duplicate
        self.assertFalse(db.is_duplicate(user_id, source_id, "haiku"))

    def test_json_cleaning(self):
        dirty_json = "```json\n{\"title\": \"Test\"}\n```"
        cleaned = llm_client.clean_json_string(dirty_json)
        self.assertEqual(cleaned, "{\"title\": \"Test\"}")

    def test_json_validation_valid(self):
        valid_dict = {
            "title": "A Compelling Title",
            "rationale": "A good rationale.",
            "category": "Technology",
            "variants": {
                "x_post": "Short punchy tweet.",
                "linkedin_post": "Longer professional LinkedIn post."
            }
        }
        # Should not raise any exception
        llm_client.validate_content_json(valid_dict)

    def test_json_validation_invalid_missing_field(self):
        invalid_dict = {
            "title": "A Compelling Title",
            "rationale": "A good rationale.",
            "variants": {
                "x_post": "Short punchy tweet.",
                "linkedin_post": "Longer professional LinkedIn post."
            }
        }
        with self.assertRaises(ValueError):
            llm_client.validate_content_json(invalid_dict)

    def test_json_validation_invalid_x_length(self):
        invalid_dict = {
            "title": "A Compelling Title",
            "rationale": "A good rationale.",
            "category": "Technology",
            "variants": {
                "x_post": "x" * 281, # Over 280 chars
                "linkedin_post": "Longer professional LinkedIn post."
            }
        }
        with self.assertRaises(ValueError):
            llm_client.validate_content_json(invalid_dict)

if __name__ == '__main__':
    unittest.main()
