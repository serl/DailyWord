from datetime import date, timedelta

import pytest

from dailyword import scheduling
from dailyword.models import (
    INTERVAL_DAYS,
    Dictionary,
    Showing,
    Word,
    WordProgress,
)
from dailyword.scheduling import (
    ALREADY_KNOWN_STEP,
    LAST_LEARNING_STEP,
    LEARNING_POOL_SIZE,
    current_showing,
    mark_known,
    previous_word,
    undo_known,
)

TODAY = date(2024, 6, 15)
YESTERDAY = TODAY - timedelta(days=1)
TOMORROW = TODAY + timedelta(days=1)
NEXT_WEEK = TODAY + timedelta(days=7)


@pytest.fixture(autouse=True)
def no_cooldown(monkeypatch):
    monkeypatch.setattr(scheduling, "PRESS_COOLDOWN", timedelta(0))


@pytest.fixture
def dictionary(db):
    return Dictionary.objects.create(name="Test Dictionary", prompt="test prompt")


@pytest.fixture
def add_words(dictionary):
    def _add_words(count):
        start = dictionary.words.count()
        return [
            Word.objects.create(
                dictionary=dictionary, word=f"Word{i}", definition=f"Definition {i}"
            )
            for i in range(start, start + count)
        ]

    return _add_words


@pytest.fixture
def pressed_before(dictionary, add_words):
    """Make the button count as in use, without leaving anything to review."""
    word = add_words(1)[0]
    Showing.objects.create(
        dictionary=dictionary,
        word=word,
        shown_on=TODAY - timedelta(days=100),
        result=Showing.Result.KNOWN,
    )
    WordProgress.objects.create(word=word, step=ALREADY_KNOWN_STEP, due_on=None)
    return word


def show(dictionary, word, shown_on):
    return Showing.objects.create(dictionary=dictionary, word=word, shown_on=shown_on)


class TestCurrentShowing:
    def test_empty_dictionary(self, dictionary):
        assert current_showing(dictionary, TODAY) is None

    def test_same_word_all_day(self, dictionary, add_words):
        add_words(10)

        showing = current_showing(dictionary, TODAY)

        assert showing.shown_on == TODAY
        assert all(current_showing(dictionary, TODAY) == showing for _ in range(5))
        assert Showing.objects.count() == 1

    def test_dictionaries_are_independent(self, dictionary, add_words):
        add_words(1)
        other = Dictionary.objects.create(name="Other", prompt="test prompt")
        other_word = Word.objects.create(dictionary=other, word="Other", definition="O")

        assert current_showing(dictionary, TODAY).word.dictionary == dictionary
        assert current_showing(other, TODAY).word == other_word

    def test_adding_words_keeps_the_current_one(self, dictionary, add_words):
        add_words(3)
        showing = current_showing(dictionary, TODAY)

        add_words(10)

        assert current_showing(dictionary, TODAY) == showing

    def test_deleting_the_current_word_picks_another(self, dictionary, add_words):
        add_words(2)
        word = current_showing(dictionary, TODAY).word

        word.delete()

        assert current_showing(dictionary, TODAY).word in dictionary.words.all()


class TestWithoutButton:
    def test_no_repeats_until_every_word_was_shown(self, dictionary, add_words):
        add_words(10)

        shown = [
            current_showing(dictionary, TODAY + timedelta(days=i)).word.pk
            for i in range(20)
        ]

        assert len(set(shown[:10])) == 10
        assert shown[10:] == shown[:10]

    def test_schedules_nothing(self, dictionary, add_words):
        add_words(3)

        for i in range(5):
            current_showing(dictionary, TODAY + timedelta(days=i))

        assert not WordProgress.objects.exists()

    def test_reviews_are_still_rescheduled(self, dictionary, add_words):
        word = add_words(5)[0]
        WordProgress.objects.create(word=word, due_on=TODAY)

        assert current_showing(dictionary, TODAY).word == word
        assert current_showing(dictionary, TOMORROW).word != word


class TestNewWord:
    def test_press_hides_it_until_one_late_check(self, dictionary, add_words):
        add_words(2)
        word = current_showing(dictionary, TODAY).word

        mark_known(dictionary, TODAY)

        assert word.progress.step == ALREADY_KNOWN_STEP
        assert word.progress.due_on == TODAY + timedelta(days=60)
        assert current_showing(dictionary, TODAY).word != word

    def test_no_press_starts_learning(self, dictionary, pressed_before, add_words):
        word = add_words(1)[0]
        show(dictionary, word, YESTERDAY)

        current_showing(dictionary, TODAY)

        assert word.progress.step == 0
        assert word.progress.due_on == YESTERDAY + timedelta(days=2)

    def test_days_without_display_count_as_one_miss(
        self, dictionary, pressed_before, add_words
    ):
        word = add_words(1)[0]
        show(dictionary, word, TODAY - timedelta(days=10))

        current_showing(dictionary, TODAY)

        assert word.progress.step == 0
        assert word.progress.due_on == TOMORROW


class TestReviewWord:
    @pytest.mark.parametrize("step", range(LAST_LEARNING_STEP))
    def test_press_grows_the_interval(self, dictionary, add_words, step):
        word = add_words(1)[0]
        WordProgress.objects.create(word=word, step=step, due_on=TODAY)
        show(dictionary, word, TODAY)

        mark_known(dictionary, TODAY)

        word.progress.refresh_from_db()
        assert word.progress.step == step + 1
        assert word.progress.due_on == TODAY + timedelta(days=INTERVAL_DAYS[step + 1])

    @pytest.mark.parametrize("step", [LAST_LEARNING_STEP, ALREADY_KNOWN_STEP])
    def test_press_on_last_review_retires(self, dictionary, add_words, step):
        word = add_words(1)[0]
        WordProgress.objects.create(word=word, step=step, due_on=TODAY)
        show(dictionary, word, TODAY)

        mark_known(dictionary, TODAY)

        word.progress.refresh_from_db()
        assert word.progress.due_on is None

    @pytest.mark.parametrize(
        ("step", "expected_step"), [(0, 0), (1, 0), (3, 2), (ALREADY_KNOWN_STEP, 4)]
    )
    def test_no_press_drops_one_step(
        self, dictionary, pressed_before, add_words, step, expected_step
    ):
        word = add_words(1)[0]
        WordProgress.objects.create(word=word, step=step, due_on=YESTERDAY)
        show(dictionary, word, YESTERDAY)

        current_showing(dictionary, TODAY)

        word.progress.refresh_from_db()
        assert word.progress.step == expected_step
        assert word.progress.due_on == YESTERDAY + timedelta(
            days=INTERVAL_DAYS[expected_step]
        )

    @pytest.mark.parametrize("due_on", [None, TOMORROW])
    @pytest.mark.parametrize("press", [True, False])
    def test_showing_ahead_of_schedule_changes_nothing(
        self, dictionary, pressed_before, add_words, due_on, press
    ):
        word = add_words(1)[0]
        WordProgress.objects.create(word=word, step=3, due_on=due_on)
        show(dictionary, word, YESTERDAY)

        if press:
            mark_known(dictionary, YESTERDAY)
        else:
            current_showing(dictionary, TODAY)

        word.progress.refresh_from_db()
        assert word.progress.step == 3
        assert word.progress.due_on == due_on


class TestNextWord:
    def test_most_overdue_review_comes_before_new_words(self, dictionary, add_words):
        late, later, _new, upcoming = add_words(4)
        WordProgress.objects.create(word=late, due_on=YESTERDAY)
        WordProgress.objects.create(word=later, due_on=YESTERDAY - timedelta(days=1))
        WordProgress.objects.create(word=upcoming, due_on=TOMORROW)

        assert current_showing(dictionary, TODAY).word == later

    def test_new_word_when_nothing_is_due(self, dictionary, add_words):
        upcoming, retired, new = add_words(3)
        WordProgress.objects.create(word=upcoming, due_on=TOMORROW)
        WordProgress.objects.create(word=retired, step=4, due_on=None)

        assert current_showing(dictionary, TODAY).word == new

    def test_words_being_learned_come_before_easy_ones(self, dictionary, add_words):
        *easy, first, second = add_words(6)
        for word in easy:
            WordProgress.objects.create(word=word, step=4, due_on=None)
        for word in (first, second):
            WordProgress.objects.create(word=word, step=1, due_on=NEXT_WEEK)

        shown = []
        for _ in range(4):
            shown.append(current_showing(dictionary, TODAY).word)
            mark_known(dictionary, TODAY)

        assert set(shown[:2]) == {first, second}
        assert shown[2:] == shown[:2]

    def test_word_due_tomorrow_is_not_shown_today(self, dictionary, add_words):
        easy, learning = add_words(2)
        WordProgress.objects.create(word=easy, step=4, due_on=None)
        WordProgress.objects.create(word=learning, step=1, due_on=TOMORROW)

        assert current_showing(dictionary, TODAY).word == easy
        assert current_showing(dictionary, TOMORROW).word == learning

    def test_press_always_changes_the_word(self, dictionary, add_words):
        easy, learning = add_words(2)
        WordProgress.objects.create(word=easy, step=4, due_on=None)
        WordProgress.objects.create(word=learning, step=1, due_on=NEXT_WEEK)
        assert current_showing(dictionary, TODAY).word == learning

        mark_known(dictionary, TODAY)

        assert current_showing(dictionary, TODAY).word == easy

    def test_least_recently_shown_when_there_is_nothing_else(
        self, dictionary, add_words
    ):
        words = add_words(3)
        for word in words:
            WordProgress.objects.create(word=word, step=4, due_on=None)
            Showing.objects.create(
                dictionary=dictionary,
                word=word,
                shown_on=YESTERDAY,
                result=Showing.Result.KNOWN,
            )

        assert current_showing(dictionary, TODAY).word == words[0]

    def test_new_word_gets_a_turn_after_a_missed_review(
        self, dictionary, pressed_before, add_words
    ):
        missed, due, new = add_words(3)
        WordProgress.objects.create(word=missed, due_on=YESTERDAY)
        WordProgress.objects.create(word=due, due_on=YESTERDAY)
        show(dictionary, missed, YESTERDAY)

        assert current_showing(dictionary, TODAY).word == new

    def test_no_turn_for_new_words_when_learning_too_many(
        self, dictionary, pressed_before, add_words
    ):
        *learning, _new = add_words(LEARNING_POOL_SIZE + 1)
        for word in learning:
            WordProgress.objects.create(word=word, due_on=YESTERDAY)
        show(dictionary, learning[0], YESTERDAY)

        assert current_showing(dictionary, TODAY).word in learning[1:]


class TestMarkKnown:
    def test_nothing_on_display(self, dictionary, add_words):
        add_words(1)

        mark_known(dictionary, TODAY)

        assert not Showing.objects.exists()
        assert not WordProgress.objects.exists()

    def test_applies_to_the_word_on_display_even_after_midnight(
        self, dictionary, add_words
    ):
        add_words(3)
        word = current_showing(dictionary, YESTERDAY).word

        mark_known(dictionary, TODAY)

        assert word.progress.step == ALREADY_KNOWN_STEP
        assert WordProgress.objects.count() == 1
        showing = current_showing(dictionary, TODAY)
        assert showing.word != word
        assert showing.shown_on == TODAY

    def test_counts_when_the_word_became_due_after_midnight(
        self, dictionary, add_words
    ):
        word = add_words(2)[0]
        WordProgress.objects.create(word=word, step=1, due_on=TODAY)
        show(dictionary, word, YESTERDAY)

        mark_known(dictionary, TODAY)

        word.progress.refresh_from_db()
        assert word.progress.step == 2
        assert current_showing(dictionary, TODAY).word != word

    def test_ignores_presses_during_cooldown(self, dictionary, add_words, monkeypatch):
        monkeypatch.setattr(scheduling, "PRESS_COOLDOWN", timedelta(seconds=5))
        add_words(3)
        showing = current_showing(dictionary, TODAY)

        mark_known(dictionary, TODAY)
        assert current_showing(dictionary, TODAY) == showing

        Showing.objects.update(updated_at=showing.updated_at - timedelta(seconds=6))
        mark_known(dictionary, TODAY)
        assert current_showing(dictionary, TODAY) != showing


class TestUndoKnown:
    def test_new_word_is_new_again(self, dictionary, add_words):
        add_words(3)
        showing = current_showing(dictionary, TODAY)
        mark_known(dictionary, TODAY)

        undo_known(dictionary, TODAY)

        assert current_showing(dictionary, TODAY) == showing
        assert Showing.objects.count() == 1
        assert not WordProgress.objects.exists()

    @pytest.mark.parametrize(
        ("step", "due_on"),
        [
            (0, TODAY),
            (2, YESTERDAY),
            (LAST_LEARNING_STEP, TODAY),
            (ALREADY_KNOWN_STEP, TODAY),
            (3, TOMORROW),
            (LAST_LEARNING_STEP, None),
        ],
    )
    def test_restores_the_schedule(self, dictionary, add_words, step, due_on):
        word = add_words(2)[0]
        WordProgress.objects.create(word=word, step=step, due_on=due_on)
        show(dictionary, word, TODAY)
        mark_known(dictionary, TODAY)

        undo_known(dictionary, TODAY)

        word.progress.refresh_from_db()
        assert word.progress.step == step
        assert word.progress.due_on == due_on
        assert current_showing(dictionary, TODAY).word == word

    def test_goes_back_one_press_at_a_time(self, dictionary, add_words):
        add_words(3)
        first = current_showing(dictionary, TODAY)
        mark_known(dictionary, TODAY)
        second = current_showing(dictionary, TODAY)
        mark_known(dictionary, TODAY)

        undo_known(dictionary, TODAY)
        assert current_showing(dictionary, TODAY) == second

        undo_known(dictionary, TODAY)
        assert current_showing(dictionary, TODAY) == first

    def test_word_stays_for_the_day_when_it_was_shown_before_midnight(
        self, dictionary, add_words
    ):
        add_words(3)
        showing = current_showing(dictionary, YESTERDAY)
        mark_known(dictionary, TODAY)

        undo_known(dictionary, TODAY)

        assert current_showing(dictionary, TODAY) == showing

    def test_does_nothing_without_a_press_to_undo(self, dictionary, add_words):
        add_words(3)
        undo_known(dictionary, TODAY)
        showing = current_showing(dictionary, TODAY)

        undo_known(dictionary, TODAY)

        assert current_showing(dictionary, TODAY) == showing

    def test_does_nothing_when_the_last_word_was_missed(self, dictionary, add_words):
        add_words(3)
        current_showing(dictionary, YESTERDAY)
        mark_known(dictionary, YESTERDAY)
        showing = current_showing(dictionary, TODAY)

        undo_known(dictionary, TODAY)

        assert current_showing(dictionary, TODAY) == showing

    def test_works_when_the_next_word_was_deleted(self, dictionary, add_words):
        add_words(3)
        showing = current_showing(dictionary, TODAY)
        mark_known(dictionary, TODAY)
        current_showing(dictionary, TODAY).word.delete()

        undo_known(dictionary, TODAY)

        assert current_showing(dictionary, TODAY) == showing

    def test_starts_a_cooldown(self, dictionary, add_words, monkeypatch):
        add_words(3)
        showing = current_showing(dictionary, TODAY)
        mark_known(dictionary, TODAY)
        Showing.objects.update(updated_at=showing.updated_at - timedelta(minutes=1))
        monkeypatch.setattr(scheduling, "PRESS_COOLDOWN", timedelta(seconds=5))

        undo_known(dictionary, TODAY)
        mark_known(dictionary, TODAY)

        assert current_showing(dictionary, TODAY) == showing


class TestPreviousWord:
    def test_first_showing(self, dictionary, add_words):
        add_words(2)

        assert previous_word(current_showing(dictionary, TODAY)) is None

    def test_after_a_press(self, dictionary, add_words):
        add_words(2)
        word = current_showing(dictionary, TODAY).word

        mark_known(dictionary, TODAY)

        assert previous_word(current_showing(dictionary, TODAY)) == word

    def test_skips_the_current_word(self, dictionary, add_words):
        add_words(1)
        current_showing(dictionary, YESTERDAY)

        assert previous_word(current_showing(dictionary, TODAY)) is None
