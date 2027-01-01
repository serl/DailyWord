from datetime import date, timedelta

from django.db import transaction
from django.db.models import F, Max, Q
from django.utils import timezone

from .models import INTERVAL_DAYS, Dictionary, Showing, Word, WordProgress

LAST_LEARNING_STEP = 4
ALREADY_KNOWN_STEP = 5

LEARNING_POOL_SIZE = 15
PRESS_COOLDOWN = timedelta(seconds=5)


@transaction.atomic
def current_showing(dictionary: Dictionary, today: date) -> Showing | None:
    """Return what to display today, moving to the next word when the day changed."""
    showing = _lock_showing_on_display(dictionary)
    if showing and showing.shown_on >= today:
        return showing

    missed_review = False
    if showing:
        missed_review = _mark_missed(showing, last_day=today - timedelta(days=1))
    return _show_next(dictionary, today, prefer_new=missed_review)


@transaction.atomic
def mark_known(dictionary: Dictionary, today: date) -> None:
    """Record that the word on display is known, and move to the next one."""
    showing = _lock_showing_on_display(dictionary)
    if not showing or timezone.now() - showing.updated_at < PRESS_COOLDOWN:
        return

    progress = _get_progress(showing.word)
    showing.result = Showing.Result.KNOWN
    if progress:
        showing.step_before = progress.step
        showing.due_on_before = progress.due_on
    showing.save()

    if not progress:
        _schedule(WordProgress(word=showing.word), ALREADY_KNOWN_STEP, today)
    elif _is_due(progress, today):
        if progress.step >= LAST_LEARNING_STEP:
            progress.due_on = None
            progress.save()
        else:
            _schedule(progress, progress.step + 1, today)

    _show_next(dictionary, today)


@transaction.atomic
def undo_known(dictionary: Dictionary, today: date) -> None:
    """Put the word that was just marked as known back on display, as it was before."""
    on_display = _lock_showing_on_display(dictionary)
    undone = dictionary.showings.exclude(result="").order_by("-pk").first()
    if not undone or undone.result != Showing.Result.KNOWN:
        return

    if undone.step_before is None:
        WordProgress.objects.filter(word=undone.word_id).delete()
    else:
        WordProgress.objects.update_or_create(
            word=undone.word,
            defaults={"step": undone.step_before, "due_on": undone.due_on_before},
        )

    if on_display:
        on_display.delete()
    undone.result = ""
    undone.shown_on = today
    undone.step_before = None
    undone.due_on_before = None
    undone.save()


def previous_word(showing: Showing) -> Word | None:
    """Return the last word that was on display before this one."""
    previous = (
        showing.dictionary.showings.filter(pk__lt=showing.pk)
        .exclude(word=showing.word_id)
        .select_related("word")
        .order_by("-pk")
        .first()
    )
    return previous.word if previous else None


def _lock_showing_on_display(dictionary: Dictionary) -> Showing | None:
    Dictionary.objects.select_for_update().get(pk=dictionary.pk)
    return dictionary.showings.select_related("word").filter(result="").first()


def _mark_missed(showing: Showing, last_day: date) -> bool:
    """Record that nobody pressed the button, and return whether this was a review."""
    showing.result = Showing.Result.MISSED
    showing.save()

    progress = _get_progress(showing.word)
    if not progress:
        # A missing press means nothing on dictionaries that have no button.
        if showing.dictionary.showings.filter(result=Showing.Result.KNOWN).exists():
            _schedule(WordProgress(word=showing.word), 0, last_day)
        return False
    if not _is_due(progress, showing.shown_on):
        return False
    _schedule(progress, max(progress.step - 1, 0), last_day)
    return True


def _get_progress(word: Word) -> WordProgress | None:
    return WordProgress.objects.filter(word=word).first()


def _is_due(progress: WordProgress, on: date) -> bool:
    return progress.due_on is not None and progress.due_on <= on


def _schedule(progress: WordProgress, step: int, answered_on: date) -> None:
    progress.step = step
    progress.due_on = answered_on + timedelta(days=INTERVAL_DAYS[step])
    progress.save()


def _show_next(
    dictionary: Dictionary, today: date, *, prefer_new: bool = False
) -> Showing | None:
    word = _pick_next(dictionary, today, prefer_new=prefer_new)
    if not word:
        return None
    return Showing.objects.create(dictionary=dictionary, word=word, shown_on=today)


def _pick_next(dictionary: Dictionary, today: date, *, prefer_new: bool) -> Word | None:
    least_recently_shown = dictionary.words.annotate(
        last_showing=Max("showings__pk")
    ).order_by(F("last_showing").asc(nulls_first=True), "?")

    due = (
        dictionary.words.filter(progress__due_on__lte=today)
        .order_by("progress__due_on", "progress__step")
        .first()
    )
    new = least_recently_shown.filter(progress=None).first()
    is_learning = Q(
        progress__step__lte=LAST_LEARNING_STEP, progress__due_on__isnull=False
    )
    learning_count = dictionary.words.filter(is_learning).count()
    if prefer_new and new and learning_count < LEARNING_POOL_SIZE:
        return new

    last = dictionary.showings.order_by("-pk").first()
    early = least_recently_shown.exclude(pk=last.word_id if last else None).exclude(
        progress__due_on=today + timedelta(days=1)
    )
    return (
        due
        or new
        or early.filter(is_learning).first()
        or early.first()
        or least_recently_shown.first()
    )
