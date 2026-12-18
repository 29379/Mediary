"""Glitchwave saved pages: the collection pages (`glitchwave.com/collection/<you>/…`).

Every rated game with its star rating (0.5-5) and, where shown, the date. Save each page of
the collection."""

from mediary.imports.saved_pages.page import SavedRating, read_page
from mediary.imports.saved_pages.settings import site_spec

SITE = "glitchwave"


def parse(html: str) -> list[SavedRating]:
    return read_page(html, site_spec(SITE))
