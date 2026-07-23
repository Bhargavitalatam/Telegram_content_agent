import sqlite3
import os
import time
from pathlib import Path
from src.config import config

class Database:
    def __init__(self, db_path: str = None):
        self.db_path = db_path or config.DATABASE_PATH
        # Ensure parent directory exists
        Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        self.init_db()

    def get_connection(self):
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def init_db(self):
        conn = self.get_connection()
        try:
            cursor = conn.cursor()
            # Table for storing persistent user style memory
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS user_styles (
                    user_id INTEGER PRIMARY KEY,
                    style_prompt TEXT NOT NULL,
                    updated_at REAL NOT NULL
                )
            """)
            # Table for local tracking of processed content for deduplication
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS processed_content (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL,
                    source_identifier TEXT NOT NULL,
                    content_type TEXT NOT NULL,
                    style_prompt TEXT NOT NULL,
                    processed_at REAL NOT NULL,
                    UNIQUE(source_identifier, style_prompt)
                )
            """)
            conn.commit()
        finally:
            conn.close()


    def get_user_style(self, user_id: int) -> str | None:
        """Fetch saved style guide for a Telegram user_id."""
        conn = self.get_connection()
        try:
            cursor = conn.cursor()
            cursor.execute("SELECT style_prompt FROM user_styles WHERE user_id = ?", (user_id,))
            row = cursor.fetchone()
            return row["style_prompt"] if row else None
        finally:
            conn.close()

    def set_user_style(self, user_id: int, style_prompt: str):
        """Save or update style guide for a Telegram user_id."""
        conn = self.get_connection()
        try:
            cursor = conn.cursor()
            cursor.execute("""
                INSERT INTO user_styles (user_id, style_prompt, updated_at)
                VALUES (?, ?, ?)
                ON CONFLICT(user_id) DO UPDATE SET
                    style_prompt = excluded.style_prompt,
                    updated_at = excluded.updated_at
            """, (user_id, style_prompt, time.time()))
            conn.commit()
        finally:
            conn.close()

    def is_duplicate(self, source_identifier: str, style_prompt: str = "") -> bool:
        """Check if source identifier was processed with the same style prompt."""
        conn = self.get_connection()
        try:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT 1 FROM processed_content WHERE source_identifier = ? AND style_prompt = ?",
                (source_identifier, style_prompt or "")
            )
            return cursor.fetchone() is not None
        finally:
            conn.close()

    def record_processed(self, user_id: int, source_identifier: str, content_type: str, style_prompt: str = ""):
        """Record content processing entry for local idempotency cache."""
        conn = self.get_connection()
        try:
            cursor = conn.cursor()
            cursor.execute("""
                INSERT OR REPLACE INTO processed_content 
                (user_id, source_identifier, content_type, style_prompt, processed_at)
                VALUES (?, ?, ?, ?, ?)
            """, (user_id, source_identifier, content_type, style_prompt or "", time.time()))
            conn.commit()
        finally:
            conn.close()


db = Database()
