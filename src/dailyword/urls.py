from django.urls import path

from .scheduling import mark_known, undo_known
from .views import ButtonView, DailyWordImageView

app_name = "dailyword"

urlpatterns = [
    path(
        "<str:dictionary_slug>/<int:width>x<int:height>/",
        DailyWordImageView.as_view(),
        name="day-image",
    ),
    path(
        "<str:dictionary_slug>/known/",
        ButtonView.as_view(action=mark_known),
        name="known",
    ),
    path(
        "<str:dictionary_slug>/undo/",
        ButtonView.as_view(action=undo_known),
        name="undo",
    ),
]
