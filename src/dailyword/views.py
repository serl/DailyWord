import secrets
from collections.abc import Callable
from datetime import date

from django.conf import settings
from django.http import HttpRequest, HttpResponse, HttpResponseForbidden
from django.shortcuts import get_object_or_404
from django.utils.decorators import method_decorator
from django.views import View
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import conditional_page

from .models import Dictionary
from .rendering import generate_error_image, generate_word_image
from .scheduling import current_showing, previous_word


class PngResponse(HttpResponse):
    """HttpResponse subclass for PNG images that automatically sets Content-Length."""

    def __init__(self, content: bytes, **kwargs) -> None:
        kwargs["content_type"] = "image/png"
        super().__init__(content, **kwargs)
        self["Content-Length"] = len(content)


@method_decorator(conditional_page, name="dispatch")
class DailyWordImageView(View):
    """
    API endpoint to get the daily word image for a dictionary.

    URL: /api/daily-word/<dictionary_slug>/<width>x<height>/
    Example: /api/daily-word/english-vocabulary/512x256/

    The word changes each day, or when ButtonView is called.
    """

    def get(
        self,
        request: HttpRequest,
        dictionary_slug: str,
        width: int,
        height: int,
    ) -> HttpResponse:
        # Clamp dimensions to reasonable values
        width = max(100, min(width, 4096))
        height = max(100, min(height, 4096))

        try:
            dictionary = Dictionary.objects.get(slug=dictionary_slug)
        except Dictionary.DoesNotExist:
            image_data = generate_error_image("Dictionary not found", width, height)
            return PngResponse(image_data)

        showing = current_showing(dictionary, date.today())

        if showing is None:
            image_data = generate_error_image(
                "No words in this dictionary", width, height
            )
            return PngResponse(image_data)

        image_data = generate_word_image(
            showing.word, width, height, previous_word(showing)
        )

        return PngResponse(image_data)


@method_decorator(csrf_exempt, name="dispatch")
class ButtonView(View):
    """
    API endpoint for the actions of the display button.

    URL: POST /<dictionary_slug>/known/ marks the word on display as known and moves to the next one
    URL: POST /<dictionary_slug>/undo/ brings back the word that was just marked as known
    Requires the "Authorization: Bearer <API_TOKEN>" header.
    """

    action: Callable[[Dictionary, date], None] | None = None

    def post(self, request: HttpRequest, dictionary_slug: str) -> HttpResponse:
        expected = f"Bearer {settings.API_TOKEN}"
        received = request.headers.get("Authorization", "")
        if not settings.API_TOKEN or not secrets.compare_digest(
            received.encode("latin-1"), expected.encode()
        ):
            return HttpResponseForbidden()

        dictionary = get_object_or_404(Dictionary, slug=dictionary_slug)
        self.action(dictionary, date.today())
        return HttpResponse(status=204)
