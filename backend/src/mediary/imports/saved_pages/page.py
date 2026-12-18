"""Reading one saved page (pure, stdlib `html.parser`).

Sites change their CSS class names often, so nothing here depends on them. Every rated game
on these pages links to the site's own page for that game (`/game/<id>`), so the parser:

1. finds every link whose address matches the site's game-link pattern (the id = its key);
2. widens each link to its **card**: the largest enclosing element whose game links all point
   to that one game (a table row, a list item, a tile);
3. reads the card: the title from the link text (or the image's alt text), the year from a
   `(2019)`, the score from the site's rating rules, the date from date-looking text.

A rule (`RatingRule`) searches either attribute values (`alt`, `title`, `aria-label`, …) or
text, optionally only inside elements whose class contains a hint. Rules are tried in order;
the first value inside the site's scale wins, so a 0-100 metascore never passes for a 0-10
user score.
"""

import re
from collections.abc import Iterator, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime
from html.parser import HTMLParser

from mediary.imports.saved_pages.settings import RatingRule, SiteSpec

_VOID = frozenset(
    [
        "area",
        "base",
        "br",
        "col",
        "embed",
        "hr",
        "img",
        "input",
        "link",
        "meta",
        "param",
        "source",
        "track",
        "wbr",
    ]
)
_SKIPPED = frozenset({"script", "style", "template", "noscript", "svg"})
# HTML's implied end tags: a new <li> closes an open <li> unless a list starts in between.
_IMPLIED_END: dict[str, tuple[frozenset[str], frozenset[str]]] = {
    "li": (frozenset({"li"}), frozenset({"ul", "ol"})),
    "tr": (frozenset({"tr", "td", "th"}), frozenset({"table", "tbody", "thead", "tfoot"})),
    "td": (frozenset({"td", "th"}), frozenset({"tr", "table"})),
    "th": (frozenset({"td", "th"}), frozenset({"tr", "table"})),
    "dt": (frozenset({"dt", "dd"}), frozenset({"dl"})),
    "dd": (frozenset({"dt", "dd"}), frozenset({"dl"})),
    "p": (frozenset({"p"}), frozenset({"div", "section", "article", "td", "li"})),
    "option": (frozenset({"option"}), frozenset({"select", "datalist"})),
}
_SPACES = re.compile(r"\s+")
_YEAR = re.compile(r"\((\d{4})\)")
_DATE_TEXT = re.compile(
    r"\d{4}-\d{2}-\d{2}"
    r"|[A-Z][a-z]{2,8}\.? \d{1,2},? \d{4}"
    r"|\d{1,2} [A-Z][a-z]{2,8}\.?,? \d{4}"
)
_DATE_FORMATS = ("%Y-%m-%d", "%b %d %Y", "%B %d %Y", "%d %b %Y", "%d %B %Y")


@dataclass(eq=False)
class Node:
    tag: str
    attrs: dict[str, str]
    parent: "Node | None" = None
    children: list["Node | str"] = field(default_factory=list)

    def elements(self) -> Iterator["Node"]:
        """This element and every element below it, in document order."""
        yield self
        for child in self.children:
            if isinstance(child, Node):
                yield from child.elements()

    def own_texts(self) -> Iterator[str]:
        for child in self.children:
            if isinstance(child, str):
                text = clean(child)
                if text:
                    yield text

    def text(self) -> str:
        parts: list[str] = []
        for node in self.elements():
            parts.extend(node.own_texts())
        return clean(" ".join(parts))

    @property
    def classes(self) -> str:
        return self.attrs.get("class", "").casefold()


def clean(text: str) -> str:
    return _SPACES.sub(" ", text).strip()


class _TreeBuilder(HTMLParser):
    """A forgiving DOM: unknown end tags are ignored, unclosed ones are closed by their parent."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.root = Node("#root", {})
        self.stack = [self.root]
        self.skipping = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if self.skipping:
            if tag in _SKIPPED:
                self.skipping += 1
            return
        if tag in _SKIPPED:
            self.skipping = 1
            return
        self._close_implied(tag)
        parent = self.stack[-1]
        node = Node(tag, {name: value or "" for name, value in attrs}, parent)
        parent.children.append(node)
        if tag not in _VOID:
            self.stack.append(node)

    def _close_implied(self, tag: str) -> None:
        rule = _IMPLIED_END.get(tag)
        if rule is None:
            return
        closes, boundaries = rule
        for depth in range(len(self.stack) - 1, 0, -1):
            open_tag = self.stack[depth].tag
            if open_tag in boundaries:
                return
            if open_tag in closes:
                del self.stack[depth:]
                return

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in _SKIPPED or self.skipping:
            return
        parent = self.stack[-1]
        parent.children.append(Node(tag, {name: value or "" for name, value in attrs}, parent))

    def handle_endtag(self, tag: str) -> None:
        if self.skipping:
            if tag in _SKIPPED:
                self.skipping -= 1
            return
        for depth in range(len(self.stack) - 1, 0, -1):
            if self.stack[depth].tag == tag:
                del self.stack[depth:]
                return

    def handle_data(self, data: str) -> None:
        if not self.skipping:
            self.stack[-1].children.append(data)


def parse_html(html: str) -> Node:
    builder = _TreeBuilder()
    builder.feed(html)
    builder.close()
    return builder.root


@dataclass(frozen=True)
class SavedRating:
    """One game read from a saved page."""

    site: str
    key: str  # the site's id for the game (from its link)
    title: str
    year: int | None
    value: float | None  # on the site's scale; None = no score on the page
    rated_on: date | None


def _link_ids(root: Node, spec: SiteSpec) -> dict[int, str]:
    """Each game link (by node identity) → the game's id."""
    pattern = re.compile(spec.game_link)
    found: dict[int, str] = {}
    for node in root.elements():
        if node.tag == "a":
            match = pattern.search(node.attrs.get("href", ""))
            if match:
                found[id(node)] = match.group(1)
    return found


def _ids_below(root: Node, links: dict[int, str]) -> dict[int, frozenset[str]]:
    """Each element → the game ids linked inside it (post-order, one pass)."""
    below: dict[int, frozenset[str]] = {}

    def visit(node: Node) -> frozenset[str]:
        ids: set[str] = set()
        if id(node) in links:
            ids.add(links[id(node)])
        for child in node.children:
            if isinstance(child, Node):
                ids |= visit(child)
        result = frozenset(ids)
        below[id(node)] = result
        return result

    visit(root)
    return below


def _card(link: Node, key: str, below: dict[int, frozenset[str]]) -> Node:
    card = link
    while card.parent is not None and card.parent.tag != "#root":
        if below[id(card.parent)] != {key}:
            break
        card = card.parent
    return card


def _title(card: Node, links: dict[int, str]) -> str:
    game_links = [node for node in card.elements() if id(node) in links]
    for link in game_links:
        text = link.text()
        if text and not text.replace(".", "").isdigit():
            return text
    for link in game_links:
        for node in link.elements():
            alt = clean(node.attrs.get("alt", "") or node.attrs.get("title", ""))
            if alt:
                return alt
    return ""


def _in_hint(node: Node, card: Node, hint: str) -> bool:
    current: Node | None = node
    while current is not None:
        if hint in current.classes:
            return True
        if current is card:
            return False
        current = current.parent
    return False


def _strings(card: Node, rule: RatingRule, attributes: Sequence[str]) -> Iterator[str]:
    for node in card.elements():
        if rule.class_hint and not _in_hint(node, card, rule.class_hint.casefold()):
            continue
        if rule.source == "attr":
            for name in attributes:
                value = clean(node.attrs.get(name, ""))
                if value:
                    yield value
        else:
            yield from node.own_texts()


def _rating(card: Node, spec: SiteSpec) -> float | None:
    for rule in spec.rating_rules:
        pattern = re.compile(rule.regex, re.IGNORECASE)
        for text in _strings(card, rule, spec.rating_attributes):
            match = pattern.search(text)
            if not match:
                continue
            try:
                value = float(match.group(1).replace(",", "."))
            except ValueError:
                continue
            if spec.scale_min <= value <= spec.scale_max:
                return value
    return None


def parse_date(text: str) -> date | None:
    """`2024-01-15`, `Jan 15, 2024`, `January 15 2024`, `15 Jan 2024` → a date."""
    plain = text.replace(",", "").replace(".", "")
    for form in _DATE_FORMATS:
        try:
            return datetime.strptime(plain, form).date()
        except ValueError:
            continue
    return None


def _date(card: Node) -> date | None:
    for node in card.elements():
        stamp = node.attrs.get("datetime")
        if stamp and (day := parse_date(stamp[:10])):
            return day
        for text in node.own_texts():
            for match in _DATE_TEXT.finditer(text):
                day = parse_date(match.group(0))
                if day is not None:
                    return day
    return None


def _year(card: Node) -> int | None:
    match = _YEAR.search(card.text())
    return int(match.group(1)) if match else None


def read_page(html: str, spec: SiteSpec) -> list[SavedRating]:
    """Every game on the page, in page order, each id once (its first card)."""
    root = parse_html(html)
    links = _link_ids(root, spec)
    below = _ids_below(root, links)
    seen: set[str] = set()
    found: list[SavedRating] = []
    for node in root.elements():
        key = links.get(id(node))
        if key is None or key in seen:
            continue
        seen.add(key)
        card = _card(node, key, below)
        title = _title(card, links)
        if not title:
            continue
        found.append(
            SavedRating(
                site=spec.name,
                key=key,
                title=title,
                year=_year(card),
                value=_rating(card, spec),
                rated_on=_date(card),
            )
        )
    return found
