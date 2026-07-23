import os
import json
import base64
from pathlib import Path
from dotenv import load_dotenv

# Load .env file if available
load_dotenv()

class Config:
    TELEGRAM_BOT_TOKEN: str = os.getenv("TELEGRAM_BOT_TOKEN", "")
    
    # Google Sheets Configuration
    GOOGLE_SHEETS_CREDENTIALS_B64: str = os.getenv("GOOGLE_SHEETS_CREDENTIALS_B64", "")
    GOOGLE_SHEETS_CREDENTIALS_JSON: str = os.getenv("GOOGLE_SHEETS_CREDENTIALS_JSON", "")
    GOOGLE_SHEET_ID: str = os.getenv("GOOGLE_SHEET_ID", "")
    WORKSHEET_NAME: str = os.getenv("WORKSHEET_NAME", "Content")
    
    # LLM Settings
    OLLAMA_BASE_URL: str = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434").rstrip('/')
    OLLAMA_MODEL: str = os.getenv("OLLAMA_MODEL", "llama3.1")
    
    # Fallback Cloud APIs
    GROQ_API_KEY: str = os.getenv("GROQ_API_KEY", "")
    GROQ_MODEL: str = os.getenv("GROQ_MODEL", "llama-3.1-70b-versatile")
    
    GEMINI_API_KEY: str = os.getenv("GEMINI_API_KEY", "")
    GEMINI_MODEL: str = os.getenv("GEMINI_MODEL", "gemini-1.5-flash")
    
    OPENAI_API_KEY: str = os.getenv("OPENAI_API_KEY", "")
    OPENAI_MODEL: str = os.getenv("OPENAI_MODEL", "gpt-4o-mini")
    
    # Storage & System
    DATABASE_PATH: str = os.getenv("DATABASE_PATH", "data/agent_memory.db")
    HEALTH_PORT: int = int(os.getenv("HEALTH_PORT", "8080"))

    @classmethod
    def get_google_credentials_dict(cls) -> dict | None:
        """Parses Google service account JSON from base64 string or JSON string."""
        if cls.GOOGLE_SHEETS_CREDENTIALS_B64:
            try:
                decoded = base64.b64decode(cls.GOOGLE_SHEETS_CREDENTIALS_B64).decode('utf-8')
                return json.loads(decoded)
            except Exception as e:
                print(f"Error decoding GOOGLE_SHEETS_CREDENTIALS_B64: {e}")

        if cls.GOOGLE_SHEETS_CREDENTIALS_JSON:
            try:
                if os.path.exists(cls.GOOGLE_SHEETS_CREDENTIALS_JSON):
                    with open(cls.GOOGLE_SHEETS_CREDENTIALS_JSON, 'r', encoding='utf-8') as f:
                        return json.load(f)
                return json.loads(cls.GOOGLE_SHEETS_CREDENTIALS_JSON)
            except Exception as e:
                print(f"Error loading GOOGLE_SHEETS_CREDENTIALS_JSON: {e}")

        return None

config = Config()
