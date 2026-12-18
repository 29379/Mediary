"""HowLongToBeat saved pages: the profile's games list (`howlongtobeat.com/user/<you>/games/…`).

HLTB has no export file (checked 18/12/2026), so the saved page is the way in. Scores are
0-100 % (0 = not rated); the game id is HLTB's, which a WORK may already have as its `hltb` ID."""

from mediary.imports.saved_pages.page import SavedRating, read_page
from mediary.imports.saved_pages.settings import site_spec

SITE = "hltb"


def parse(html: str) -> list[SavedRating]:
    return read_page(html, site_spec(SITE))
