import os
import json
import logging
import requests

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = """You are an expert content strategist and copywriter.
Analyze the user's input content and generate a structured content strategy.
You must respond with a JSON object that fits this EXACT schema:
{
  "title": "A concise, compelling title for the content",
  "rationale": "A one-sentence explanation of why this content is valuable or shareable",
  "category": "A single relevant category tag (e.g., 'AI', 'Startups', 'Productivity')",
  "variants": {
    "x_post": "A short, punchy draft optimized for X, under 280 characters. MUST be strictly <= 280 characters.",
    "linkedin_post": "A more professional, longer-form draft for LinkedIn, possibly using bullet points."
  }
}

Do not include any extra text, explanations, or markdown code blocks. Return raw JSON only."""

def clean_json_string(text: str) -> str:
    text = text.strip()
    # Strip markdown wrappers if present
    if text.startswith("```json"):
        text = text[7:]
    elif text.startswith("```"):
        text = text[3:]
    if text.endswith("```"):
        text = text[:-3]
    return text.strip()

def validate_content_json(data: dict):
    if not isinstance(data, dict):
        raise ValueError("Root element is not a JSON object")
        
    for field in ["title", "rationale", "category", "variants"]:
        if field not in data:
            raise ValueError(f"Missing required field: '{field}'")
            
    if not isinstance(data["variants"], dict):
        raise ValueError("Field 'variants' must be a JSON object")
        
    for subfield in ["x_post", "linkedin_post"]:
        if subfield not in data["variants"]:
            raise ValueError(f"Missing required variant field: 'variants.{subfield}'")
            
    # Check that variants are strings
    if not isinstance(data["variants"]["x_post"], str):
        raise ValueError("Field 'variants.x_post' must be a string")
    if not isinstance(data["variants"]["linkedin_post"], str):
        raise ValueError("Field 'variants.linkedin_post' must be a string")
        
    # Check length of X variant (X limit is 280 chars)
    x_post_len = len(data["variants"]["x_post"])
    if x_post_len > 280:
        raise ValueError(f"variants.x_post exceeds 280 characters (got {x_post_len} characters)")

class LLMClient:
    def __init__(self):
        self.provider = os.environ.get("LLM_PROVIDER", "ollama").lower()
        
        # Ollama configurations
        self.ollama_url = os.environ.get("OLLAMA_API_URL", "http://host.docker.internal:11434").rstrip('/')
        self.ollama_model = os.environ.get("OLLAMA_MODEL", "llama3.1")
        
        # Groq configurations
        self.groq_key = os.environ.get("GROQ_API_KEY", "")
        self.groq_model = os.environ.get("GROQ_MODEL", "llama-3.3-70b-versatile")
        
        # Gemini configurations
        self.gemini_key = os.environ.get("GEMINI_API_KEY", "")
        self.gemini_model = os.environ.get("GEMINI_MODEL", "gemini-1.5-flash")

    def _query_ollama(self, system_prompt: str, user_content: str) -> str:
        url = f"{self.ollama_url}/api/chat"
        payload = {
            "model": self.ollama_model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_content}
            ],
            "format": "json",
            "stream": False,
            "options": {
                "temperature": 0.7
            }
        }
        logger.info(f"Querying Ollama model {self.ollama_model} at {url}")
        response = requests.post(url, json=payload, timeout=90)
        response.raise_for_status()
        return response.json()["message"]["content"]

    def _query_groq(self, system_prompt: str, user_content: str) -> str:
        if not self.groq_key:
            raise ValueError("GROQ_API_KEY is not set")
        url = "https://api.groq.com/openai/v1/chat/completions"
        headers = {
            "Authorization": f"Bearer {self.groq_key}",
            "Content-Type": "application/json"
        }
        payload = {
            "model": self.groq_model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_content}
            ],
            "response_format": {"type": "json_object"},
            "temperature": 0.7
        }
        logger.info(f"Querying Groq model {self.groq_model}")
        response = requests.post(url, headers=headers, json=payload, timeout=60)
        response.raise_for_status()
        return response.json()["choices"][0]["message"]["content"]

    def _query_gemini(self, system_prompt: str, user_content: str) -> str:
        if not self.gemini_key:
            raise ValueError("GEMINI_API_KEY is not set")
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{self.gemini_model}:generateContent?key={self.gemini_key}"
        headers = {"Content-Type": "application/json"}
        
        payload = {
            "contents": [
                {
                    "role": "user",
                    "parts": [
                        {"text": f"System Instruction: {system_prompt}\n\nUser Content:\n{user_content}"}
                    ]
                }
            ],
            "generationConfig": {
                "responseMimeType": "application/json",
                "temperature": 0.7
            }
        }
        logger.info(f"Querying Gemini model {self.gemini_model}")
        response = requests.post(url, headers=headers, json=payload, timeout=60)
        response.raise_for_status()
        return response.json()["candidates"][0]["content"]["parts"][0]["text"]

    def generate_content(self, user_content: str, style_prompt: str = "") -> dict:
        # Construct active prompts
        active_system_prompt = SYSTEM_PROMPT
        if style_prompt:
            active_system_prompt += f"\n\nApply the following style guide to the generated drafts:\n{style_prompt}"
            
        max_retries = 3
        current_user_content = user_content
        
        for attempt in range(max_retries):
            try:
                if self.provider == "ollama":
                    raw_response = self._query_ollama(active_system_prompt, current_user_content)
                elif self.provider == "groq":
                    raw_response = self._query_groq(active_system_prompt, current_user_content)
                elif self.provider == "gemini":
                    raw_response = self._query_gemini(active_system_prompt, current_user_content)
                else:
                    raise ValueError(f"Unsupported LLM provider: {self.provider}")
                
                clean_response = clean_json_string(raw_response)
                parsed_data = json.loads(clean_response)
                validate_content_json(parsed_data)
                
                # Success
                return parsed_data
                
            except Exception as e:
                logger.warning(f"Attempt {attempt + 1} failed for LLM generation. Error: {e}")
                if attempt == max_retries - 1:
                    raise
                
                # Feedback loop: ask the LLM to fix its own error
                feedback_msg = (
                    f"Your previous response was invalid. Error: {str(e)}.\n"
                    f"Please correct the JSON and return only the JSON object. Do not exceed 280 characters for variants.x_post."
                )
                # Appending feedback message for corrective retry
                current_user_content = f"{user_content}\n\n[Correction Required]: {feedback_msg}"
                
        raise RuntimeError("LLM failed to return valid structured JSON after retries.")
