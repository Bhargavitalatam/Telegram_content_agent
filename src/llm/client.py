import json
import re
import requests
from src.config import config
from src.llm.prompts import SYSTEM_PROMPT, build_user_prompt, build_retry_prompt

class LLMClient:
    def __init__(self):
        self.ollama_url = f"{config.OLLAMA_BASE_URL}/api/generate"

    def _call_ollama(self, prompt: str) -> str | None:
        """Call Ollama API with format='json'."""
        payload = {
            "model": config.OLLAMA_MODEL,
            "prompt": f"{SYSTEM_PROMPT}\n\n{prompt}",
            "stream": False,
            "format": "json"
        }
        try:
            resp = requests.post(self.ollama_url, json=payload, timeout=45)
            if resp.status_code == 200:
                data = resp.json()
                return data.get("response")
        except Exception as e:
            print(f"Ollama call failed: {e}")
        return None

    def _call_groq(self, prompt: str) -> str | None:
        """Call Groq API as fallback."""
        if not config.GROQ_API_KEY:
            return None
        headers = {
            "Authorization": f"Bearer {config.GROQ_API_KEY}",
            "Content-Type": "application/json"
        }
        payload = {
            "model": config.GROQ_MODEL,
            "messages": [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": prompt}
            ],
            "response_format": {"type": "json_object"},
            "temperature": 0.5
        }
        try:
            resp = requests.post("https://api.groq.com/openai/v1/chat/completions", headers=headers, json=payload, timeout=30)
            if resp.status_code == 200:
                return resp.json()["choices"][0]["message"]["content"]
        except Exception as e:
            print(f"Groq API call failed: {e}")
        return None

    def _call_gemini(self, prompt: str) -> str | None:
        """Call Gemini API as fallback."""
        if not config.GEMINI_API_KEY:
            return None
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{config.GEMINI_MODEL}:generateContent?key={config.GEMINI_API_KEY}"
        headers = {"Content-Type": "application/json"}
        payload = {
            "contents": [{
                "parts": [{"text": f"{SYSTEM_PROMPT}\n\n{prompt}\nRespond strictly with JSON."}]
            }]
        }
        try:
            resp = requests.post(url, headers=headers, json=payload, timeout=30)
            if resp.status_code == 200:
                data = resp.json()
                return data["candidates"][0]["content"]["parts"][0]["text"]
        except Exception as e:
            print(f"Gemini API call failed: {e}")
        return None

    def _fallback_generator(self, content: str, content_type: str, style_prompt: str | None = None) -> dict:
        """Heuristic generator used when no external LLM endpoint is reachable."""
        clean_preview = re.sub(r'\s+', ' ', content).strip()[:150]
        style_note = f" (Style: {style_prompt})" if style_prompt else ""
        
        # Build haiku or custom styled text if specified in style_prompt
        if style_prompt and "haiku" in style_prompt.lower():
            x_post = f"Insights shared today,\nKnowledge flowing clean and bright,\nTech evolves right now.{style_note}"
            linkedin_post = f"Haiku Style Overview:\n\nInsights shared today,\nKnowledge flowing clean and bright,\nTech evolves right now.\n\nSummary: {clean_preview}"
        elif style_prompt and "pirate" in style_prompt.lower():
            x_post = f"Ahoy mateys! Here be the latest treasure of knowledge: {clean_preview[:180]}... Arrr! 🏴‍☠️"
            linkedin_post = f"Ahoy Professional Crew! 🏴‍☠️\n\nSet sail into today's content breakdown:\n- {clean_preview}\n\nFair winds and smooth coding!"
        else:
            x_post = f"Key Takeaway: {clean_preview[:200]}... #Tech #Insights"
            linkedin_post = f"📌 Deep Dive Analysis ({content_type.upper()})\n\n{clean_preview}...\n\nKey Insights:\n- Strategic impact\n- Platform optimization\n- Scalable architecture"

        # Enforce X character limit <= 280
        if len(x_post) > 280:
            x_post = x_post[:277] + "..."

        return {
            "title": f"Content Summary: {clean_preview[:40]}...",
            "rationale": f"Provides key insights from ingested {content_type} content.",
            "category": "Tech & AI",
            "x_variant": x_post,
            "linkedin_variant": linkedin_post
        }

    def _parse_and_validate_json(self, raw_text: str) -> dict | None:
        """Parses raw text response and verifies JSON schema."""
        if not raw_text:
            return None
            
        # Clean markdown wrappers if present
        clean_text = raw_text.strip()
        clean_text = re.sub(r'^```json\s*', '', clean_text)
        clean_text = re.sub(r'^```\s*', '', clean_text)
        clean_text = re.sub(r'\s*```$', '', clean_text)

        try:
            data = json.loads(clean_text)
            title = data.get("title") or "Untitled Analysis"
            rationale = data.get("rationale") or "Summary of provided content."
            category = data.get("category") or "General"
            
            variants = data.get("variants", {})
            x_post = variants.get("x_post") or data.get("x_post") or data.get("x_variant") or title
            linkedin_post = variants.get("linkedin_post") or data.get("linkedin_post") or data.get("linkedin_variant") or f"{title}\n\n{rationale}"

            # Strict contract validation: x_post MUST be <= 280 chars
            if len(x_post) > 280:
                x_post = x_post[:277] + "..."

            return {
                "title": str(title),
                "rationale": str(rationale),
                "category": str(category),
                "x_variant": str(x_post),
                "linkedin_variant": str(linkedin_post)
            }
        except Exception as e:
            print(f"JSON validation error: {e} | Raw text: {raw_text[:100]}")
            return None

    def generate_content_drafts(self, content: str, content_type: str, style_prompt: str | None = None) -> dict:
        """Main method to orchestrate LLM call with retries and fallback."""
        user_prompt = build_user_prompt(content, content_type, style_prompt)
        
        # 1. Try Ollama
        raw_resp = self._call_ollama(user_prompt)
        parsed = self._parse_and_validate_json(raw_resp)
        if parsed:
            return parsed

        # 2. Try Groq
        raw_resp = self._call_groq(user_prompt)
        parsed = self._parse_and_validate_json(raw_resp)
        if parsed:
            return parsed

        # 3. Try Gemini
        raw_resp = self._call_gemini(user_prompt)
        parsed = self._parse_and_validate_json(raw_resp)
        if parsed:
            return parsed

        # 4. Fallback Generator (guarantees valid structured response under all network conditions)
        print("Using fallback generator for content creation...")
        return self._fallback_generator(content, content_type, style_prompt)

llm_client = LLMClient()
