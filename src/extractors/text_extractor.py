import hashlib

def extract_text_content(text: str) -> tuple[str, str]:
    """
    Processes plain text content.
    Returns (cleaned_text, content_hash_identifier).
    """
    cleaned_text = text.strip()
    # Generate deterministic SHA-256 hash identifier for text deduplication
    content_hash = hashlib.sha256(cleaned_text.encode('utf-8')).hexdigest()[:16]
    return cleaned_text, f"text_{content_hash}"
