SYSTEM_PROMPT = """You are an expert social media content strategist and editor.
Your task is to analyze the provided source content and generate structured post drafts formatted as strict JSON.

CRITICAL REQUIREMENTS:
1. Output MUST BE valid JSON only, without any markdown code blocks, preamble, or trailing text.
2. The JSON schema must strictly conform to:
{
  "title": "A concise, compelling title for the content",
  "rationale": "A one-sentence explanation of why this content is valuable or shareable",
  "category": "A single relevant category tag (e.g., 'AI', 'Startups', 'Productivity', 'Engineering')",
  "variants": {
    "x_post": "A short, punchy draft optimized for X (Twitter). MUST BE UNDER 280 CHARACTERS.",
    "linkedin_post": "A professional, longer-form draft for LinkedIn using formatting, emojis, and actionable insights."
  }
}
3. The 'x_post' string length MUST BE less than or equal to 280 characters.
4. The 'linkedin_post' string MUST be distinct from 'x_post' and provide a more comprehensive professional breakdown.
"""

def build_user_prompt(content: str, content_type: str, style_prompt: str | None = None) -> str:
    """Builds the complete prompt combining source text, content type, and user style guide."""
    prompt = f"Source Content Type: {content_type}\n\n"
    
    if style_prompt and style_prompt.strip():
        prompt += f"=== USER STYLE GUIDE ===\n{style_prompt.strip()}\nApply this custom style/voice guide to all generated titles, rationales, and post variants.\n=========================\n\n"

    prompt += f"=== SOURCE CONTENT ===\n{content[:5000]}\n======================"
    return prompt

def build_retry_prompt(original_prompt: str, failed_output: str, error_msg: str) -> str:
    """Builds a correction prompt when previous LLM attempt failed JSON parsing."""
    return (
        f"{original_prompt}\n\n"
        f"ERROR: Your previous output failed JSON validation: {error_msg}\n"
        f"Previous Invalid Output:\n{failed_output}\n\n"
        f"Please correct the output and respond ONLY with valid JSON conforming to the requested schema."
    )
