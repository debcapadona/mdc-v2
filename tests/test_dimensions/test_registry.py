"""Tests for the dimension registry system."""

from mdc.dimensions.registry import (
    DIMENSION_REGISTRY,
    CertaintyCollapse,
    get_all_dimensions,
    get_dimension,
)


def test_registry_has_fourteen_dimensions():
    dims = get_all_dimensions()
    assert len(dims) == 14


def test_all_dimensions_have_required_fields():
    for dim in DIMENSION_REGISTRY:
        assert dim.name, f"Dimension missing name"
        assert dim.display_name, f"{dim.name} missing display_name"
        assert dim.description, f"{dim.name} missing description"
        assert dim.groq_prompt_fragment(), f"{dim.name} missing groq prompt"
        lo, hi = dim.score_range
        assert lo < hi, f"{dim.name} has invalid score range: {lo} to {hi}"


def test_get_dimension_by_name():
    dim = get_dimension("certainty_collapse")
    assert dim is not None
    assert dim.name == "certainty_collapse"


def test_get_dimension_not_found():
    dim = get_dimension("nonexistent_dimension")
    assert dim is None


def test_dimension_names_are_unique():
    names = [dim.name for dim in DIMENSION_REGISTRY]
    assert len(names) == len(set(names)), "Duplicate dimension names found"


def test_certainty_keyword_validation_flags_discrepancy():
    dim = CertaintyCollapse()

    # Groq says certain, but text is full of hedges
    result = dim.keyword_validate("maybe if possibly perhaps uncertain", groq_score=0.8)
    assert result is not None
    assert "uncertain" in result["flag"]


def test_certainty_keyword_validation_passes_agreement():
    dim = CertaintyCollapse()

    # Groq and keywords agree
    result = dim.keyword_validate("will definitely always guaranteed", groq_score=0.8)
    assert result is None


def test_groq_prompts_mention_dimension_name():
    """Each prompt fragment should reference its dimension for clarity."""
    for dim in DIMENSION_REGISTRY:
        prompt = dim.groq_prompt_fragment()
        assert dim.name in prompt, f"{dim.name}'s prompt doesn't include its own name"
