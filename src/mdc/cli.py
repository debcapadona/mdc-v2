"""
MDC CLI — Single entry point for all operations.

Usage:
    mdc collect           # Run daily collection
    mdc classify          # Classify unscored posts via Groq
    mdc discover          # Run bi-weekly drift detection
    mdc train <dimension> # Train BERT for a specific dimension
    mdc serve             # Start the API server
    mdc cost-estimate     # Estimate Groq costs for pending work
    mdc db init           # Initialize database tables
    mdc db migrate        # Run Alembic migrations
"""

import click
from rich.console import Console
from rich.table import Table

console = Console()


@click.group()
def cli():
    """MDC — Market Dynamics Classifier"""
    pass


@cli.command()
@click.option("--source", multiple=True, help="Specific source(s) to collect from")
@click.option("--limit", default=None, type=int, help="Max posts per source")
@click.option("--dry-run", is_flag=True, help="Show what would be collected")
def collect(source, limit, dry_run):
    """Run data collection from all or specific sources."""
    from mdc.pipeline.collect import COLLECTOR_REGISTRY, run_collection

    if not source:
        sources = None  # All sources
        console.print("[bold green]Collecting from all sources...[/]")
    else:
        sources = list(source)
        console.print(f"[bold green]Collecting from: {', '.join(sources)}[/]")

    # Show available sources
    if dry_run:
        table = Table(title="Available Collectors")
        table.add_column("Source")
        table.add_column("Display Name")
        table.add_column("Status")
        for name, cls in COLLECTOR_REGISTRY.items():
            inst = cls()
            errors = inst.validate_config()
            status = "[red]Missing config[/]" if errors else "[green]Ready[/]"
            table.add_row(name, inst.display_name, status)
        console.print(table)
        return

    import logging
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")

    stats = run_collection(sources=sources, limit=limit, dry_run=dry_run)

    # Print results
    table = Table(title="Collection Results")
    table.add_column("Source")
    table.add_column("Status")
    table.add_column("Collected")
    table.add_column("Stored")
    for name, info in stats.items():
        table.add_row(
            name,
            info.get("status", "?"),
            str(info.get("collected", "-")),
            str(info.get("stored", "-")),
        )
    console.print(table)


@cli.command()
@click.option("--limit", default=None, type=int, help="Max posts to classify")
@click.option("--dry-run", is_flag=True, help="Estimate cost without classifying")
def classify(limit, dry_run):
    """Classify unscored posts via Groq."""
    import logging
    logging.basicConfig(level=logging.WARNING)  # Suppress noise during classification

    try:
        from mdc.pipeline.classify import print_run_summary, run_classification
    except ImportError as e:
        console.print(f"[red]Import error: {e}[/]")
        return

    if dry_run:
        console.print("[bold cyan]Dry run — estimating cost only[/]")

    stats = run_classification(limit=limit, dry_run=dry_run)

    if not dry_run:
        print_run_summary(stats)


@cli.command()
def discover():
    """Run bi-weekly drift detection."""
    console.print("[bold cyan]Running discovery...[/]")
    console.print("[yellow]Not yet implemented — need classified data first![/]")


@cli.command()
@click.argument("dimension")
def train(dimension):
    """Train BERT for a specific dimension."""
    console.print(f"[bold magenta]Training BERT for: {dimension}[/]")
    console.print("[yellow]Not yet implemented — need Groq labels first![/]")


@cli.command()
@click.option("--port", default=8000, help="Port to serve on")
def serve(port):
    """Start the API server."""
    import uvicorn

    console.print(f"[bold green]Starting MDC API on port {port}...[/]")
    uvicorn.run("mdc.api.app:app", host="0.0.0.0", port=port, reload=True)


@cli.group()
def db():
    """Database management commands."""
    pass


@db.command("init")
def db_init():
    """Initialize database tables."""
    from mdc.db.models import Base
    from mdc.db.session import engine

    console.print("[bold green]Creating database tables...[/]")
    Base.metadata.create_all(engine)
    console.print("[green]✓ Tables created[/]")

    # Seed dimensions
    _seed_dimensions()


@db.command("migrate")
def db_migrate():
    """Run Alembic migrations."""
    console.print("[yellow]Alembic migrations not yet configured.[/]")
    console.print("For now, use: mdc db init")


def _seed_dimensions():
    """Insert dimension definitions into the database."""
    from mdc.db.models import Dimension
    from mdc.db.session import get_db_session
    from mdc.dimensions.registry import DIMENSION_REGISTRY

    with get_db_session() as db:
        for dim in DIMENSION_REGISTRY:
            existing = db.query(Dimension).filter_by(name=dim.name).first()
            if not existing:
                db.add(
                    Dimension(
                        name=dim.name,
                        display_name=dim.display_name,
                        description=dim.description,
                        score_min=dim.score_range[0],
                        score_max=dim.score_range[1],
                    )
                )
                console.print(f"  [green]+ {dim.display_name}[/]")
            else:
                console.print(f"  [dim]= {dim.display_name} (exists)[/]")

    console.print("[green]✓ Dimensions seeded[/]")


@cli.command("dimensions")
def list_dimensions():
    """List all registered MDC dimensions."""
    from mdc.dimensions.registry import DIMENSION_REGISTRY

    table = Table(title="MDC Dimensions")
    table.add_column("#", style="bold")
    table.add_column("Name")
    table.add_column("Display Name")
    table.add_column("Range")
    table.add_column("Description", max_width=60)

    for i, dim in enumerate(DIMENSION_REGISTRY, 1):
        lo, hi = dim.score_range
        table.add_row(
            str(i),
            dim.name,
            dim.display_name,
            f"{lo} to {hi}",
            dim.description[:60] + "...",
        )

    console.print(table)


@cli.command("cost-estimate")
@click.option("--posts", default=10000, help="Number of posts to estimate for")
def cost_estimate(posts):
    """Estimate Groq classification costs."""
    from mdc.classifiers.groq_classifier import GroqClassifier

    classifier = GroqClassifier()
    estimate = classifier.estimate_cost(posts)

    table = Table(title=f"Cost Estimate for {posts:,} posts")
    table.add_column("Metric", style="bold")
    table.add_column("Value", justify="right")

    table.add_row("Posts", f"{estimate['num_posts']:,}")
    table.add_row("Input tokens", f"{estimate['estimated_input_tokens']:,}")
    table.add_row("Output tokens", f"{estimate['estimated_output_tokens']:,}")
    table.add_row("Estimated cost", f"${estimate['estimated_cost_usd']:.4f}")
    table.add_row("Model", estimate["model"])

    console.print(table)
    console.print(f"\n[dim]$200 budget covers ~{int(200 / max(estimate['estimated_cost_usd'], 0.0001)) * posts:,} posts[/]")


if __name__ == "__main__":
    cli()
