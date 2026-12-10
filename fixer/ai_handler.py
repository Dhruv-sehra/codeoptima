import os
import time
import json
import urllib.request
import urllib.parse
import urllib.error
from typing import Dict, List, Optional
from dataclasses import dataclass
from dotenv import load_dotenv
from groq import Groq

load_dotenv()


PLACEHOLDER_API_KEYS = {
    "",
    "your_gemini_api_key_here",
    "your_groq_api_key_here",
}


def is_valid_configured_key(api_key: str) -> bool:
    return bool(api_key and api_key.strip() and api_key.strip().lower() not in PLACEHOLDER_API_KEYS)


@dataclass
class AIFixResult:
    """Result from AI fix request"""
    provider: str
    success: bool
    fixed_code: str
    explanation: str
    pros: List[str]
    cons_of_old: List[str]
    confidence: float
    latency: float
    tokens_used: int
    error: Optional[str] = None


class GroqAPIHandler:
    """Groq API integration for code fixing – free tier, no card required"""

    def __init__(self):
        self.api_key = os.getenv("GROQ_API_KEY", "")
        self.available = is_valid_configured_key(self.api_key)
        if self.available:
            self.client = Groq(api_key=self.api_key)
        configured = os.getenv("GROQ_MODELS", "")
        self.models = [m.strip() for m in configured.split(",") if m.strip()] 
        if not self.models:
            try:
                available = self.client.models.list().data
                self.models = [item.id for item in available]
            except Exception:
                self.models = []

    def is_available(self) -> bool:
        return self.available

    def fix_code(self, code: str, issues_description: str) -> AIFixResult:
        start_time = time.time()
        if not self.available:
            return AIFixResult(
                provider="Groq",
                success=False,
                fixed_code="",
                explanation="",
                pros=[],
                cons_of_old=[],
                confidence=0.0,
                latency=0.0,
                tokens_used=0,
                error="GROQ_API_KEY not set in environment"
            )

        prompt = self._prepare_prompt(code, issues_description)
        last_error = "Groq had no available model"
        for model in self.models:
            try:
                response = self.client.chat.completions.create(
                    model=model,
                    messages=[{"role": "user", "content": prompt}],
                    temperature=0.2,
                    max_tokens=2000
                )
                content = response.choices[0].message.content
                fix_data = self._parse_response(content, code)
                return AIFixResult(
                    provider=f"Groq ({model})",
                    success=True,
                    fixed_code=fix_data["fixed_code"],
                    explanation=fix_data["explanation"],
                    pros=fix_data["pros"],
                    cons_of_old=fix_data["cons_of_old"],
                    confidence=0.9,
                    latency=time.time() - start_time,
                    tokens_used=response.usage.total_tokens if response.usage else 0
                )
            except Exception as e:
                last_error = f"{model}: {e}"
                time.sleep(0.5)

        return AIFixResult(
            provider="Groq",
            success=False,
            fixed_code="",
            explanation="",
            pros=[],
            cons_of_old=[],
            confidence=0.0,
            latency=time.time() - start_time,
            tokens_used=0,
            error=last_error
        )

    def _prepare_prompt(self, code: str, issues: str) -> str:
        return f"""You are an expert Python developer specializing in code optimization. Rewrite the code below to be more efficient, Pythonic, and maintainable while preserving exact functionality and output.

CODE:
```python
{code}
```

INSTRUCTIONS:

1. **Performance Optimization:**
   - Improve time complexity using efficient algorithms (e.g., Sieve of Eratosthenes, sqrt prime checks, dynamic programming).
   - Optimize space complexity by using appropriate data structures (e.g., sets for lookups, generators for memory efficiency).
   - Remove unnecessary loops, redundant computations, and inefficient operations.

2. **Pythonic Best Practices:**
   - Follow PEP 8 style guidelines.
   - Use list comprehensions, generator expressions, and built-in functions (e.g., map, filter, zip) where appropriate.
   - Prefer idiomatic Python patterns over verbose code.
   - Use meaningful variable names and add docstrings if beneficial.

3. **Code Quality Improvements:**
   - Enhance readability and maintainability.
   - Eliminate code duplication.
   - Handle edge cases properly.
   - Use type hints if they improve clarity.
   - Avoid global variables and side effects where possible.

4. **General Optimizations:**
   - Choose optimal data structures (dicts for O(1) lookups, heaps for priority queues, etc.).
   - Minimize I/O operations and use buffering when applicable.
   - Leverage Python's standard library effectively (e.g., collections, itertools, functools).

5. **Hardcoded API Keys & Secrets**: If the provided code contains any hardcoded API keys, access tokens, or credentials:
  - Comment out the hardcoded line and add a security comment instructing the user to store credentials in a `.env` file or a secure secrets manager instead.
  - Ensure `import os` and `from dotenv import load_dotenv` are included at the top of the file.
  - Directly beneath the commented-out line, call `load_dotenv()` and retrieve the secret using `os.getenv("DESCRIPTIVE_ENV_NAME")` assigned to the original variable.
  *(Note: Only flag hardcoded secrets and keys—do not comment out public API endpoint URLs.)*

Do NOT:
- Just add comments or change print statements to logging.
- Alter the exact output or behavior of the code.
- Introduce external dependencies unless absolutely necessary.

After the code, list:
PROS:
(specific benefits of the new code, including performance gains, readability improvements, etc.)

CONS_OF_OLD:
(specific problems of the original code, such as inefficiencies, non-Pythonic patterns, etc.)

Return format:
```python
# optimized code here
```
PROS:
...
CONS_OF_OLD:
...
"""

    def _parse_response(self, content: str, original_code: str) -> Dict:
        try:
            code_part = content
            if "```python" in content:
                code_part = content.split("```python", 1)[1]
                if "```" in code_part:
                    code_part = code_part.split("```", 1)[0]
            elif "```" in content:
                code_part = content.split("```", 1)[1]
                if "```" in code_part:
                    code_part = code_part.split("```", 1)[0]

            if "PROS:" in code_part:
                code_part = code_part.split("PROS:", 1)[0]
            fixed_code = code_part.strip()
            if not fixed_code:
                fixed_code = original_code

            pros = []
            cons_of_old = []

            if "PROS:" in content:
                pros_section = content.split("PROS:", 1)[1]
                if "CONS_OF_OLD:" in pros_section:
                    pros_section = pros_section.split("CONS_OF_OLD:", 1)[0]
                for line in pros_section.strip().splitlines():
                    line = line.strip().lstrip('-•*').strip()
                    if line and not line.upper().startswith("CONS"):
                        pros.append(line)

            if "CONS_OF_OLD:" in content:
                cons_section = content.split("CONS_OF_OLD:", 1)[1]
                for line in cons_section.strip().splitlines():
                    line = line.strip().lstrip('-•*').strip()
                    if line and not line.upper().startswith("PROS"):
                        cons_of_old.append(line)

            if not pros:
                pros = ["Optimized code (AI generated)"]
            if not cons_of_old:
                cons_of_old = ["Original code had performance issues"]

            return {
                "fixed_code": fixed_code,
                "explanation": "AI optimized the code for better performance.",
                "pros": pros,
                "cons_of_old": cons_of_old
            }
        except Exception as e:
            return {
                "fixed_code": original_code,
                "explanation": f"Failed to parse AI response: {e}",
                "pros": [],
                "cons_of_old": []
            }


class GeminiAPIHandler:
    """Google Gemini integration with automatic model rotation."""

    def __init__(self):
        self.api_key = os.getenv("GEMINI_API_KEY", "")
        self.models = [
            "gemini-3.8-flash",
            "gemini-3.5-flash-lite",
            "gemini-4-hydrogen",
        ]

    def is_available(self) -> bool:
        return is_valid_configured_key(self.api_key)

    def fix_code(self, code: str, issues_description: str) -> AIFixResult:
        start_time = time.time()
        if not self.is_available():
            return self._failure("GEMINI_API_KEY not set in environment", start_time)

        prompt = GroqAPIHandler._prepare_prompt(self, code, issues_description)
        last_error = "Gemini had no available model"
        for model in self.models:
            url = (
                "https://generativelanguage.googleapis.com/v1beta/models/"
                f"{model}:generateContent?key={urllib.parse.quote(self.api_key)}"
            )
            payload = {
                "contents": [{"parts": [{"text": prompt}]}],
                "generationConfig": {"temperature": 0.2, "maxOutputTokens": 2000},
            }
            try:
                content = self._post_json(url, payload)
                candidate = content.get("candidates", [{}])[0]
                text = candidate.get("content", {}).get("parts", [{}])[0].get("text", "")
                if not text:
                    raise RuntimeError("Gemini returned an empty response")
                usage = content.get("usageMetadata", {})
                fix_data = GroqAPIHandler._parse_response(self, text, code)
                return AIFixResult(
                    provider=f"Gemini ({model})",
                    success=True,
                    fixed_code=fix_data["fixed_code"],
                    explanation=fix_data["explanation"],
                    pros=fix_data["pros"],
                    cons_of_old=fix_data["cons_of_old"],
                    confidence=0.9,
                    latency=time.time() - start_time,
                    tokens_used=usage.get("totalTokenCount", 0),
                )
            except Exception as exc:
                last_error = f"{model}: {exc}"
                time.sleep(0.5)

        return self._failure(last_error, start_time)

    def _post_json(self, url: str, payload: Dict) -> Dict:
        data = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(url, data=data, method="POST")
        req.add_header("Content-Type", "application/json")
        try:
            with urllib.request.urlopen(req, timeout=60) as response:
                return json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf-8", errors="replace")
            raise RuntimeError(f"HTTP {exc.code}: {body[:500]}") from exc

    def _failure(self, error: str, start_time: float) -> AIFixResult:
        return AIFixResult("Gemini", False, "", "", [], [], 0.0, time.time() - start_time, 0, error)


class UnifiedAIHandler:
    """Try Gemini and Groq providers, rotating through configured models."""

    def __init__(self):
        self.handlers = {
            "gemini": GeminiAPIHandler(),
            "groq": GroqAPIHandler(),
        }

    def fix_code(self, code: str, issues_description: str,
                 provider: Optional[str] = None) -> AIFixResult:
        configured = os.getenv("AI_PROVIDER_ORDER", "gemini,groq")
        order = [name.strip().lower() for name in configured.split(",") if name.strip()]

        if provider:
            preferred = provider.strip().lower()
            aliases = {
                "gemini": "gemini",
                "groq": "groq",
            }
            preferred = aliases.get(preferred, preferred)
            if preferred in self.handlers:
                order = [preferred] + [name for name in order if name != preferred]

        errors = []
        for name in order:
            handler = self.handlers.get(name)
            if not handler:
                continue
            if not handler.is_available():
                continue
            result = handler.fix_code(code, issues_description)
            if result.success:
                return result
            errors.append(f"{name}: {result.error}")

        if not errors:
            errors.append("No AI provider key is configured")
        return AIFixResult("All providers", False, "", "", [], [], 0.0, 0.0, 0,
                           "; ".join(errors))


groq_handler = UnifiedAIHandler()
UnifiedAIHandler = UnifiedAIHandler