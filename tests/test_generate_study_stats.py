#!/usr/bin/env python3
"""Unit tests for scripts/generate_study_stats.py using isolated temporary fixtures."""

from __future__ import annotations

import io
import json
import re
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from contextlib import redirect_stdout
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import generate_study_stats as mod  # noqa: E402

SVG_NS = "http://www.w3.org/2000/svg"
URL_RE = re.compile(r"https?://[^\s\"'<>]+")


def write_file(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def assert_svg_safe(testcase: unittest.TestCase, svg_text: str) -> ET.Element:
    testcase.assertNotIn("<script", svg_text.lower())
    urls = set(URL_RE.findall(svg_text))
    testcase.assertEqual(urls, {SVG_NS})
    return ET.fromstring(svg_text)


class GenerateStudyStatsTests(unittest.TestCase):
    def test_extract_dates_keeps_both_ends_of_ranges(self) -> None:
        # Given — every range form used in queue notes
        cases = {
            "2026-11-02~03": [date(2026, 11, 2), date(2026, 11, 3)],
            "2026-11-02~12-03": [date(2026, 11, 2), date(2026, 12, 3)],
            "2026-07-06~2026-08-26": [date(2026, 7, 6), date(2026, 8, 26)],
            "2026-12-24~27": [date(2026, 12, 24), date(2026, 12, 27)],
        }

        for text, expected in cases.items():
            with self.subTest(text=text):
                # When — dates are extracted
                actual = mod.extract_dates(text)

                # Then — no end is lost or misread as a day number
                self.assertEqual(actual, expected)

    def test_legend_path_without_counted_row_keeps_state(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            # Given — the legend names a STATE folder but its only row is not Phase 4
            repo = Path(tmp) / "StudyWrite"
            write_file(
                repo / "write/_review/_queue.md",
                """> `책` 은 slug 다 — container-image(07_devops/docs/artifact/container).

| 책 | 챕터 | 노트 | 상태 | 회차 | 다음 | 비고 |
|---|---|---|---|---|---|---|
| container-image | ch01 | 1 | 학습중 | - | - | - |
""",
            )
            write_file(
                repo / "write/07_devops/docs/artifact/container/STATE.md",
                '---\ntopic: container-image\nlast_verified: "2026-11-24" # ok\n---\n',
            )

            # When — stats are collected
            stats = mod.collect_stats(repo, None, date(2026, 12, 25), 60)

            # Then — the STATE entry survives, including its quoted date
            self.assertEqual(stats.total_chapters, 1)
            self.assertEqual(stats.latest_date, date(2026, 11, 24))

    def test_queue_statuses_window_boundaries_and_dates(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            # Given — queue rows covering every status, window edges and split files
            repo = Path(tmp) / "StudyWrite"
            queue = """# 큐
> `책` 은 slug 다 — lgo(lgo_learning-go) · custombook(05_data/book/custombook) · newslug(04_messaging/book/newslug).

| 상태 | 뜻 | 다음 행동 |
|---|---|---|
| `대기` | 설명 | 행동 |

| 책 | 챕터 | 노트 | 상태 | 회차 | 다음 | 비고 |
|---|---|---|---|---|---|---|
| lgo | ch01 | 1 | 대기 | - | - | 2026-10-26 완료 |
| lgo | ch02 | 1 | 게이트 | - | - | 2026-10-25 완료 |
| lml | ch01 | 1 | 진행중 | 1 | 2026-12-20 | 날짜 없음 폴백 |
| lml | ch02 | 1 | 재학습 | 2 | 2026-12-30 | 미래 다음 예정일은 제외 |
| kia | ch01 | 1 | `졸업` | 3 | 2026-12-05 | 2026-11-02~03 완료 |
| cks | ch01 | 1 | 학습중 | - | 2026-12-20 | 2026-12-20 미완료 |
| cks | ch02 | 1 | 미착수 | - | - | 2026-12-21 예정 |
| custombook | ch01 | 1 | 대기 | - | - | Phase 4 완료 2026-12-24 |
| newslug | ch01 | 1 | 대기 | - | - | Phase 4 완료 2026-12-27 |
"""
            write_file(repo / "write/_review/_queue.md", queue)
            # Second split file _queue_01.md
            queue_split = """| 책 | 챕터 | 노트 | 상태 | 회차 | 다음 | 비고 |
|---|---|---|---|---|---|---|
| rustbook | ch01 | 1 | 대기 | - | - | 2026-12-10 완료 |
"""
            write_file(repo / "write/_review/_queue_01.md", queue_split)
            write_file(repo / "write/01_language/book/rustbook/README.md", "# rust\n")

            # When — stats are collected
            stats = mod.collect_stats(
                write_repo=repo,
                lab_repo=None,
                as_of=date(2026, 12, 25),
                window_days=60,
            )

            # Then — only Phase 4 rows with past dates count
            # Future-only note (newslug 2026-12-27) excluded; 학습중/미착수 excluded.
            # Counted total: lgo ch01, lgo ch02, lml ch01, lml ch02, kia ch01, custombook ch01, rustbook ch01 = 7
            self.assertEqual(stats.total_chapters, 7)
            # In 60d [2026-10-26, 2026-12-25]: lgo ch01 (10-26), lml ch01 (12-20), kia ch01 (11-03), custombook ch01 (12-24), rustbook ch01 (12-10) = 5
            self.assertEqual(stats.window_chapters, 5)
            self.assertEqual(stats.latest_date, date(2026, 12, 24))
            self.assertIsNone(stats.labs)

            labels = {t.domain: t.label for t in stats.topics}
            counts = {t.domain: t.count for t in stats.topics}
            self.assertEqual(labels["01_language"], "Languages")
            self.assertEqual(
                counts,
                {"01_language": 2, "02_os": 1, "05_data": 1, "08_cloud": 1},
            )

    def test_state_merge_dedup_and_exclusions(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            # Given — queue rows plus STATE files that overlap or must be excluded
            repo = Path(tmp) / "StudyWrite"
            queue = """# 큐
> `책` 은 slug 다 — container-image(07_devops/docs/artifact/container).

| 책 | 챕터 | 노트 | 상태 | 회차 | 다음 | 비고 |
|---|---|---|---|---|---|---|
| container-image | ch03 | 1 | 게이트 | - | - | 03-01 완료(2026-11-24, `07_devops/docs/artifact/container/STATE.md`) |
| lml | ch01 | 1 | 학습중 | - | - | 참조만 함 `02_os/docs/kernel/STATE.md` |
"""
            write_file(repo / "write/_review/_queue.md", queue)
            # Referenced by P4 row -> MUST be deduplicated
            write_file(
                repo / "write/07_devops/docs/artifact/container/STATE.md",
                "---\ntopic: container-image\nlast_verified: 2026-11-24\n---\n",
            )
            # Referenced only by 학습중 row -> MUST still count
            write_file(
                repo / "write/02_os/docs/kernel/STATE.md",
                "---\ntopic: kernel-io\nlast_verified: 2026-12-01\n---\n",
            )
            # Unverified values -> MUST be skipped
            for sub, val in (("a", "null"), ("b", "~"), ("c", ""), ("d", "2026-02-30")):
                write_file(
                    repo / f"write/03_architecture/docs/{sub}/STATE.md",
                    f"---\ntopic: {sub}\nlast_verified: {val}\n---\n",
                )
            # Growth tracks: cilium must map to 08_cloud (not 07_devops via 'ci' substring)
            write_file(
                repo / "write/_growth/tracks/cilium-net/STATE.md",
                "---\ntopic: cilium-net\nscope: durable\nlast_verified: 2026-12-20\n---\n",
            )
            write_file(
                repo / "write/_growth/tracks/jenkins-ci/STATE.md",
                "---\ntopic: jenkins-upgrade\nscope: durable\nlast_verified: 2026-12-18\n---\n",
            )
            write_file(
                repo / "write/_growth/tracks/misc-track/STATE.md",
                "---\ntopic: reading-notes\nscope: durable\nlast_verified: 2026-12-15\n---\n",
            )
            # Defensively excluded dirs
            write_file(
                repo / "write/_company/docs/secret/STATE.md",
                "---\ntopic: secret\nlast_verified: 2026-12-22\n---\n",
            )
            write_file(
                repo / "write/_career/docs/resume/STATE.md",
                "---\ntopic: resume\nlast_verified: 2026-12-22\n---\n",
            )

            # When — stats are collected
            stats = mod.collect_stats(
                write_repo=repo,
                lab_repo=None,
                as_of=date(2026, 12, 25),
                window_days=60,
            )
            # Then — duplicates and private folders are not counted
            # queue: container-image ch03 (1)
            # states: kernel (1), cilium (1), jenkins (1), misc (1)
            self.assertEqual(stats.total_chapters, 5)
            self.assertEqual(stats.window_chapters, 5)
            self.assertEqual(stats.latest_date, date(2026, 12, 20))
            by_domain = {t.domain: t.count for t in stats.topics}
            self.assertEqual(
                by_domain,
                {"07_devops": 2, "02_os": 1, "08_cloud": 1, "99_ETC": 1},
            )

    def test_count_labs_excludes_meta_and_hidden_dirs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            # Given — real labs mixed with meta, hidden, empty and symlinked folders
            lab = Path(tmp) / "StudyLab"
            write_file(lab / "net/podwire/README.md", "# podwire\n")
            write_file(lab / "net/npg/BUILD.bazel", "# build\n")
            write_file(lab / "k8s/cluster/README.md", "# k8s\n")
            write_file(lab / "k8s/cluster/BUILD.bazel", "# build\n")
            write_file(lab / "k8s/.hidden/README.md", "# hidden\n")
            write_file(lab / "k8s/empty/notes.txt", "no marker\n")
            write_file(lab / "libs/helper/README.md", "# meta\n")
            write_file(lab / "tools/checker/BUILD.bazel", "# meta\n")
            write_file(lab / "third_party/pkg/README.md", "# meta\n")
            write_file(lab / ".github/workflows/README.md", "# hidden top\n")
            write_file(lab / "bazel-out/sub/README.md", "# bazel\n")
            (lab / "net/link-lab").symlink_to(lab / "net/npg")

            # When — labs are counted
            total = mod.count_labs(lab)

            # Then — only marker-bearing lab folders count
            self.assertEqual(total, 3)

    def test_zero_completions_edge_case(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            # Given — the only completion is older than the window
            repo = Path(tmp) / "StudyWrite"
            queue = """| 책 | 챕터 | 노트 | 상태 | 회차 | 다음 | 비고 |
|---|---|---|---|---|---|---|
| lgo | ch01 | 1 | 대기 | - | - | 2026-01-10 완료 |
"""
            write_file(repo / "write/_review/_queue.md", queue)

            stats = mod.collect_stats(
                write_repo=repo,
                lab_repo=None,
                as_of=date(2026, 12, 25),
                window_days=60,
            )
            # When / Then — both themes render the empty state
            self.assertEqual(stats.window_chapters, 0)
            self.assertEqual(stats.total_chapters, 1)
            self.assertEqual(stats.latest_date, date(2026, 1, 10))

            for theme_name in ("light", "dark"):
                svg = mod.render_svg(stats, mod.THEMES[theme_name])
                assert_svg_safe(self, svg)
                self.assertIn("No Phase 4 completions in the last 60d", svg)
                self.assertIn("Latest 2026-01-10", svg)
                self.assertNotIn("labs", svg)

    def test_dynamic_heights_bucketing_and_xml_escaping(self) -> None:
        # Given — 1, 4, 7 topics and a label with XML characters
        # When / Then — each case is rendered and checked in turn
        # 1 topic -> 1 row (158px) and Go label when only lgo
        one_entries = [mod.Entry("01_language", "lgo", date(2026, 12, 20), "q")]
        one_stats = mod.StudyStats(
            as_of=date(2026, 12, 25),
            window_days=60,
            window_start=date(2026, 10, 26),
            window_chapters=1,
            total_chapters=1,
            labs=2,
            latest_date=date(2026, 12, 20),
            topics=mod.build_topic_stats(one_entries, 1),
        )
        self.assertEqual(one_stats.topics[0].label, "Go")
        one_svg = mod.render_svg(one_stats, mod.THEMES["light"])
        self.assertEqual(assert_svg_safe(self, one_svg).attrib["height"], "158")

        # 4 topics -> 2 rows (186px)
        four_entries = [
            mod.Entry("02_os", "lml", date(2026, 12, 1), "q"),
            mod.Entry("01_language", "lgo", date(2026, 12, 2), "q"),
            mod.Entry("08_cloud", "cks", date(2026, 12, 3), "q"),
            mod.Entry("07_devops", "container-image", date(2026, 12, 4), "q"),
        ]
        four_stats = mod.StudyStats(
            as_of=date(2026, 12, 25),
            window_days=60,
            window_start=date(2026, 10, 26),
            window_chapters=4,
            total_chapters=4,
            labs=4,
            latest_date=date(2026, 12, 4),
            topics=mod.build_topic_stats(four_entries, 4),
        )
        four_svg = mod.render_svg(four_stats, mod.THEMES["dark"])
        self.assertEqual(assert_svg_safe(self, four_svg).attrib["height"], "186")
        self.assertIn("OS &amp; Linux", four_svg)
        self.assertIn("DevOps &amp; Container", four_svg)

        # 7 topics -> top 5 + single Other bucket (6 items, 3 rows, 214px)
        seven_entries = [
            mod.Entry("01_language", "lgo", date(2026, 12, 1), "q"),
            mod.Entry("01_language", "lgo", date(2026, 12, 2), "q"),
            mod.Entry("01_language", "lgo", date(2026, 12, 3), "q"),
            mod.Entry("02_os", "lml", date(2026, 12, 1), "q"),
            mod.Entry("02_os", "lml", date(2026, 12, 2), "q"),
            mod.Entry("03_architecture", "bmf", date(2026, 12, 1), "q"),
            mod.Entry("03_architecture", "bmf", date(2026, 12, 2), "q"),
            mod.Entry("04_messaging", "k", date(2026, 12, 1), "q"),
            mod.Entry("05_data", "d", date(2026, 12, 1), "q"),
            mod.Entry("06_observability", "o", date(2026, 12, 1), "q"),
            mod.Entry("08_cloud", "cks", date(2026, 12, 1), "q"),
        ]
        seven_topics = mod.build_topic_stats(seven_entries, len(seven_entries))
        self.assertEqual(len(seven_topics), 6)
        self.assertEqual(seven_topics[-1].label, "Other")
        self.assertEqual(seven_topics[-1].count, 2)
        seven_stats = mod.StudyStats(
            as_of=date(2026, 12, 25),
            window_days=60,
            window_start=date(2026, 10, 26),
            window_chapters=len(seven_entries),
            total_chapters=len(seven_entries),
            labs=7,
            latest_date=date(2026, 12, 3),
            topics=seven_topics,
        )
        seven_svg = mod.render_svg(seven_stats, mod.THEMES["light"])
        self.assertEqual(assert_svg_safe(self, seven_svg).attrib["height"], "214")

        # Escaping check with special XML characters
        evil = mod.TopicStat("99_ETC", '<Other & "Test">', 1, 100, "#111111", "#eeeeee")
        evil_stats = mod.StudyStats(
            as_of=date(2026, 12, 25),
            window_days=60,
            window_start=date(2026, 10, 26),
            window_chapters=1,
            total_chapters=1,
            labs=0,
            latest_date=date(2026, 12, 25),
            topics=[evil],
        )
        evil_svg = mod.render_svg(evil_stats, mod.THEMES["light"])
        assert_svg_safe(self, evil_svg)
        self.assertIn("&lt;Other &amp; &quot;Test&quot;&gt;", evil_svg)

    def test_cli_json_and_stable_bytes_across_unchanged_days(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            # Given — one completion and one lab
            base = Path(tmp)
            repo = base / "StudyWrite"
            lab = base / "StudyLab"
            out_a = base / "out_a"
            out_b = base / "out_b"

            write_file(
                repo / "write/_review/_queue.md",
                """| 책 | 챕터 | 노트 | 상태 | 회차 | 다음 | 비고 |
|---|---|---|---|---|---|---|
| lgo | ch01 | 1 | 대기 | - | - | 2026-12-20 완료 |
""",
            )
            write_file(lab / "net/sample/README.md", "# sample\n")

            # When — the CLI runs today and again the next day
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = mod.main(
                    [
                        "--write-repo",
                        str(repo),
                        "--lab-repo",
                        str(lab),
                        "--out-dir",
                        str(out_a),
                        "--as-of",
                        "2026-12-25",
                        "--json-summary",
                    ]
                )
            self.assertEqual(rc, 0)
            # Then — the summary matches and the SVG bytes do not change
            payload = json.loads(buf.getvalue())
            self.assertEqual(payload["window_chapters"], 1)
            self.assertEqual(payload["total_chapters"], 1)
            self.assertEqual(payload["labs"], 1)
            self.assertEqual(payload["latest_date"], "2026-12-20")

            # Next day with no new completion and no expiry -> byte-identical SVGs
            rc2 = mod.main(
                [
                    "--write-repo",
                    str(repo),
                    "--lab-repo",
                    str(lab),
                    "--out-dir",
                    str(out_b),
                    "--as-of",
                    "2026-12-26",
                ]
            )
            self.assertEqual(rc2, 0)
            for name in ("study-stats-light.svg", "study-stats-dark.svg"):
                self.assertEqual(
                    (out_a / name).read_bytes(),
                    (out_b / name).read_bytes(),
                )


if __name__ == "__main__":
    unittest.main()
