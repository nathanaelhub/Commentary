"""
commentary_engine.py — Generates live sports commentary text from game events using an LLM.
Supports Anthropic Claude and OpenAI, with optional RAG style context.
"""

import os
from typing import Optional
from dotenv import load_dotenv

load_dotenv()

SYSTEM_PROMPT = """You are an elite live sports commentator with 20 years of experience calling NBA games.
Your commentary is vivid, punchy, and emotionally alive. You capture the drama of the moment,
reference player histories when relevant, and match your energy to the event — calm for free throws,
ELECTRIC for dunks and buzzer-beaters. Keep each commentary line to 1-3 sentences.
Never use filler words. Make it sound broadcast-ready."""

STYLE_MODIFIERS = {
    "excited": "Use high energy, exclamation points, short punchy sentences. Build excitement.",
    "calm": "Measured, analytical tone. Smooth delivery. Describe with precision and elegance.",
    "dramatic": "Epic, narrative-driven. Paint the scene as if it's a defining moment in history.",
}


class CommentaryEngine:
    """Generates commentary text from game events using an LLM."""

    def __init__(
        self,
        provider: str = "anthropic",
        model: Optional[str] = None,
        temperature: float = 0.85,
    ):
        self.provider = provider.lower()
        self.temperature = temperature
        self._client = None

        if self.provider == "anthropic":
            self.model = model or "claude-sonnet-4-6"
            self._init_anthropic()
        elif self.provider == "openai":
            self.model = model or "gpt-4o"
            self._init_openai()
        else:
            raise ValueError(f"Unknown provider: {provider}")

    def _init_anthropic(self):
        try:
            import anthropic
            self._client = anthropic.Anthropic(api_key=os.getenv("ANTHROPIC_API_KEY"))
        except ImportError:
            raise ImportError("Run: pip install anthropic")

    def _init_openai(self):
        try:
            import openai
            self._client = openai.OpenAI(api_key=os.getenv("OPENAI_API_KEY"))
        except ImportError:
            raise ImportError("Run: pip install openai")

    def generate_commentary(
        self,
        event_prompt: str,
        context: Optional[str] = None,
        rag_context: Optional[str] = None,
        style: str = "excited",
    ) -> str:
        """Generate a commentary line for a game event."""
        style_mod = STYLE_MODIFIERS.get(style, STYLE_MODIFIERS["excited"])
        user_content = f"Style: {style_mod}\n\nGame Event:\n{event_prompt}"
        if rag_context:
            user_content += f"\n\nInspire your style from these real broadcast excerpts:\n{rag_context}"
        if context:
            user_content += f"\n\nRecent game context:\n{context}"
        user_content += "\n\nDeliver your live commentary now:"

        if self.provider == "anthropic":
            return self._call_anthropic(user_content)
        return self._call_openai(user_content)

    def generate_with_style(self, event_prompt: str, style: str = "excited") -> str:
        return self.generate_commentary(event_prompt, style=style)

    def _call_anthropic(self, user_content: str) -> str:
        import anthropic
        response = self._client.messages.create(
            model=self.model,
            max_tokens=200,
            temperature=self.temperature,
            system=SYSTEM_PROMPT,
            messages=[{"role": "user", "content": user_content}],
        )
        return response.content[0].text.strip()

    def _call_openai(self, user_content: str) -> str:
        response = self._client.chat.completions.create(
            model=self.model,
            temperature=self.temperature,
            max_tokens=200,
            messages=[
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": user_content},
            ],
        )
        return response.choices[0].message.content.strip()
