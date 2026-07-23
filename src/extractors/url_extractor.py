import trafilatura
import requests
import re

def extract_url_content(url: str) -> tuple[str, str]:
    """
    Extracts article content from a web URL using trafilatura.
    Returns (extracted_text, source_url_identifier).
    """
    url = url.strip()
    downloaded = trafilatura.fetch_url(url)
    
    extracted_text = None
    if downloaded:
        extracted_text = trafilatura.extract(
            downloaded,
            include_links=False,
            include_comments=False,
            output_format='txt'
        )

    # Fallback if trafilatura extraction returns None
    if not extracted_text:
        try:
            resp = requests.get(url, timeout=10, headers={'User-Agent': 'Mozilla/5.0'})
            if resp.status_code == 200:
                # Basic cleanup stripping HTML tags
                raw_html = resp.text
                clean_text = re.sub(r'<[^>]+>', ' ', raw_html)
                clean_text = re.sub(r'\s+', ' ', clean_text).strip()
                extracted_text = clean_text[:4000] # Cap text length
        except Exception as e:
            print(f"Fallback URL extraction failed for {url}: {e}")

    if not extracted_text:
        extracted_text = f"Content from URL: {url}"

    return extracted_text, url
