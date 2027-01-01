from django.urls import path

from .views import DailyWordImageView, KnownView

app_name = "dailyword"

urlpatterns = [
    path(
        "<str:dictionary_slug>/<int:width>x<int:height>/",
        DailyWordImageView.as_view(),
        name="day-image",
    ),
    path("<str:dictionary_slug>/known/", KnownView.as_view(), name="known"),
]
