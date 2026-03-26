"""
Groq Classifier — Teacher model for R&D phase.

Assembles prompts from dimension registry, sends to Groq,
parses structured responses. Used for:
1. Initial classification of full dataset
2. Bi-weekly discovery runs
3. Generating training data for BERT distillation
"""

import json
import logging
import time
from dataclasses import dataclass

from groq import Groq

from mdc.config import settings
from mdc.dimensions.registry import DIMENSION_REGISTRY, BaseDimension

logger = logging.getLogger(__name__)


@dataclass
class ClassificationResult:
    """Result from classifying a single post."""

    scores: dict[str, float]  # dimension_name -> score
    raw_response: str  # Full Groq response for debugging
    model: str
    prompt_tokens: int | None = None
    completion_tokens: int | None = None


class GroqClassifier:
    """Classify posts using Groq LLM."""

    def __init__(self, model: str | None = None):
        if not settings.groq_api_key:
            raise ValueError("GROQ_API_KEY not set. Check your .env file.")

        self.client = Groq(api_key=settings.groq_api_key)
        self.model = model or settings.groq_model
        self._system_prompt = self._build_system_prompt()

    def _build_system_prompt(self) -> str:
        """Assemble system prompt from all registered dimensions."""
        dimension_instructions = "\n".join(
            f"- {dim.groq_prompt_fragment()}" for dim in DIMENSION_REGISTRY
        )

        return f"""You are a linguistic analyst for the MDC (Market Dynamics Classifier) system.
Your job is to analyze text from online forums and score it across multiple linguistic dimensions.
These dimensions measure subtle shifts in how people write when they unconsciously sense something
is about to happen — before it becomes news.

Score each dimension for the given text. Respond ONLY with valid JSON, no other text.

Dimensions:
{dimension_instructions}

Response format (JSON only, no markdown):
{{
    "certainty_collapse": <float>,
    "pronoun_flip": <float>,
    "emotional_valence": <float>,
    "temporal_bleed": <float>,
    "time_compression": <float>,
    "sacred_profane": <float>,
    "temporal_proximity": <float>
}}"""

    def classify(self, text: str, retries: int = 2) -> ClassificationResult:
        """
        Classify a single post across all dimensions.

        Args:
            text: The post text to classify.
            retries: Number of retries on failure.

        Returns:
            ClassificationResult with scores.
        """
        for attempt in range(retries + 1):
            try:
                response = self.client.chat.completions.create(
                    model=self.model,
                    messages=[
                        {"role": "system", "content": self._system_prompt},
                        {"role": "user", "content": f"Analyze this text:\n\n{text[:2000]}"},
                    ],
                    temperature=0.1,
                    max_tokens=300,
                    response_format={"type": "json_object"},
                )

                raw = response.choices[0].message.content
                scores = json.loads(raw)

                # Validate all dimensions present
                for dim in DIMENSION_REGISTRY:
                    if dim.name not in scores:
                        scores[dim.name] = 0.0
                    # Clamp to valid range
                    lo, hi = dim.score_range
                    scores[dim.name] = max(lo, min(hi, float(scores[dim.name])))

                return ClassificationResult(
                    scores=scores,
                    raw_response=raw,
                    model=self.model,
                    prompt_tokens=response.usage.prompt_tokens if response.usage else None,
                    completion_tokens=response.usage.completion_tokens if response.usage else None,
                )

            except json.JSONDecodeError as e:
                logger.warning(f"JSON parse error (attempt {attempt + 1}): {e}")
                if attempt == retries:
                    raise
            except Exception as e:
                logger.warning(f"Groq API error (attempt {attempt + 1}): {e}")
                if attempt == retries:
                    raise
                time.sleep(2 ** attempt)  # Exponential backoff

    def classify_batch(
        self,
        texts: list[str],
        delay: float = 0.1,
        on_progress: callable = None,
    ) -> list[ClassificationResult]:
        """
        Classify a batch of posts. Sequential with rate limiting.

        Args:
            texts: List of post texts.
            delay: Seconds between API calls (rate limiting).
            on_progress: Optional callback(index, total, result).

        Returns:
            List of ClassificationResults.
        """
        results = []
        total = len(texts)

        for i, text in enumerate(texts):
            result = self.classify(text)
            results.append(result)

            if on_progress:
                on_progress(i + 1, total, result)

            if delay > 0 and i < total - 1:
                time.sleep(delay)

        return results

    def estimate_cost(self, num_posts: int, avg_tokens_per_post: int = 100) -> dict:
        """
        Estimate Groq API cost for a batch.

        Returns dict with token estimates and approximate cost.
        """
        # System prompt is ~300 tokens, sent with every request
        system_tokens = 300
        input_tokens = (system_tokens + avg_tokens_per_post) * num_posts
        output_tokens = 100 * num_posts  # ~100 tokens per JSON response

        # Groq pricing (Llama 3.1 70B as of 2024):
        # Input: $0.59/M tokens, Output: $0.79/M tokens
        input_cost = (input_tokens / 1_000_000) * 0.59
        output_cost = (output_tokens / 1_000_000) * 0.79
        total_cost = input_cost + output_cost

        return {
            "num_posts": num_posts,
            "estimated_input_tokens": input_tokens,
            "estimated_output_tokens": output_tokens,
            "estimated_cost_usd": round(total_cost, 4),
            "model": self.model,
        }
