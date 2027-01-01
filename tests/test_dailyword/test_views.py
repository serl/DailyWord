import io
from datetime import date, timedelta
from unittest.mock import patch

import pytest
from django.test import Client
from django.utils import timezone
from PIL import Image

from dailyword.models import Dictionary, Showing, Word
from dailyword.views import PngResponse


@pytest.fixture
def client():
    return Client()


@pytest.fixture
def dictionary(db):
    return Dictionary.objects.create(
        name="Test Dictionary",
        slug="test-dictionary",
        prompt="test prompt",
    )


@pytest.fixture
def word(dictionary):
    """Create a word with all fields populated."""
    return Word.objects.create(
        dictionary=dictionary,
        word="Ephemeral",
        definition="Lasting for a very short time.",
        example_sentence="The ephemeral beauty of cherry blossoms reminds us to appreciate the moment.",
        pronunciation="ih-FEM-er-uhl",
        part_of_speech="adjective",
    )


class TestPngResponse:
    def test_sets_content_type(self):
        response = PngResponse(b"test content")
        assert response["Content-Type"] == "image/png"

    def test_content_length_matches_actual_content(self):
        content = b"x" * 1000
        response = PngResponse(content)
        assert response["Content-Length"] == "1000"


class TestDailyWordImageView:
    def test_returns_image_for_valid_dictionary(self, client, word):
        with patch("dailyword.views.date") as mock_date:
            mock_date.today.return_value = date(2024, 1, 1)
            response = client.get("/test-dictionary/512x256/")

        assert response.status_code == 200
        assert response["Content-Type"] == "image/png"
        assert "Content-Length" in response
        assert int(response["Content-Length"]) == len(response.content)

        img = Image.open(io.BytesIO(response.content))
        assert img.format == "PNG"

    def test_returns_grayscale_image(self, client, word):
        with patch("dailyword.views.date") as mock_date:
            mock_date.today.return_value = date(2024, 1, 1)
            response = client.get("/test-dictionary/512x256/")

        img = Image.open(io.BytesIO(response.content))
        assert img.mode == "L"

    def test_respects_requested_dimensions(self, client, word):
        with patch("dailyword.views.date") as mock_date:
            mock_date.today.return_value = date(2024, 1, 1)
            response = client.get("/test-dictionary/800x600/")

        img = Image.open(io.BytesIO(response.content))
        assert img.size == (800, 600)

    def test_clamps_small_dimensions(self, client, word):
        with patch("dailyword.views.date") as mock_date:
            mock_date.today.return_value = date(2024, 1, 1)
            response = client.get("/test-dictionary/10x10/")

        img = Image.open(io.BytesIO(response.content))
        assert img.size == (100, 100)

    def test_clamps_large_dimensions(self, client, word):
        with patch("dailyword.views.date") as mock_date:
            mock_date.today.return_value = date(2024, 1, 1)
            response = client.get("/test-dictionary/10000x10000/")

        img = Image.open(io.BytesIO(response.content))
        assert img.size == (4096, 4096)

    def test_dictionary_not_found(self, client, db):
        response = client.get("/nonexistent/512x256/")

        assert response.status_code == 200
        assert response["Content-Type"] == "image/png"
        assert "Content-Length" in response
        assert int(response["Content-Length"]) == len(response.content)

        img = Image.open(io.BytesIO(response.content))
        assert img.format == "PNG"
        assert img.mode == "L"

    def test_empty_dictionary(self, client, dictionary):
        response = client.get("/test-dictionary/512x256/")

        assert response.status_code == 200
        assert response["Content-Type"] == "image/png"
        assert "Content-Length" in response
        assert int(response["Content-Length"]) == len(response.content)

        img = Image.open(io.BytesIO(response.content))
        assert img.format == "PNG"
        assert img.mode == "L"

    def test_unchanged_image_is_not_sent_again(self, client, word):
        with patch("dailyword.views.date") as mock_date:
            mock_date.today.return_value = date(2024, 1, 1)
            first = client.get("/test-dictionary/512x256/")
            second = client.get(
                "/test-dictionary/512x256/", headers={"if-none-match": first["ETag"]}
            )

        assert second.status_code == 304
        assert second["ETag"] == first["ETag"]
        assert second.content == b""

    def test_changed_image_is_sent_again(self, client, word):
        with patch("dailyword.views.date") as mock_date:
            mock_date.today.return_value = date(2024, 1, 1)
            first = client.get("/test-dictionary/512x256/")
            word.definition = "Short-lived."
            word.save()
            second = client.get(
                "/test-dictionary/512x256/", headers={"if-none-match": first["ETag"]}
            )

        assert second.status_code == 200
        assert second["ETag"] != first["ETag"]
        assert second.content != first.content

    def test_loading_the_image_never_changes_the_word(self, client, dictionary, word):
        Word.objects.create(dictionary=dictionary, word="Other", definition="Other")

        first = client.get("/test-dictionary/512x256/")
        second = client.get("/test-dictionary/512x256/")

        assert first.content == second.content
        assert Showing.objects.count() == 1


class TestButtonView:
    URL = "/test-dictionary/known/"
    HEADERS = {"Authorization": "Bearer s3cret"}

    @pytest.fixture(autouse=True)
    def api_token(self, settings):
        settings.API_TOKEN = "s3cret"

    @pytest.fixture
    def showing(self, client, dictionary, word):
        Word.objects.create(dictionary=dictionary, word="Other", definition="Other")
        client.get("/test-dictionary/512x256/")
        Showing.objects.update(updated_at=timezone.now() - timedelta(minutes=1))
        return Showing.objects.get()

    def test_moves_to_the_next_word(self, showing):
        client = Client(enforce_csrf_checks=True)
        before = client.get("/test-dictionary/512x256/")

        response = client.post(self.URL, headers=self.HEADERS)

        assert response.status_code == 204
        showing.refresh_from_db()
        assert showing.result == Showing.Result.KNOWN
        assert client.get("/test-dictionary/512x256/").content != before.content

    def test_undo_brings_the_word_back(self, showing):
        client = Client(enforce_csrf_checks=True)
        before = client.get("/test-dictionary/512x256/")
        client.post(self.URL, headers=self.HEADERS)

        response = client.post("/test-dictionary/undo/", headers=self.HEADERS)

        assert response.status_code == 204
        showing.refresh_from_db()
        assert not showing.result
        assert client.get("/test-dictionary/512x256/").content == before.content

    def test_undo_requires_the_token(self, client, showing):
        client.post(self.URL, headers=self.HEADERS)

        response = client.post("/test-dictionary/undo/")

        assert response.status_code == 403
        showing.refresh_from_db()
        assert showing.result == Showing.Result.KNOWN

    def test_get_is_not_allowed(self, client, showing):
        response = client.get(self.URL, headers=self.HEADERS)

        assert response.status_code == 405
        showing.refresh_from_db()
        assert not showing.result

    @pytest.mark.parametrize(
        "headers",
        [
            {},
            {"Authorization": "s3cret"},
            {"Authorization": "Bearer wrong"},
            {"Authorization": "Bearer é"},
        ],
    )
    def test_requires_the_token(self, client, showing, headers):
        response = client.post(self.URL, headers=headers)

        assert response.status_code == 403
        showing.refresh_from_db()
        assert not showing.result

    def test_accepts_a_token_with_accents(self, client, showing, settings):
        settings.API_TOKEN = "clé"
        as_decoded_by_wsgi = "Bearer clé".encode().decode("latin-1")

        response = client.post(self.URL, headers={"Authorization": as_decoded_by_wsgi})

        assert response.status_code == 204

    def test_disabled_without_a_configured_token(self, client, showing, settings):
        settings.API_TOKEN = ""

        response = client.post(self.URL, headers={"Authorization": "Bearer "})

        assert response.status_code == 403

    def test_dictionary_not_found(self, client, db):
        response = client.post("/nonexistent/known/", headers=self.HEADERS)

        assert response.status_code == 404
