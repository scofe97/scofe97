#!/usr/bin/env python3
"""Generate GitHub profile study-stats SVG cards (light & dark) from StudyWrite/StudyLab.

Uses Python 3 standard library only (Python 3.10+ compatible).
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from xml.sax.saxutils import escape

KST = timezone(timedelta(hours=9))

P4_STATUSES = frozenset({"대기", "게이트", "진행중", "재학습", "졸업"})
EXCLUDED_WRITE_PARTS = frozenset({"_company", "_career"})
EXCLUDED_LAB_TOP_DIRS = frozenset({"libs", "third_party", "tools"})

DEFAULT_SLUG_TO_DOMAIN: dict[str, str] = {
    "lgo": "01_language",
    "cntd": "02_os",
    "lml": "02_os",
    "paw": "02_os",
    "sp": "02_os",
    "ostep": "02_os",
    "bmf": "03_architecture",
    "container-image": "07_devops",
    "kia": "08_cloud",
    "nak": "08_cloud",
    "istio": "08_cloud",
    "coredns": "08_cloud",
    "cks": "08_cloud",
}

DOMAIN_META: dict[str, tuple[str, str, str]] = {
    "01_language": ("Languages", "#0097b2", "#39c5cf"),
    "02_os": ("OS & Linux", "#d97706", "#f0b429"),
    "03_architecture": ("Architecture", "#7c3aed", "#a371f7"),
    "04_messaging": ("Messaging", "#db2777", "#f778ba"),
    "05_data": ("Data & DB", "#0d9488", "#2dd4bf"),
    "06_observability": ("Observability", "#ea580c", "#fb923c"),
    "07_devops": ("DevOps & Container", "#1a7f37", "#3fb950"),
    "08_cloud": ("Cloud & K8s", "#2563eb", "#58a6ff"),
    "09_spring": ("Spring", "#65a30d", "#84cc16"),
    "10_AI": ("AI & Agents", "#9333ea", "#c084fc"),
    "99_ETC": ("Other", "#656d76", "#8b949e"),
}

GROWTH_DOMAIN_KEYWORDS: tuple[tuple[str, frozenset[str]], ...] = (
    ("08_cloud", frozenset({"k8s", "kubernetes", "istio", "cilium", "gitops"})),
    ("07_devops", frozenset({"jenkins", "gitlab", "helm", "container", "docker", "ci"})),
    ("02_os", frozenset({"linux", "os", "kernel", "network"})),
    ("01_language", frozenset({"go", "java", "jvm"})),
)

DOMAIN_DIR_RE = re.compile(r"^(?:0[1-9]|10)_[A-Za-z0-9_-]+$")
ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
DATE_OR_SHORT_RANGE_RE = re.compile(
    r"(?<!\d)(\d{4}-\d{2}-\d{2})(?:\s*~\s*(?:(\d{2})-)?(\d{2})(?![-\d]))?"
)
LEGEND_ENTRY_RE = re.compile(r"([A-Za-z0-9][A-Za-z0-9_-]*)\(([^)]+)\)")
REF_PATH_RE = re.compile(
    r"(?:write/)?((?:_growth/tracks/|(?:0[1-9]|10)_[A-Za-z0-9_-]+/)[^\s`'\"),;()]+)"
)
TABLE_SEP_RE = re.compile(r"^[\s|:-]+$")
FRONTMATTER_END_RE = re.compile(r"^---\s*$")
QUOTED_YAML_RE = re.compile(r"""^(['"])(.*?)\1(?:\s+#.*)?$""")
NULL_YAML_VALUES = frozenset({"", "null", "NULL", "Null", "~", "none", "None"})

FONT_SANS = "-apple-system, BlinkMacSystemFont, 'Segoe UI', Helvetica, Arial, sans-serif"
FONT_MONO = "ui-monospace, SFMono-Regular, Menlo, monospace"


@dataclass(frozen=True)
class Theme:
    name: str
    bg: str
    border: str
    box: str
    text: str
    muted: str
    track: str


THEMES: dict[str, Theme] = {
    "light": Theme(
        name="light",
        bg="#ffffff",
        border="#d0d7de",
        box="#f6f8fa",
        text="#1f2328",
        muted="#656d76",
        track="#eaeef2",
    ),
    "dark": Theme(
        name="dark",
        bg="#0d1117",
        border="#30363d",
        box="#161b22",
        text="#e6edf3",
        muted="#8b949e",
        track="#21262d",
    ),
}


@dataclass(frozen=True)
class Entry:
    domain: str
    slug: str
    completed_on: date | None
    source: str


@dataclass(frozen=True)
class TopicStat:
    domain: str
    label: str
    count: int
    pct: int
    light: str
    dark: str


@dataclass(frozen=True)
class StudyStats:
    as_of: date
    window_days: int
    window_start: date
    window_chapters: int
    total_chapters: int
    labs: int | None
    latest_date: date | None
    topics: list[TopicStat]

    def to_summary_dict(self) -> dict[str, object]:
        return {
            "as_of": self.as_of.isoformat(),
            "window_days": self.window_days,
            "window_start": self.window_start.isoformat(),
            "window_chapters": self.window_chapters,
            "total_chapters": self.total_chapters,
            "labs": self.labs,
            "latest_date": self.latest_date.isoformat() if self.latest_date else None,
            "topics": [
                {
                    "domain": topic.domain,
                    "label": topic.label,
                    "count": topic.count,
                    "pct": topic.pct,
                }
                for topic in self.topics
            ],
        }


def xml_escape(text: str) -> str:
    return escape(text, {'"': "&quot;"})


def parse_iso_date(raw: str) -> date | None:
    value = raw.strip()
    if not ISO_DATE_RE.match(value):
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        return None


def extract_dates(text: str) -> list[date]:
    """Extract ISO dates, including both ends of a ~DD or ~MM-DD short range."""
    dates: list[date] = []
    for match in DATE_OR_SHORT_RANGE_RE.finditer(text):
        start_raw, end_month, end_day = match.groups()
        start_dt = parse_iso_date(start_raw)
        if start_dt is None:
            continue
        dates.append(start_dt)
        if end_day is not None:
            month = end_month or start_raw[5:7]
            end_dt = parse_iso_date(f"{start_raw[:4]}-{month}-{end_day}")
            if end_dt is not None:
                dates.append(end_dt)
    return dates


def normalize_ref_target(raw: str) -> str:
    value = raw.strip().strip("`'\"").replace("\\", "/")
    if value.startswith("write/"):
        value = value[len("write/") :]
    value = value.rstrip("/")
    if value.endswith("/STATE.md"):
        value = value[: -len("/STATE.md")]
    return value.rstrip("/")


def extract_ref_targets(text: str) -> set[str]:
    refs: set[str] = set()
    for match in REF_PATH_RE.finditer(text):
        normalized = normalize_ref_target(match.group(1))
        if normalized:
            refs.add(normalized)
    return refs


def split_md_row(line: str) -> list[str]:
    stripped = line.strip()
    if stripped.startswith("|"):
        stripped = stripped[1:]
    if stripped.endswith("|") and not stripped.endswith(r"\|"):
        stripped = stripped[:-1]
    cells = re.split(r"(?<!\\)\|", stripped)
    return [cell.replace(r"\|", "|").strip() for cell in cells]


def clean_cell(cell: str) -> str:
    return cell.strip().strip("`").strip()


def discover_folder_domains(write_dir: Path) -> tuple[dict[str, str], dict[str, str]]:
    """Discover folder-name and slug-prefix mappings under write/[0-9][0-9]_*/{book,docs}/."""
    exact_map: dict[str, str] = {}
    prefix_candidates: dict[str, set[str]] = {}
    for domain_dir in sorted(write_dir.iterdir()) if write_dir.is_dir() else []:
        if not domain_dir.is_dir() or not DOMAIN_DIR_RE.match(domain_dir.name):
            continue
        domain = domain_dir.name
        for kind in ("book", "docs"):
            kind_dir = domain_dir / kind
            if not kind_dir.is_dir():
                continue
            for child in sorted(kind_dir.iterdir()):
                if not child.is_dir() or child.name.startswith("."):
                    continue
                exact_map[child.name] = domain
                if "_" in child.name:
                    prefix = child.name.split("_", 1)[0]
                    prefix_candidates.setdefault(prefix, set()).add(domain)
    prefix_map = {
        prefix: next(iter(domains))
        for prefix, domains in prefix_candidates.items()
        if len(domains) == 1
    }
    return exact_map, prefix_map


def parse_legend_line(
    line: str,
    folder_exact: dict[str, str],
    folder_prefix: dict[str, str],
) -> tuple[dict[str, str], dict[str, set[str]]]:
    slug_map: dict[str, str] = {}
    slug_refs: dict[str, set[str]] = {}
    for match in LEGEND_ENTRY_RE.finditer(line):
        slug = match.group(1).strip()
        target = match.group(2).strip()
        slug_refs.setdefault(slug, set()).update(extract_ref_targets(target))
        domain = domain_from_path_text(target)
        if domain is None:
            head = re.split(r"[,\s]+", target, maxsplit=1)[0].strip("`").strip("/")
            domain = folder_exact.get(head) or folder_prefix.get(head)
        if domain is not None:
            slug_map[slug] = domain
    return slug_map, slug_refs


def domain_from_path_text(text: str) -> str | None:
    for match in REF_PATH_RE.finditer(text):
        top = match.group(1).split("/", 1)[0]
        if DOMAIN_DIR_RE.match(top) and top in DOMAIN_META:
            return top
    return None


def resolve_queue_domain(
    slug: str,
    note: str,
    legend_map: dict[str, str],
    folder_exact: dict[str, str],
    folder_prefix: dict[str, str],
) -> str:
    if slug in DEFAULT_SLUG_TO_DOMAIN:
        return DEFAULT_SLUG_TO_DOMAIN[slug]
    if slug in legend_map:
        return legend_map[slug]
    if slug in folder_exact:
        return folder_exact[slug]
    if slug in folder_prefix:
        return folder_prefix[slug]
    note_domain = domain_from_path_text(note)
    if note_domain is not None:
        return note_domain
    return "99_ETC"


def choose_queue_date(note: str, next_col: str, as_of: date) -> tuple[date | None, bool]:
    """Return (completed_on, excluded_future_only).

    Prefers the latest date in `note`. Falls back to `next_col` only when
    `note` has no date and the fallback date is on or before `as_of`.
    """
    note_dates = extract_dates(note)
    if note_dates:
        eligible = [d for d in note_dates if d <= as_of]
        if not eligible:
            return None, True
        return max(eligible), False
    next_dates = [d for d in extract_dates(next_col) if d <= as_of]
    if next_dates:
        return max(next_dates), False
    return None, False


def parse_queue_files(
    write_dir: Path,
    as_of: date,
    folder_exact: dict[str, str],
    folder_prefix: dict[str, str],
) -> tuple[list[Entry], set[str]]:
    review_dir = write_dir / "_review"
    if not review_dir.is_dir():
        return [], set()

    entries: list[Entry] = []
    referenced_targets: set[str] = set()
    legend_targets: dict[str, set[str]] = {}

    for queue_path in sorted(review_dir.glob("_queue*.md")):
        if not queue_path.is_file():
            continue
        lines = queue_path.read_text(encoding="utf-8-sig").splitlines()
        legend_map: dict[str, str] = {}
        header_idx: dict[str, int] | None = None

        for raw_line in lines:
            line = raw_line.strip()
            if line.startswith(">") and "slug" in line.lower():
                parsed_map, legend_refs = parse_legend_line(line, folder_exact, folder_prefix)
                legend_map.update(parsed_map)
                for slug, refs in legend_refs.items():
                    legend_targets.setdefault(slug, set()).update(refs)
                header_idx = None
                continue

            if not line.startswith("|"):
                header_idx = None
                continue

            if TABLE_SEP_RE.match(line):
                continue

            cells = split_md_row(line)
            if header_idx is None:
                norm = [clean_cell(c) for c in cells]
                if {"책", "챕터", "상태"}.issubset(norm):
                    header_idx = {name: i for i, name in enumerate(norm)}
                continue

            def cell_at(name: str) -> str:
                idx = header_idx.get(name)
                if idx is None or idx >= len(cells):
                    return ""
                return cells[idx]

            status = clean_cell(cell_at("상태"))
            if status not in P4_STATUSES:
                continue

            slug = clean_cell(cell_at("책"))
            next_col = clean_cell(cell_at("다음"))
            note = cell_at("비고").strip()

            completed_on, future_only = choose_queue_date(note, next_col, as_of)
            if future_only:
                continue

            referenced_targets.update(extract_ref_targets(note))
            domain = resolve_queue_domain(slug, note, legend_map, folder_exact, folder_prefix)
            entries.append(
                Entry(
                    domain=domain,
                    slug=slug,
                    completed_on=completed_on,
                    source=f"{queue_path.name}:{slug}:{clean_cell(cell_at('챕터'))}",
                )
            )

    # A legend path only deduplicates STATE.md when that slug was actually counted.
    for entry in entries:
        referenced_targets.update(legend_targets.get(entry.slug, ()))

    return entries, referenced_targets


def parse_frontmatter(text: str) -> dict[str, str]:
    lines = text.lstrip("\ufeff").splitlines()
    if not lines or lines[0].strip() != "---":
        return {}
    end_idx: int | None = None
    for idx in range(1, len(lines)):
        if FRONTMATTER_END_RE.match(lines[idx]):
            end_idx = idx
            break
    if end_idx is None:
        return {}

    data: dict[str, str] = {}
    for line in lines[1:end_idx]:
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if line[0].isspace() or ":" not in line:
            continue
        key, raw_val = line.split(":", 1)
        val = raw_val.strip()
        quoted = QUOTED_YAML_RE.match(val)
        if quoted:
            val = quoted.group(2)
        else:
            val = re.sub(r"\s+#.*$", "", val).strip()
        data[key.strip()] = val
    return data


def map_growth_domain(topic: str, scope: str, rel_parent: str) -> str:
    for candidate in (topic, scope, rel_parent):
        tokens = set(re.split(r"[^a-z0-9]+", candidate.lower()))
        for domain, keywords in GROWTH_DOMAIN_KEYWORDS:
            if tokens & keywords:
                return domain
    return "99_ETC"


def scan_state_files(
    write_dir: Path,
    as_of: date,
    referenced_targets: set[str],
) -> list[Entry]:
    candidate_paths: list[Path] = []
    seen: set[Path] = set()

    for domain_dir in sorted(write_dir.iterdir()) if write_dir.is_dir() else []:
        if not domain_dir.is_dir() or not DOMAIN_DIR_RE.match(domain_dir.name):
            continue
        for state_path in sorted(domain_dir.rglob("STATE.md")):
            resolved = state_path.resolve()
            if resolved not in seen:
                seen.add(resolved)
                candidate_paths.append(state_path)

    growth_tracks = write_dir / "_growth" / "tracks"
    if growth_tracks.is_dir():
        for state_path in sorted(growth_tracks.rglob("STATE.md")):
            resolved = state_path.resolve()
            if resolved not in seen:
                seen.add(resolved)
                candidate_paths.append(state_path)

    entries: list[Entry] = []
    for state_path in candidate_paths:
        if not state_path.is_file():
            continue
        rel_posix = state_path.relative_to(write_dir).as_posix()
        rel_parts = set(state_path.relative_to(write_dir).parts)
        if rel_parts & EXCLUDED_WRITE_PARTS:
            continue

        rel_parent = state_path.relative_to(write_dir).parent.as_posix()
        if rel_posix in referenced_targets or rel_parent in referenced_targets:
            continue

        fm = parse_frontmatter(state_path.read_text(encoding="utf-8-sig"))
        raw_verified = fm.get("last_verified", "").strip()
        if raw_verified in NULL_YAML_VALUES:
            continue
        verified_date = parse_iso_date(raw_verified)
        if verified_date is None or verified_date > as_of:
            continue

        top_dir = state_path.relative_to(write_dir).parts[0]
        topic = fm.get("topic", "").strip()
        if DOMAIN_DIR_RE.match(top_dir) and top_dir in DOMAIN_META:
            domain = top_dir
        elif rel_parent.startswith("_growth/tracks/"):
            domain = map_growth_domain(topic, fm.get("scope", ""), rel_parent)
        else:
            domain = "99_ETC"

        entries.append(
            Entry(
                domain=domain,
                slug=topic or state_path.parent.name,
                completed_on=verified_date,
                source=rel_posix,
            )
        )

    return entries


def count_labs(lab_repo: Path) -> int:
    if not lab_repo.is_dir():
        raise FileNotFoundError(f"Lab repo directory does not exist: {lab_repo}")

    total = 0
    for domain_dir in sorted(lab_repo.iterdir()):
        if (
            domain_dir.is_symlink()
            or not domain_dir.is_dir()
            or domain_dir.name.startswith(".")
            or domain_dir.name.startswith("bazel-")
            or domain_dir.name in EXCLUDED_LAB_TOP_DIRS
        ):
            continue
        for lab_dir in sorted(domain_dir.iterdir()):
            if (
                lab_dir.is_symlink()
                or not lab_dir.is_dir()
                or lab_dir.name.startswith(".")
            ):
                continue
            if (lab_dir / "README.md").is_file() or (lab_dir / "BUILD.bazel").is_file():
                total += 1
    return total


def build_topic_stats(
    window_entries: list[Entry],
    window_chapters: int,
) -> list[TopicStat]:
    if window_chapters == 0:
        return []

    counts: dict[str, int] = {}
    lang_slugs: set[str] = set()
    for entry in window_entries:
        domain = entry.domain if entry.domain in DOMAIN_META else "99_ETC"
        counts[domain] = counts.get(domain, 0) + 1
        if domain == "01_language":
            lang_slugs.add(entry.slug)

    ordered = sorted(counts.items(), key=lambda item: (-item[1], item[0]))

    if len(ordered) > 6:
        top_five = ordered[:5]
        other_sum = sum(c for _, c in ordered[5:])
        merged: list[tuple[str, int]] = []
        existing_other = 0
        for domain, count in top_five:
            if domain == "99_ETC":
                existing_other += count
            else:
                merged.append((domain, count))
        merged.append(("99_ETC", existing_other + other_sum))
        ordered = merged

    stats: list[TopicStat] = []
    for domain, count in ordered:
        default_label, light, dark = DOMAIN_META[domain]
        if domain == "01_language":
            label = "Go" if lang_slugs == {"lgo"} else "Languages"
        else:
            label = default_label
        pct = round(count * 100 / window_chapters)
        stats.append(
            TopicStat(
                domain=domain,
                label=label,
                count=count,
                pct=pct,
                light=light,
                dark=dark,
            )
        )
    return stats


def collect_stats(
    write_repo: Path,
    lab_repo: Path | None,
    as_of: date,
    window_days: int,
) -> StudyStats:
    write_dir = write_repo / "write"
    if not write_dir.is_dir():
        raise FileNotFoundError(f"Expected 'write/' directory under: {write_repo}")

    folder_exact, folder_prefix = discover_folder_domains(write_dir)
    queue_entries, referenced_targets = parse_queue_files(
        write_dir, as_of, folder_exact, folder_prefix
    )
    state_entries = scan_state_files(write_dir, as_of, referenced_targets)
    all_entries = queue_entries + state_entries

    window_start = as_of - timedelta(days=window_days)
    window_entries = [
        entry
        for entry in all_entries
        if entry.completed_on is not None and window_start <= entry.completed_on <= as_of
    ]

    dated = [entry.completed_on for entry in all_entries if entry.completed_on is not None]
    latest_date = max(dated) if dated else None

    window_chapters = len(window_entries)
    total_chapters = len(all_entries)
    labs = count_labs(lab_repo) if lab_repo is not None else None
    topics = build_topic_stats(window_entries, window_chapters)

    return StudyStats(
        as_of=as_of,
        window_days=window_days,
        window_start=window_start,
        window_chapters=window_chapters,
        total_chapters=total_chapters,
        labs=labs,
        latest_date=latest_date,
        topics=topics,
    )


def baseline(cy: float, font_size: float) -> float:
    return round(cy + font_size * 0.35, 1)


def render_svg(stats: StudyStats, theme: Theme) -> str:
    w = 495
    pad = 24
    inner_w = w - pad * 2  # 447

    topics = stats.topics
    num_rows = max(1, (len(topics) + 1) // 2)
    last_row_cy = 96 + (num_rows - 1) * 28
    divider_y = last_row_cy + 22
    footer_cy = divider_y + 19
    h = divider_y + 40  # 1 row: 158, 2 rows: 186, 3 rows: 214

    title_text = f"Study Focus · Last {stats.window_days}d"
    aria_label = f"Study Focus Last {stats.window_days} Days - {stats.window_chapters} chapters"
    chip_parts = [f"{stats.window_chapters} ch", f"{stats.total_chapters} total"]
    if stats.labs is not None:
        chip_parts.append(f"{stats.labs} labs")
    chip_text = " · ".join(chip_parts)
    chip_w = max(120, round(len(chip_text) * 6.5 + 24))
    chip_h = 22
    chip_x = w - pad - chip_w
    chip_y = 21

    lines = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" '
        f'viewBox="0 0 {w} {h}" role="img" aria-label="{xml_escape(aria_label)}">',
        f"  <title>{xml_escape(aria_label)}</title>",
        "  <defs>",
        f'    <clipPath id="stacked-clip-{theme.name}">'
        f'<rect x="{pad}" y="58" width="{inner_w}" height="12" rx="6"/>'
        f"</clipPath>",
        "  </defs>",
        f'  <rect x="0.5" y="0.5" width="{w - 1}" height="{h - 1}" '
        f'rx="10" fill="{theme.bg}" stroke="{theme.border}" stroke-width="1"/>',
        f'  <text x="{pad}" y="{baseline(32, 15)}" font-family="{FONT_SANS}" '
        f'font-size="15" font-weight="600" fill="{theme.text}">'
        f"{xml_escape(title_text)}</text>",
        f'  <rect x="{chip_x}" y="{chip_y}" width="{chip_w}" height="{chip_h}" '
        f'rx="11" fill="{theme.box}" stroke="{theme.border}" stroke-width="1"/>',
        f'  <text x="{chip_x + chip_w / 2:.1f}" y="{baseline(chip_y + chip_h / 2, 10.5)}" '
        f'font-family="{FONT_MONO}" font-size="10.5" font-weight="500" '
        f'text-anchor="middle" fill="{theme.muted}">'
        f"{xml_escape(chip_text)}</text>",
        f'  <rect x="{pad}" y="58" width="{inner_w}" height="12" rx="6" fill="{theme.track}"/>',
    ]

    if topics and stats.window_chapters > 0:
        gap = 2.0
        usable_w = inner_w - gap * (len(topics) - 1)
        lines.append(f'  <g clip-path="url(#stacked-clip-{theme.name})">')
        cur_x = float(pad)
        for idx, topic in enumerate(topics):
            seg_w = usable_w * (topic.count / stats.window_chapters)
            if idx == len(topics) - 1:
                seg_w = (pad + inner_w) - cur_x
            color = topic.light if theme.name == "light" else topic.dark
            lines.append(
                f'    <rect x="{cur_x:.2f}" y="58" width="{max(0.0, seg_w):.2f}" '
                f'height="12" fill="{color}"/>'
            )
            cur_x += seg_w + gap
        lines.append("  </g>")

        col_specs = ((pad, 236), (256, w - pad))
        for idx, topic in enumerate(topics):
            x0, x1 = col_specs[idx % 2]
            cy = 96 + (idx // 2) * 28
            color = topic.light if theme.name == "light" else topic.dark
            lines.append(f'  <circle cx="{x0 + 4.5:.1f}" cy="{cy}" r="4.5" fill="{color}"/>')
            lines.append(
                f'  <text x="{x0 + 16}" y="{baseline(cy, 12)}" font-family="{FONT_SANS}" '
                f'font-size="12" font-weight="500" fill="{theme.text}">'
                f"{xml_escape(topic.label)}</text>"
            )
            lines.append(
                f'  <text x="{x1}" y="{baseline(cy, 11)}" font-family="{FONT_MONO}" '
                f'font-size="11" text-anchor="end" fill="{theme.muted}">'
                f"{topic.count} ch ({topic.pct}%)</text>"
            )
    else:
        empty_msg = f"No Phase 4 completions in the last {stats.window_days}d"
        lines.append(
            f'  <text x="{w / 2:.1f}" y="{baseline(96, 12)}" font-family="{FONT_SANS}" '
            f'font-size="12" font-weight="500" text-anchor="middle" fill="{theme.muted}">'
            f"{xml_escape(empty_msg)}</text>"
        )

    topic_word = "topic" if len(topics) == 1 else "topics"
    footer_left = f"Phase 4 completed · {len(topics)} {topic_word}"
    footer_right = (
        f"Latest {stats.latest_date.isoformat()}" if stats.latest_date else "Latest —"
    )
    lines.extend(
        [
            f'  <line x1="{pad}" y1="{divider_y}" x2="{w - pad}" y2="{divider_y}" '
            f'stroke="{theme.track}" stroke-width="1"/>',
            f'  <text x="{pad}" y="{baseline(footer_cy, 11)}" font-family="{FONT_SANS}" '
            f'font-size="11" fill="{theme.muted}">'
            f"{xml_escape(footer_left)}</text>",
            f'  <text x="{w - pad}" y="{baseline(footer_cy, 11)}" font-family="{FONT_MONO}" '
            f'font-size="11" text-anchor="end" fill="{theme.muted}">'
            f"{xml_escape(footer_right)}</text>",
            "</svg>",
        ]
    )
    return "\n".join(lines) + "\n"


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Generate light/dark GitHub profile study-stats SVGs."
    )
    parser.add_argument(
        "--write-repo",
        required=True,
        type=Path,
        help="Path to StudyWrite repository root containing write/.",
    )
    parser.add_argument(
        "--lab-repo",
        default=None,
        type=Path,
        help="Optional path to StudyLab repository root.",
    )
    parser.add_argument(
        "--out-dir",
        default=Path("assets"),
        type=Path,
        help="Output directory for study-stats-light.svg and study-stats-dark.svg.",
    )
    parser.add_argument(
        "--as-of",
        default=None,
        help="Reference date in YYYY-MM-DD (defaults to today in KST UTC+9).",
    )
    parser.add_argument(
        "--window-days",
        default=60,
        type=int,
        help="Rolling window length in days (default: 60).",
    )
    parser.add_argument(
        "--json-summary",
        action="store_true",
        help="Print JSON summary of computed stats to stdout.",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    if args.window_days < 0:
        print("Error: --window-days must be >= 0", file=sys.stderr)
        return 2

    if args.as_of is not None:
        as_of = parse_iso_date(args.as_of)
        if as_of is None:
            print(f"Error: invalid --as-of date '{args.as_of}' (expected YYYY-MM-DD)", file=sys.stderr)
            return 2
    else:
        as_of = datetime.now(KST).date()

    stats = collect_stats(
        write_repo=args.write_repo,
        lab_repo=args.lab_repo,
        as_of=as_of,
        window_days=args.window_days,
    )

    args.out_dir.mkdir(parents=True, exist_ok=True)
    for theme_name in ("light", "dark"):
        svg_text = render_svg(stats, THEMES[theme_name])
        out_path = args.out_dir / f"study-stats-{theme_name}.svg"
        out_path.write_text(svg_text, encoding="utf-8")

    if args.json_summary:
        print(json.dumps(stats.to_summary_dict(), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
