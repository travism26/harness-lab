"""Check a determinism-layers guide folder against its structure rules."""

import json
import re
from collections.abc import Callable
from dataclasses import dataclass
from enum import Enum
from pathlib import Path

from determinism_layers.sources import SourceTable, parse_sources

LAYER_STEMS = (
    "01-codebase-shape",
    "02-static-analysis",
    "03-testing",
    "04-formal-methods",
    "05-runtime",
    "06-feedback-loop",
    "07-agent-judgment",
)
CHECKLIST = "checklist.md"
GUIDE_JSON = "guide.json"
SOURCES = "sources.md"
HEADINGS = (
    "What it means",
    "Why it makes agent output more predictable",
    "Greenfield and brownfield",
    "Cheapest first step in an existing codebase",
    "How to tell it paid off",
    "Her words",
    "In this Lab",
    "Spring and React/TypeScript",
)
PAID_OFF = "How to tell it paid off"
PAID_OFF_LABELS = ("Signal:", "Baseline:", "No effect:")
TAGS = ("said", "skill", "doc", "inference", "lab")
LINKED_TAGS = ("said", "skill", "doc")
LAB_BASE = "https://github.com/travism26/harness-lab"
MAX_QUOTE_WORDS = 40

_FENCE_OPEN = re.compile(r"^\s*(`{3,}|~{3,})(.*)$")
_FENCE_CLOSE = re.compile(r"^\s*(`{3,}|~{3,})\s*$")
_HEADING = re.compile(r"^ {0,3}(#{1,6})(?:\s+(.*?))?(?:\s+#+)?\s*$")
_QUOTE_PREFIX = re.compile(r"^(?:\s*>)+")
_CODE_SPAN = re.compile(r"(?<!`)(`+)(?!`)(.+?)(?<!`)\1(?!`)")
_INLINE_LINK = re.compile(
    r"!?\[(?:[^\[\]]|\[[^\[\]]*\])*\]"
    r"\(\s*(<[^<>]*>|(?:[^\s()<>]|\([^\s()]*\))*)(?:\s+\"[^\"]*\")?\s*\)"
)
_DEFINITION = re.compile(r"^\s*\[[^\[\]^][^\[\]]*\]:[ \t]*(<[^<>]*>|\S+).*$")
_AUTOLINK = re.compile(r"<(https://[^<>\s]+)>")
_BARE_URL = re.compile(r"https://[^\s<>]+")
_SCHEME = re.compile(r"^[A-Za-z][A-Za-z0-9+.-]*:")
_TAG = re.compile(
    r"^\s*(?:(?:[-*+]|\d+[.)])\s+)?\[(" + "|".join(TAGS) + r")\](?![(:\[])"
)


class GuideError(Exception):
    """The guide folder cannot be read, so no rule can run."""


class LineKind(Enum):
    HEADING = "heading"
    FENCE = "fence"
    QUOTE = "quote"
    BLANK = "blank"
    TEXT = "text"


@dataclass(frozen=True)
class Link:
    target: str
    inline: bool


@dataclass(frozen=True)
class Line:
    number: int
    text: str
    kind: LineKind
    rest: str
    links: tuple[Link, ...]


@dataclass(frozen=True)
class Document:
    path: str
    folder: Path
    lines: tuple[Line, ...]
    is_layer: bool


@dataclass(frozen=True)
class Finding:
    path: str
    line: int
    rule: str
    message: str


@dataclass(frozen=True)
class GuideConfig:
    layers: tuple[str, ...]
    complete: bool


@dataclass(frozen=True)
class Context:
    root: Path
    config: GuideConfig
    table: SourceTable
    source_urls: frozenset[str]
    loaded_urls: frozenset[str]


@dataclass(frozen=True)
class Report:
    findings: tuple[Finding, ...]
    layers: int
    sources: int


def _trim_url(url: str) -> str:
    """Drop trailing sentence punctuation and unbalanced closing brackets."""
    while url:
        last = url[-1]
        unbalanced = (last == ")" and url.count(")") > url.count("(")) or (
            last == "]" and url.count("]") > url.count("[")
        )
        if last not in ".,;:!?" and not unbalanced:
            break
        url = url[:-1]
    return url


def _mask_code(text: str) -> str:
    return _CODE_SPAN.sub(lambda m: re.sub(r"\S", "x", m.group(0)), text)


def scan_links(text: str) -> tuple[str, tuple[Link, ...]]:
    """Return the text with every link removed, and the links found."""
    found: list[Link] = []

    def take(inline: bool, group: int = 1) -> Callable[[re.Match[str]], str]:
        def replace(match: re.Match[str]) -> str:
            target = match.group(group)
            if target.startswith("<") and target.endswith(">"):
                target = target[1:-1]
            if group == 0:
                target = _trim_url(target)
            found.append(Link(target, inline))
            return " "

        return replace

    rest = _mask_code(text)
    rest = _DEFINITION.sub(take(False), rest)
    rest = _INLINE_LINK.sub(take(True), rest)
    rest = _AUTOLINK.sub(take(False), rest)
    rest = _BARE_URL.sub(take(False, 0), rest)
    return rest, tuple(found)


def count_words(text: str) -> int:
    return sum(1 for token in text.split() if any(c.isalnum() for c in token))


def parse_lines(text: str) -> tuple[Line, ...]:
    lines: list[Line] = []
    fence: tuple[str, int] | None = None
    for number, raw in enumerate(text.split("\n"), start=1):
        if fence is not None:
            kind = LineKind.FENCE
            close = _FENCE_CLOSE.match(raw)
            if close and close[1][0] == fence[0] and len(close[1]) >= fence[1]:
                fence = None
        elif (opening := _FENCE_OPEN.match(raw)) and not (
            opening[1][0] == "`" and "`" in opening[2]
        ):
            kind = LineKind.FENCE
            fence = (opening[1][0], len(opening[1]))
        elif not raw.strip():
            kind = LineKind.BLANK
        elif raw.lstrip().startswith(">"):
            kind = LineKind.QUOTE
        elif _HEADING.match(raw):
            kind = LineKind.HEADING
        else:
            kind = LineKind.TEXT
        if kind is LineKind.FENCE:
            lines.append(Line(number, raw, kind, "", ()))
            continue
        content = _QUOTE_PREFIX.sub("", raw, count=1) if kind is LineKind.QUOTE else raw
        rest, links = scan_links(content)
        lines.append(Line(number, raw, kind, rest, links))
    return tuple(lines)


def heading_parts(text: str) -> tuple[int, str]:
    match = _HEADING.match(text)
    if match is None:
        return 0, ""
    return len(match[1]), match[2] or ""


def line_tag(text: str) -> str | None:
    match = _TAG.match(text)
    return match[1] if match else None


def is_relative(target: str) -> bool:
    return bool(target) and not (
        _SCHEME.match(target) or target.startswith(("#", "//"))
    )


def is_https(target: str) -> bool:
    return target.startswith("https://")


def is_lab_link(target: str) -> bool:
    if is_relative(target):
        return True
    if not target.startswith(LAB_BASE):
        return False
    tail = target[len(LAB_BASE) :]
    return tail == "" or tail[0] in "/#?"


def blockquotes(lines: tuple[Line, ...]) -> tuple[tuple[Line, ...], ...]:
    groups: list[list[Line]] = []
    previous: Line | None = None
    for line in lines:
        if line.kind is LineKind.QUOTE:
            if previous is not None and previous.kind is LineKind.QUOTE:
                groups[-1].append(line)
            else:
                groups.append([line])
        previous = line
    return tuple(tuple(group) for group in groups)


def _finding(doc: Document, line: int, rule: str, message: str) -> Finding:
    return Finding(doc.path, line, rule, message)


def _tagged_lines(doc: Document, tags: tuple[str, ...]) -> tuple[Line, ...]:
    return tuple(
        line
        for line in doc.lines
        if line.kind is LineKind.TEXT and line_tag(line.text) in tags
    )


DocRule = Callable[[Document, Context], tuple[Finding, ...]]
GuideRule = Callable[[Context], tuple[Finding, ...]]


def rule_quote_link(doc: Document, ctx: Context) -> tuple[Finding, ...]:
    return tuple(
        _finding(doc, group[0].number, "quote-link", "blockquote has no link")
        for group in blockquotes(doc.lines)
        if not any(link.inline for line in group for link in line.links)
    )


def rule_quote_long(doc: Document, ctx: Context) -> tuple[Finding, ...]:
    findings: list[Finding] = []
    for group in blockquotes(doc.lines):
        words = sum(count_words(line.rest) for line in group)
        if words > MAX_QUOTE_WORDS:
            message = f"blockquote has {words} words, the limit is {MAX_QUOTE_WORDS}"
            findings.append(_finding(doc, group[0].number, "quote-long", message))
    return tuple(findings)


def rule_broken_link(doc: Document, ctx: Context) -> tuple[Finding, ...]:
    findings: list[Finding] = []
    for line in doc.lines:
        for link in line.links:
            if not is_relative(link.target):
                continue
            path = link.target.split("#", 1)[0]
            if path and not (doc.folder / path).exists():
                message = f"link target does not exist: {link.target}"
                findings.append(_finding(doc, line.number, "broken-link", message))
    return tuple(findings)


def rule_headings(doc: Document, ctx: Context) -> tuple[Finding, ...]:
    findings: list[Finding] = []
    seen: set[str] = set()
    highest = -1
    for line in doc.lines:
        level, title = (
            heading_parts(line.text) if line.kind is LineKind.HEADING else (0, "")
        )
        if level != 2 or title not in HEADINGS:
            continue
        index = HEADINGS.index(title)
        if title in seen:
            message = f"heading repeated: {title}"
            findings.append(_finding(doc, line.number, "heading", message))
            continue
        seen.add(title)
        if index < highest:
            message = f"heading out of order: {title}"
            findings.append(_finding(doc, line.number, "heading", message))
        highest = max(highest, index)
    findings.extend(
        _finding(doc, 1, "heading", f"missing heading: {title}")
        for title in HEADINGS
        if title not in seen
    )
    return tuple(findings)


def rule_paid_off_parts(doc: Document, ctx: Context) -> tuple[Finding, ...]:
    start = next(
        (
            index
            for index, line in enumerate(doc.lines)
            if line.kind is LineKind.HEADING
            and heading_parts(line.text) == (2, PAID_OFF)
        ),
        None,
    )
    if start is None:
        return ()
    section: list[Line] = []
    for line in doc.lines[start + 1 :]:
        if line.kind is LineKind.HEADING and heading_parts(line.text)[0] <= 2:
            break
        if line.kind is not LineKind.FENCE:
            section.append(line)
    return tuple(
        _finding(doc, doc.lines[start].number, "paid-off-parts", f"no line has {label}")
        for label in PAID_OFF_LABELS
        if not any(label in line.text for line in section)
    )


def rule_untagged(doc: Document, ctx: Context) -> tuple[Finding, ...]:
    return tuple(
        _finding(doc, line.number, "untagged", "line does not start with a tag")
        for line in doc.lines
        if line.kind is LineKind.TEXT and line_tag(line.text) is None
    )


def rule_tag_link(doc: Document, ctx: Context) -> tuple[Finding, ...]:
    findings: list[Finding] = []
    for line in _tagged_lines(doc, TAGS):
        tag = line_tag(line.text)
        targets = tuple(link.target for link in line.links)
        if tag in LINKED_TAGS and not any(is_https(t) for t in targets):
            message = f"[{tag}] line has no https link"
            findings.append(_finding(doc, line.number, "tag-link", message))
        elif tag == "lab" and not any(is_lab_link(t) for t in targets):
            message = "[lab] line has no relative link or link into this repository"
            findings.append(_finding(doc, line.number, "tag-link", message))
    return tuple(findings)


def rule_unlisted_source(doc: Document, ctx: Context) -> tuple[Finding, ...]:
    findings: list[Finding] = []
    for line in doc.lines:
        urls = {link.target for link in line.links if is_https(link.target)}
        for url in sorted(urls - ctx.source_urls):
            message = f"URL is not in {SOURCES}: {url}"
            findings.append(_finding(doc, line.number, "unlisted-source", message))
    return tuple(findings)


def rule_source_unread(doc: Document, ctx: Context) -> tuple[Finding, ...]:
    findings: list[Finding] = []
    for line in _tagged_lines(doc, LINKED_TAGS):
        urls = {link.target for link in line.links} & ctx.loaded_urls
        for url in sorted(urls):
            message = f"source was loaded, not read: {url}"
            findings.append(_finding(doc, line.number, "source-unread", message))
    return tuple(findings)


def rule_missing_page(ctx: Context) -> tuple[Finding, ...]:
    return tuple(
        Finding(GUIDE_JSON, 1, "missing-page", f"layers/{stem}.md does not exist")
        for stem in ctx.config.layers
        if not (ctx.root / "layers" / f"{stem}.md").is_file()
    )


def rule_unlisted_page(ctx: Context) -> tuple[Finding, ...]:
    listed = tuple(f"layers/{stem}.md" for stem in ctx.config.layers)
    findings: list[Finding] = []
    for path in sorted((ctx.root / "layers").rglob("*")):
        relative = path.relative_to(ctx.root).as_posix()
        hidden = any(part.startswith(".") for part in path.relative_to(ctx.root).parts)
        if path.is_file() and not hidden and relative not in listed:
            message = f"{relative} is not listed in {GUIDE_JSON}"
            findings.append(Finding(relative, 1, "unlisted-page", message))
    return tuple(findings)


def rule_incomplete(ctx: Context) -> tuple[Finding, ...]:
    if not ctx.config.complete:
        return ()
    expected = tuple(f"layers/{stem}.md" for stem in LAYER_STEMS) + (CHECKLIST,)
    return tuple(
        Finding(GUIDE_JSON, 1, "incomplete", f"complete is true but {path} is missing")
        for path in expected
        if not (ctx.root / path).is_file()
    )


def rule_source_row(ctx: Context) -> tuple[Finding, ...]:
    return tuple(
        Finding(SOURCES, problem.line, "source-row", problem.message)
        for problem in ctx.table.problems
    )


DOC_RULES: tuple[DocRule, ...] = (rule_quote_link, rule_quote_long, rule_broken_link)
LAYER_RULES: tuple[DocRule, ...] = (
    rule_headings,
    rule_paid_off_parts,
    rule_untagged,
    rule_tag_link,
    rule_unlisted_source,
    rule_source_unread,
)
GUIDE_RULES: tuple[GuideRule, ...] = (
    rule_missing_page,
    rule_unlisted_page,
    rule_incomplete,
    rule_source_row,
)


def parse_config(text: str) -> GuideConfig:
    try:
        data = json.loads(text)
    except (ValueError, RecursionError) as error:
        raise GuideError(f"{GUIDE_JSON} is not valid JSON: {error}") from error
    if not isinstance(data, dict) or set(data) != {"layers", "complete"}:
        raise GuideError(f'{GUIDE_JSON} must be an object with "layers" and "complete"')
    layers = data["layers"]
    if not isinstance(layers, list) or not all(isinstance(s, str) for s in layers):
        raise GuideError(f'{GUIDE_JSON}: "layers" must be a list of page stems')
    if not isinstance(data["complete"], bool):
        raise GuideError(f'{GUIDE_JSON}: "complete" must be true or false')
    stems = iter(LAYER_STEMS)
    if not all(stem in stems for stem in layers):
        raise GuideError(
            f'{GUIDE_JSON}: "layers" must be known page stems, in order, without repeats'
        )
    return GuideConfig(tuple(layers), data["complete"])


def _read(path: Path, name: str) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as error:
        raise GuideError(f"cannot read {name}: {error}") from error


def load_documents(root: Path, config: GuideConfig) -> tuple[Document, ...]:
    candidates = sorted(root.glob("*.md")) + sorted((root / "layers").glob("*.md"))
    layer_paths = tuple(f"layers/{stem}.md" for stem in config.layers)
    documents: list[Document] = []
    for path in candidates:
        if not path.is_file() or path.name.startswith("."):
            continue
        relative = path.relative_to(root).as_posix()
        lines = parse_lines(_read(path, relative))
        documents.append(
            Document(relative, path.parent, lines, relative in layer_paths)
        )
    return tuple(documents)


def check_guide(root: Path) -> Report:
    config = parse_config(_read(root / GUIDE_JSON, GUIDE_JSON))
    documents = load_documents(root, config)
    sources_doc = next((d for d in documents if d.path == SOURCES), None)
    if sources_doc is None:
        raise GuideError(f"{SOURCES} is missing")
    table = parse_sources(
        (line.number, line.text)
        for line in sources_doc.lines
        if line.kind is not LineKind.FENCE
    )
    ctx = Context(
        root=root,
        config=config,
        table=table,
        source_urls=frozenset(s.url for s in table.sources if s.url),
        loaded_urls=frozenset(s.url for s in table.sources if s.read == "loaded"),
    )
    findings: list[Finding] = []
    for guide_rule in GUIDE_RULES:
        findings.extend(guide_rule(ctx))
    for doc in documents:
        rules = DOC_RULES + LAYER_RULES if doc.is_layer else DOC_RULES
        for doc_rule in rules:
            findings.extend(doc_rule(doc, ctx))
    ordered = sorted(findings, key=lambda f: (f.path, f.line, f.rule, f.message))
    return Report(tuple(ordered), len(config.layers), len(table.sources))
