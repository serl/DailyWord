from django.core.validators import MaxValueValidator
from django.db import models
from django.urls import reverse
from django.utils.text import slugify

INTERVAL_DAYS = (2, 3, 7, 16, 35, 60)


class Timestamped(models.Model):
    """Abstract base class with created and updated timestamps."""

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True


class Dictionary(Timestamped):
    """A collection of words organized by theme or language."""

    name = models.CharField(max_length=255)
    slug = models.SlugField(max_length=255, unique=True, blank=True)
    prompt = models.TextField(
        help_text="Prompt used for AI word generation, for example: 'vocabulary words related to cooking at beginner level'",
    )

    class Meta(Timestamped.Meta):
        verbose_name_plural = "dictionaries"
        ordering = ["name"]

    def __str__(self) -> str:
        return self.name

    def save(self, *args, **kwargs) -> None:
        if not self.slug:
            self.slug = slugify(self.name)
        super().save(*args, **kwargs)

    def get_absolute_url(self) -> str:
        """Return the URL for this dictionary's detail view."""
        return reverse(
            "dailyword:day-image",
            kwargs={
                "dictionary_slug": self.slug,
                "width": 512,
                "height": 256,
            },
        )


class Word(Timestamped):
    """A word with its definition."""

    dictionary = models.ForeignKey(
        Dictionary, on_delete=models.CASCADE, related_name="words"
    )
    word = models.CharField(max_length=255)
    definition = models.TextField()
    example_sentence = models.TextField(blank=True)
    pronunciation = models.CharField(max_length=255, blank=True)
    part_of_speech = models.CharField(max_length=50, blank=True)

    class Meta(Timestamped.Meta):
        ordering = ["word"]
        unique_together = ["dictionary", "word"]

    def __str__(self) -> str:
        return f"{self.word} ({self.dictionary.name})"


class WordProgress(Timestamped):
    """How well a word is known, and when to show it again."""

    word = models.OneToOneField(Word, on_delete=models.CASCADE, related_name="progress")
    step = models.PositiveSmallIntegerField(
        default=0, validators=[MaxValueValidator(len(INTERVAL_DAYS) - 1)]
    )
    due_on = models.DateField(
        null=True,
        blank=True,
        help_text="Empty once the word is learned",
    )

    class Meta(Timestamped.Meta):
        verbose_name_plural = "word progress"

    def __str__(self) -> str:
        status = f"due on {self.due_on}" if self.due_on else "learned"
        return f"{self.word.word}: {status}"


class Showing(Timestamped):
    """A word put on display. The one without a result is there right now."""

    class Result(models.TextChoices):
        KNOWN = "known"
        MISSED = "missed"

    dictionary = models.ForeignKey(
        Dictionary, on_delete=models.CASCADE, related_name="showings"
    )
    word = models.ForeignKey(Word, on_delete=models.CASCADE, related_name="showings")
    shown_on = models.DateField()
    result = models.CharField(max_length=10, choices=Result, blank=True)
    step_before = models.PositiveSmallIntegerField(
        null=True, help_text="Step of the word before the press, empty if it was new"
    )
    due_on_before = models.DateField(null=True)

    class Meta(Timestamped.Meta):
        constraints = [
            models.UniqueConstraint(
                fields=["dictionary"],
                condition=models.Q(result=""),
                name="one_showing_on_display_per_dictionary",
            )
        ]

    def __str__(self) -> str:
        return f"{self.word.word} on {self.shown_on}"
