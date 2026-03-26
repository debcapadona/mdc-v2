"""
Classification Pipeline — Scores posts via Groq across all 14 MDC dimensions.

Workflow:
    1. Query posts with no PostClassification record (unclassified)
    2. Send each through GroqClassifier
    3. Store PostClassification + DimensionScore rows
    4. Print a summary with cost tracking

Usage (CLI):
    mdc classify               # Classify all pending posts
    mdc classify --limit 100   # Only process 100
    mdc classify --dry-run     # Cost estimate only
"""

import json
import logging
from dataclasses import dataclass, field
from datetime import datetime, timezone

from rich.console import Console
from rich.progress import BarColumn, Progress, SpinnerColumn, TextColumn, TimeElapsedColumn
from rich.table import Table
from sqlalchemy import func

from mdc.classifiers.groq_classifier import ClassificationResult, GroqClassifier
from mdc.db.models import Dimension, DimensionScore, Post, PostClassification
from mdc.db.session import get_db_session
from mdc.dimensions.registry import DIMENSION_REGISTRY, get_dimension

logger = logging.getLogger(__name__)
console = Console()


@dataclass
class ClassifyRunStats:
    """Tracks stats for a classification run."""
    processed: int = 0
    failed: int = 0
    skipped: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    errors: list[str] = field(default_factory=list)

    @property
    def total_tokens(self) -> int:
        return self.prompt_tokens + self.completion_tokens

    @property
    def estimated_cost_usd(self) -> float:
        # Groq Llama 3.1 70B pricing
        input_cost = (self.prompt_tokens / 1_000_000) * 0.59
        output_cost = (self.completion_tokens / 1_000_000) * 0.79
        return round(input_cost + output_cost, 4)


def get_unclassified_posts(limit: int | None, db) -> list[Post]:
    """
    Query posts that don't have a PostClassification yet.
    Ordered oldest first so we build history chronologically.
    """
    query = (
        db.query(Post)
        .outerjoin(PostClassification, Post.id == PostClassification.post_id)
        .filter(PostClassification.id.is_(None))
        .filter(Post.word_count >= 5)  # Skip too-short posts
        .order_by(Post.created_at.asc())
    )
    if limit:
        query = query.limit(limit)
    return query.all()


def _get_dimension_id_map(db) -> dict[str, int]:
    """Build name -> DB id mapping for dimensions."""
    dims = db.query(Dimension).all()
    return {d.name: d.id for d in dims}


def store_classification(
    post_id: str,
    result: ClassificationResult,
    dimension_id_map: dict[str, int],
    db,
) -> None:
    """
    Persist a ClassificationResult to post_classifications + dimension_scores.
    Called inside an existing session — caller manages commit.
    """
    # Create classification record
    classification = PostClassification(
        post_id=post_id,
        classifier="groq",
        classifier_version=result.model,
        classified_at=datetime.now(timezone.utc),
    )
    db.add(classification)
    db.flush()  # Get the ID

    # Store one DimensionScore per dimension
    for dim_name, score in result.scores.items():
        dim_id = dimension_id_map.get(dim_name)
        if dim_id is None:
            logger.warning(f"Unknown dimension in scores: {dim_name}")
            continue

        dim_def = get_dimension(dim_name)

        # Run keyword validation if available
        metadata = None
        if dim_def and hasattr(dim_def, "keyword_validate"):
            post_text = db.query(Post.body).filter(Post.id == post_id).scalar() or ""
            validation = dim_def.keyword_validate(post_text, groq_score=score)
            if validation:
                metadata = json.dumps(validation)

        db.add(
            DimensionScore(
                classification_id=classification.id,
                dimension_id=dim_id,
                score=score,
                metadata_json=metadata,
            )
        )


def run_classification(
    limit: int | None = None,
    dry_run: bool = False,
    batch_commit_size: int = 50,
) -> ClassifyRunStats:
    """
    Main classification pipeline.

    Args:
        limit: Max posts to process. None = all unclassified.
        dry_run: Only estimate cost, don't classify.
        batch_commit_size: Commit to DB every N posts (avoids huge transactions).

    Returns:
        ClassifyRunStats with run metrics.
    """
    stats = ClassifyRunStats()

    # Count pending
    with get_db_session() as db:
        pending_count = (
            db.query(func.count(Post.id))
            .outerjoin(PostClassification, Post.id == PostClassification.post_id)
            .filter(PostClassification.id.is_(None))
            .filter(Post.word_count >= 5)
            .scalar()
        )

    target = min(pending_count, limit) if limit else pending_count
    console.print(f"[bold]Pending posts:[/] {pending_count:,}  |  [bold]Target:[/] {target:,}")

    if target == 0:
        console.print("[yellow]No unclassified posts found. Run `mdc collect` first.[/]")
        return stats

    if dry_run:
        classifier = GroqClassifier()
        estimate = classifier.estimate_cost(target)
        table = Table(title=f"Cost Estimate for {target:,} posts")
        table.add_column("Metric", style="bold")
        table.add_column("Value", justify="right")
        table.add_row("Posts to classify", f"{target:,}")
        table.add_row("Est. input tokens", f"{estimate['estimated_input_tokens']:,}")
        table.add_row("Est. output tokens", f"{estimate['estimated_output_tokens']:,}")
        table.add_row("Est. cost", f"${estimate['estimated_cost_usd']:.4f}")
        table.add_row("Model", estimate["model"])
        table.add_row("Budget remaining ($200 R&D)", f"~${200 - estimate['estimated_cost_usd']:.2f}")
        console.print(table)
        return stats

    # Initialize classifier
    classifier = GroqClassifier()
    console.print(f"[dim]Model: {classifier.model}[/]")

    # Process in batches to keep transactions small
    processed_total = 0

    with Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        BarColumn(),
        TextColumn("{task.completed}/{task.total}"),
        TimeElapsedColumn(),
        console=console,
    ) as progress:
        task = progress.add_task("Classifying...", total=target)

        while processed_total < target:
            batch_limit = min(batch_commit_size, target - processed_total)

            with get_db_session() as db:
                dim_map = _get_dimension_id_map(db)
                posts = get_unclassified_posts(batch_limit, db)

                if not posts:
                    break

                for post in posts:
                    try:
                        text = " ".join(filter(None, [post.title, post.body]))
                        result = classifier.classify(text)

                        store_classification(post.id, result, dim_map, db)

                        stats.processed += 1
                        if result.prompt_tokens:
                            stats.prompt_tokens += result.prompt_tokens
                        if result.completion_tokens:
                            stats.completion_tokens += result.completion_tokens

                    except Exception as e:
                        stats.failed += 1
                        err_msg = f"Failed {post.id}: {e}"
                        stats.errors.append(err_msg)
                        logger.error(err_msg)

                    processed_total += 1
                    progress.advance(task)

                # Commit happens on context manager exit

    return stats


def print_run_summary(stats: ClassifyRunStats, dimension_summary: bool = True) -> None:
    """Print a rich summary table after a classification run."""
    table = Table(title="Classification Run Summary")
    table.add_column("Metric", style="bold")
    table.add_column("Value", justify="right")

    table.add_row("Posts classified", f"{stats.processed:,}")
    table.add_row("Failed", f"[red]{stats.failed}[/]" if stats.failed else "0")
    table.add_row("Input tokens used", f"{stats.prompt_tokens:,}")
    table.add_row("Output tokens used", f"{stats.completion_tokens:,}")
    table.add_row("Estimated cost", f"${stats.estimated_cost_usd:.4f}")

    if stats.errors:
        table.add_row("Sample error", stats.errors[0][:80])

    console.print(table)

    if dimension_summary and stats.processed > 0:
        _print_dimension_summary()


def _print_dimension_summary() -> None:
    """Query and print average scores per dimension for recently classified posts."""
    try:
        with get_db_session() as db:
            rows = (
                db.query(
                    Dimension.name,
                    Dimension.display_name,
                    func.avg(DimensionScore.score).label("avg_score"),
                    func.count(DimensionScore.id).label("count"),
                    func.min(DimensionScore.score).label("min_score"),
                    func.max(DimensionScore.score).label("max_score"),
                )
                .join(DimensionScore, Dimension.id == DimensionScore.dimension_id)
                .group_by(Dimension.id, Dimension.name, Dimension.display_name)
                .order_by(Dimension.name)
                .all()
            )

        if not rows:
            return

        table = Table(title="Dimension Score Summary")
        table.add_column("Dimension", style="bold")
        table.add_column("Count", justify="right")
        table.add_column("Avg", justify="right")
        table.add_column("Min", justify="right")
        table.add_column("Max", justify="right")

        for row in rows:
            avg = row.avg_score or 0
            color = "red" if avg < -0.3 else "green" if avg > 0.3 else "yellow"
            table.add_row(
                row.display_name,
                f"{row.count:,}",
                f"[{color}]{avg:.3f}[/]",
                f"{row.min_score:.3f}",
                f"{row.max_score:.3f}",
            )

        console.print(table)

    except Exception as e:
        logger.debug(f"Couldn't print dimension summary: {e}")
