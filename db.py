import sqlite3
import os

DB_PATH = os.environ.get("DATABASE_PATH", "agent_data.db")

def init_db():
    # Make sure parent directory exists if DB_PATH is in a subdirectory
    db_dir = os.path.dirname(DB_PATH)
    if db_dir and not os.path.exists(db_dir):
        os.makedirs(db_dir, exist_ok=True)
        
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    
    # Table for user styles
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS user_styles (
        user_id INTEGER PRIMARY KEY,
        style_prompt TEXT NOT NULL
    )
    """)
    
    # Table for tracking processed content to prevent duplicates
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS processed_content (
        user_id INTEGER,
        source_identifier TEXT,
        style_prompt TEXT,
        processed_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        PRIMARY KEY (user_id, source_identifier)
    )
    """)
    
    conn.commit()
    conn.close()

def get_user_style(user_id: int) -> str:
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    cursor.execute("SELECT style_prompt FROM user_styles WHERE user_id = ?", (user_id,))
    row = cursor.fetchone()
    conn.close()
    return row[0] if row else ""

def set_user_style(user_id: int, style_prompt: str):
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    cursor.execute("""
    INSERT INTO user_styles (user_id, style_prompt)
    VALUES (?, ?)
    ON CONFLICT(user_id) DO UPDATE SET style_prompt = excluded.style_prompt
    """, (user_id, style_prompt))
    conn.commit()
    conn.close()

def is_duplicate(user_id: int, source_identifier: str, current_style_prompt: str) -> bool:
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    cursor.execute(
        "SELECT style_prompt FROM processed_content WHERE user_id = ? AND source_identifier = ?",
        (user_id, source_identifier)
    )
    row = cursor.fetchone()
    conn.close()
    if row:
        stored_style = row[0]
        # It's a duplicate only if the style hasn't changed
        return stored_style == current_style_prompt
    return False

def mark_as_processed(user_id: int, source_identifier: str, style_prompt: str):
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    cursor.execute("""
    INSERT INTO processed_content (user_id, source_identifier, style_prompt)
    VALUES (?, ?, ?)
    ON CONFLICT(user_id, source_identifier) DO UPDATE SET style_prompt = excluded.style_prompt
    """, (user_id, source_identifier, style_prompt))
    conn.commit()
    conn.close()
