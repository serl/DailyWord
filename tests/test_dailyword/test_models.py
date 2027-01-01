from datetime import date

import pytest
from django.core.exceptions import ValidationError
from django.db import IntegrityError

from dailyword.models import Dictionary, Showing, Word, WordProgress


@pytest.fixture
def dictionary(db):
    """Create a test dictionary."""
    return Dictionary.objects.create(
        name="Test Dictionary",
        prompt="vocabulary words for testing",
    )


@pytest.fixture
def word(dictionary):
    """Create a test word."""
    return Word.objects.create(
        dictionary=dictionary,
        word="Example",
        definition="A thing characteristic of its kind",
        example_sentence="This is an example sentence.",
        pronunciation="/igzaempel/",
        part_of_speech="noun",
    )


class TestDictionary:
    def test_str(self, dictionary):
        assert str(dictionary) == "Test Dictionary"

    def test_auto_slug_generation(self, db):
        dictionary = Dictionary.objects.create(
            name="My Test Dictionary",
            prompt="test prompt",
        )
        assert dictionary.slug == "my-test-dictionary"

    def test_manual_slug(self, db):
        dictionary = Dictionary.objects.create(
            name="Test Dictionary",
            slug="custom-slug",
            prompt="test prompt",
        )
        assert dictionary.slug == "custom-slug"

    def test_ordering(self, db):
        Dictionary.objects.create(name="Zebra", prompt="test")
        Dictionary.objects.create(name="Apple", prompt="test")
        Dictionary.objects.create(name="Mango", prompt="test")

        names = list(Dictionary.objects.values_list("name", flat=True))
        assert names == ["Apple", "Mango", "Zebra"]

    def test_get_absolute_url(self, dictionary):
        url = dictionary.get_absolute_url()
        assert url == "/test-dictionary/512x256/"


class TestWord:
    def test_str(self, word):
        assert str(word) == "Example (Test Dictionary)"

    def test_ordering(self, dictionary):
        Word.objects.create(dictionary=dictionary, word="Zebra", definition="Z")
        Word.objects.create(dictionary=dictionary, word="Apple", definition="A")
        Word.objects.create(dictionary=dictionary, word="Mango", definition="M")

        words = list(dictionary.words.values_list("word", flat=True))
        assert words == ["Apple", "Mango", "Zebra"]

    def test_unique_together_word_dictionary(self, dictionary):
        Word.objects.create(
            dictionary=dictionary,
            word="Test",
            definition="First",
        )

        with pytest.raises(IntegrityError):
            Word.objects.create(
                dictionary=dictionary,
                word="Test",  # Same word in same dictionary
                definition="Second",
            )

    def test_same_word_different_dictionaries(self, db):
        dict1 = Dictionary.objects.create(name="Dictionary 1", prompt="test")
        dict2 = Dictionary.objects.create(name="Dictionary 2", prompt="test")

        # Same word in different dictionaries should work
        Word.objects.create(
            dictionary=dict1,
            word="Test",
            definition="First",
        )
        word2 = Word.objects.create(
            dictionary=dict2,
            word="Test",
            definition="Second",
        )
        assert word2.word == "Test"

    def test_optional_fields(self, dictionary):
        word = Word.objects.create(
            dictionary=dictionary,
            word="Minimal",
            definition="Just the essentials",
        )
        assert word.example_sentence == ""
        assert word.pronunciation == ""
        assert word.part_of_speech == ""


class TestWordProgress:
    def test_str(self, word):
        progress = WordProgress.objects.create(word=word, due_on=date(2024, 1, 1))
        assert str(progress) == "Example: due on 2024-01-01"

    def test_str_learned(self, word):
        progress = WordProgress.objects.create(word=word, step=4)
        assert str(progress) == "Example: learned"

    def test_step_has_a_maximum(self, word):
        WordProgress(word=word, step=5).full_clean()

        with pytest.raises(ValidationError, match="step"):
            WordProgress(word=word, step=6).full_clean()


class TestShowing:
    def test_str(self, dictionary, word):
        showing = Showing.objects.create(
            dictionary=dictionary, word=word, shown_on=date(2024, 1, 1)
        )
        assert str(showing) == "Example on 2024-01-01"

    def test_only_one_on_display_per_dictionary(self, dictionary, word):
        Showing.objects.create(
            dictionary=dictionary, word=word, shown_on=date(2024, 1, 1)
        )

        with pytest.raises(IntegrityError):
            Showing.objects.create(
                dictionary=dictionary, word=word, shown_on=date(2024, 1, 2)
            )
