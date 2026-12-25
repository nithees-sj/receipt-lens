"""Shop names are compared after normalising, for learned categories and likely repeats."""

import unicodedata

import pytest

from receipt_lens.repo.bills import normalise_shop


@pytest.mark.parametrize(
    ("printed", "normalised"),
    [
        ("Shree Ganesh Kirana Stores", "shree ganesh kirana stores"),
        ("  MORE   Supermarket!! ", "more supermarket"),
        ("Bread & Butter", "bread and butter"),
        ("D-Mart (Kandivali)", "d mart kandivali"),
    ],
)
def test_case_punctuation_and_spaces_do_not_matter(printed: str, normalised: str) -> None:
    assert normalise_shop(printed) == normalised


@pytest.mark.parametrize(
    ("one", "other"),
    [
        ("राम मेडिकल", "रोम मेडिकल"),  # a vowel sign is part of the word
        ("गुप्ता स्टोर", "गुप्त स्टोर"),
        ("சரவணா ஸ்டோர்ஸ்", "சரவண ஸ்டோர்ஸ்"),
        ("Café Coffee", "Cafe Coffee"),
    ],
)
def test_different_shops_in_indian_scripts_stay_different(one: str, other: str) -> None:
    assert normalise_shop(one) != normalise_shop(other)


def test_the_same_letters_typed_two_ways_are_the_same_shop() -> None:
    composed = "Café Coffee"
    decomposed = unicodedata.normalize("NFD", composed)
    assert composed != decomposed
    assert normalise_shop(composed) == normalise_shop(decomposed)
