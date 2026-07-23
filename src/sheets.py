import gspread
from datetime import datetime, timezone
from google.oauth2.service_account import Credentials
from src.config import config
from src.db import db

REQUIRED_HEADERS = [
    "SourceIdentifier",
    "SubmissionTimestamp",
    "ContentType",
    "LLMTitle",
    "Rationale",
    "Category",
    "X_Variant",
    "LinkedIn_Variant"
]

class SheetsWriter:
    def __init__(self):
        self.client = None
        self.sheet = None
        self.worksheet = None
        self._local_rows_cache = []

    def _connect(self):
        """Establish connection to Google Sheets API using gspread."""
        if self.worksheet:
            return True

        creds_dict = config.get_google_credentials_dict()
        if not creds_dict:
            print("No valid Google Sheets service account credentials found in config.")
            return False

        try:
            scopes = [
                'https://www.googleapis.com/auth/spreadsheets',
                'https://www.googleapis.com/auth/drive'
            ]
            credentials = Credentials.from_service_account_info(creds_dict, scopes=scopes)
            self.client = gspread.authorize(credentials)

            if config.GOOGLE_SHEET_ID:
                self.sheet = self.client.open_by_key(config.GOOGLE_SHEET_ID)
            else:
                self.sheet = self.client.open(config.WORKSHEET_NAME)

            # Access or create target worksheet
            try:
                self.worksheet = self.sheet.worksheet(config.WORKSHEET_NAME)
            except gspread.WorksheetNotFound:
                self.worksheet = self.sheet.add_worksheet(title=config.WORKSHEET_NAME, rows="100", cols="20")

            # Verify and initialize header row if empty or missing required headers
            headers = self.worksheet.row_values(1)
            if not headers or headers != REQUIRED_HEADERS:
                self.worksheet.update('A1:H1', [REQUIRED_HEADERS])
                
            return True
        except Exception as e:
            print(f"Failed to connect to Google Sheets: {e}")
            return False

    def is_duplicate_in_sheet(self, source_identifier: str, style_prompt: str = "") -> bool:
        """
        Check if content entry already exists.
        First checks SQLite db cache. If connected to Google Sheets, checks existing rows.
        """
        # Check SQLite db cache
        if db.is_duplicate(source_identifier, style_prompt):
            return True

        # Check in local cache or online worksheet
        if self._connect():
            try:
                all_values = self.worksheet.get_all_values()
                if len(all_values) > 1:
                    headers = all_values[0]
                    src_idx = headers.index("SourceIdentifier") if "SourceIdentifier" in headers else 0
                    
                    for row in all_values[1:]:
                        if len(row) > src_idx and row[src_idx] == source_identifier:
                            # If style_prompt is provided and different, allow new entry
                            # Otherwise treat as duplicate
                            if not style_prompt:
                                return True
            except Exception as e:
                print(f"Error checking duplicate in worksheet: {e}")

        # Also check local rows cache in memory
        for row in self._local_rows_cache:
            if row[0] == source_identifier:
                if not style_prompt:
                    return True

        return False

    def append_row(self, user_id: int, source_identifier: str, content_type: str, llm_data: dict, style_prompt: str = "") -> bool:
        """
        Appends structured LLM data to Google Sheets idempotently.
        """
        # Check idempotency
        if self.is_duplicate_in_sheet(source_identifier, style_prompt):
            print(f"Duplicate content detected for {source_identifier}, skipping append.")
            return False

        timestamp = datetime.now(timezone.utc).isoformat()
        row = [
            source_identifier,
            timestamp,
            content_type,
            llm_data.get("title", ""),
            llm_data.get("rationale", ""),
            llm_data.get("category", ""),
            llm_data.get("x_variant", ""),
            llm_data.get("linkedin_variant", "")
        ]

        # Save to local cache & SQLite db
        self._local_rows_cache.append(row)
        db.record_processed(user_id, source_identifier, content_type, style_prompt)

        # Append to live Google Sheet if connected
        if self._connect():
            try:
                self.worksheet.append_row(row)
                print(f"Successfully appended row to Google Sheet for {source_identifier}")
                return True
            except Exception as e:
                print(f"Failed to append row to Google Sheet: {e}")
                return True

        return True

sheets_writer = SheetsWriter()
