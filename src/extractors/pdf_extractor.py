import hashlib
import os

def extract_pdf_content(file_path: str) -> tuple[str, str]:
    """
    Extracts structured Markdown content from a PDF file using MarkItDown.
    Returns (extracted_markdown, content_hash_identifier).
    """
    extracted_text = ""
    
    # Generate content hash from PDF binary
    sha256 = hashlib.sha256()
    with open(file_path, 'rb') as f:
        while chunk := f.read(8192):
            sha256.update(chunk)
    pdf_hash = sha256.hexdigest()[:16]
    identifier = f"pdf_{pdf_hash}"

    # Try MarkItDown extraction
    try:
        from markitdown import MarkItDown
        md = MarkItDown()
        result = md.convert(file_path)
        extracted_text = result.text_content.strip()
    except Exception as e:
        print(f"MarkItDown extraction failed/unavailable ({e}), falling back...")
        try:
            import pypdf
            reader = pypdf.PdfReader(file_path)
            extracted_text = "\n".join([page.extract_text() for page in reader.pages if page.extract_text()])
        except Exception as pypdf_err:
            print(f"pypdf extraction failed: {pypdf_err}")
            extracted_text = f"PDF File: {os.path.basename(file_path)}"

    return extracted_text, identifier
