"""Metacritic saved pages: the profile's game ratings (`metacritic.com/user/<you>/`).

Use the games filter and scroll to the end so every rating is loaded before saving.
Scores are 0-10."""

from mediary.imports.saved_pages.page import SavedRating, read_page
from mediary.imports.saved_pages.settings import site_spec

SITE = "metacritic"


def parse(html: str) -> list[SavedRating]:
    return read_page(html, site_spec(SITE))
