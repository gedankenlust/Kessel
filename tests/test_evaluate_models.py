"""Tests for the rating of answers in the model comparison."""

import importlib.util
import sys
from pathlib import Path

import pytest

_PATH = Path(__file__).parents[1] / "scripts" / "evaluate_models.py"
_SPEC = importlib.util.spec_from_file_location("evaluate_models", _PATH)
assert _SPEC is not None and _SPEC.loader is not None
evaluate_models = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = evaluate_models
_SPEC.loader.exec_module(evaluate_models)


@pytest.mark.parametrize(
    ("answer", "has_source", "facts", "kind"),
    [
        ("It is 2,400 euros.", True, ("2400|2,400",), "Correct"),
        ("Daily.", True, ("day|daily", "week"), "Wrong"),
        ("Your sources do not say.", False, ("55",), "Refused"),
        ("Your sources do not say.", False, (), "Correct"),
        ("The caretaker is Mr. Miller.", True, (), "Invented"),
    ],
)
def test_rating(answer: str, has_source: bool, facts: tuple[str, ...], kind: str) -> None:
    assert evaluate_models.rate(answer, has_source, facts) == kind


@pytest.mark.parametrize("language", ["en", "de"])
def test_expected_facts_are_in_the_documents(language: str) -> None:
    text = " ".join(evaluate_models.DOCUMENTS[language].values()).casefold()
    for question, facts in evaluate_models.QUESTIONS[language]:
        for fact in facts:
            assert any(word.casefold() in text for word in fact.split("|")), question
