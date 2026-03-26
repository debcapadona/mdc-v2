"""
Drift Detector — Bi-weekly discovery runs.

Uses Groq with an open-ended prompt to find linguistic patterns
that DON'T fit existing dimensions. This is how the system
evolves its own taxonomy over time.

Also tracks per-dimension score distribution shifts to determine
optimal retraining frequency.
"""

import json
import logging
from datetime import datetime

from groq import Groq

from mdc.config import settings
from mdc.dimensions.registry import DIMENSION_REGISTRY

logger = logging.getLogger(__name__)


class DriftDetector:
    """Detect new linguistic patterns and dimension drift."""

    def __init__(self):
        self.client = Groq(api_key=settings.groq_api_key)
        self.model = settings.groq_model

    def discover_new_patterns(self, texts: list[str]) -> dict:
        """
        Run open-ended discovery on a sample of recent posts.

        Asks Groq: "What linguistic patterns do you see that don't fit
        the existing MDC dimensions?"

        Args:
            texts: Sample of recent post texts (aim for ~1000).

        Returns:
            Dict with findings, new patterns, and recommendations.
        """
        # Build a summary of existing dimensions so Groq knows what we already track
        existing_dims = "\n".join(
            f"- {dim.display_name}: {dim.description}" for dim in DIMENSION_REGISTRY
        )

        # Sample a subset for the prompt (can't send 1000 posts in one call)
        # We'll send batches and aggregate
        batch_size = 50
        all_findings = []

        for i in range(0, min(len(texts), 500), batch_size):
            batch = texts[i : i + batch_size]
            batch_text = "\n---\n".join(t[:500] for t in batch)  # Truncate each

            prompt = f"""You are analyzing online forum posts for the MDC linguistic drift detection system.

We currently track these linguistic dimensions:
{existing_dims}

Below are {len(batch)} recent forum posts. Analyze them for linguistic patterns that
DO NOT fit any of the existing dimensions above. We're looking for:

1. NEW types of language shifts that might indicate collective intuition
2. Emerging slang, memes, or expressions that carry predictive weight
3. Structural changes in how people write (not just what words they use)
4. Patterns in tone, framing, or rhetoric that our dimensions miss

For each new pattern you identify, explain:
- What the pattern is
- Why it might be significant for detecting collective intuition
- How common it appears in this sample
- A suggested dimension name and scoring approach

Also note if any existing dimension seems to be captured poorly by its current definition.

Posts:
{batch_text}

Respond in JSON format:
{{
    "new_patterns": [
        {{
            "name": "pattern_name",
            "description": "what it is",
            "significance": "why it matters",
            "prevalence": "how common in sample",
            "suggested_dimension": "name",
            "suggested_scoring": "how to score it"
        }}
    ],
    "dimension_gaps": [
        {{
            "dimension": "existing dimension name",
            "issue": "what it's missing or getting wrong"
        }}
    ],
    "notable_language_shifts": ["any interesting observations"],
    "batch_summary": "one paragraph summary of the linguistic landscape in this batch"
}}"""

            try:
                response = self.client.chat.completions.create(
                    model=self.model,
                    messages=[{"role": "user", "content": prompt}],
                    temperature=0.3,
                    max_tokens=1500,
                    response_format={"type": "json_object"},
                )

                raw = response.choices[0].message.content
                findings = json.loads(raw)
                findings["batch_index"] = i
                findings["batch_size"] = len(batch)
                all_findings.append(findings)

            except Exception as e:
                logger.error(f"Discovery batch {i} failed: {e}")
                continue

        # Aggregate findings across batches
        return self._aggregate_findings(all_findings)

    def measure_dimension_drift(
        self,
        current_scores: dict[str, list[float]],
        baseline_scores: dict[str, list[float]],
    ) -> dict:
        """
        Compare current score distributions to baseline.

        Args:
            current_scores: {dimension_name: [scores from recent batch]}
            baseline_scores: {dimension_name: [scores from training data]}

        Returns:
            Per-dimension drift metrics.
        """
        import statistics

        drift_report = {}

        for dim_name in current_scores:
            current = current_scores[dim_name]
            baseline = baseline_scores.get(dim_name, [])

            if not current or not baseline:
                continue

            current_mean = statistics.mean(current)
            baseline_mean = statistics.mean(baseline)
            current_std = statistics.stdev(current) if len(current) > 1 else 0
            baseline_std = statistics.stdev(baseline) if len(baseline) > 1 else 0

            # Simple drift metric: how many baseline std devs has the mean shifted?
            if baseline_std > 0:
                drift_magnitude = abs(current_mean - baseline_mean) / baseline_std
            else:
                drift_magnitude = abs(current_mean - baseline_mean)

            drift_report[dim_name] = {
                "current_mean": round(current_mean, 4),
                "baseline_mean": round(baseline_mean, 4),
                "mean_shift": round(current_mean - baseline_mean, 4),
                "current_std": round(current_std, 4),
                "baseline_std": round(baseline_std, 4),
                "drift_magnitude": round(drift_magnitude, 4),
                "needs_retraining": drift_magnitude > 1.5,  # >1.5 std devs = significant
            }

        return drift_report

    def _aggregate_findings(self, batch_findings: list[dict]) -> dict:
        """Combine findings from multiple batches."""
        all_patterns = []
        all_gaps = []
        all_shifts = []
        summaries = []

        for findings in batch_findings:
            all_patterns.extend(findings.get("new_patterns", []))
            all_gaps.extend(findings.get("dimension_gaps", []))
            all_shifts.extend(findings.get("notable_language_shifts", []))
            if findings.get("batch_summary"):
                summaries.append(findings["batch_summary"])

        # Deduplicate patterns by name
        seen_patterns = {}
        for p in all_patterns:
            name = p.get("name", "unnamed")
            if name not in seen_patterns:
                seen_patterns[name] = p
            # Could merge/count occurrences here

        return {
            "run_date": datetime.utcnow().isoformat(),
            "batches_processed": len(batch_findings),
            "new_patterns": list(seen_patterns.values()),
            "dimension_gaps": all_gaps,
            "notable_language_shifts": all_shifts,
            "batch_summaries": summaries,
        }
