"""Regression checks for scheduled contribution artwork refreshes."""
import copy
from datetime import date, timedelta, datetime, timezone
import importlib.util
import io
import json
from pathlib import Path
import re
import tempfile
import unittest
from unittest.mock import patch
import xml.etree.ElementTree as ET

SCRIPT = Path(__file__).resolve().parents[1] / "update-activity-art.py"
spec = importlib.util.spec_from_file_location("activity_art", SCRIPT)
art = importlib.util.module_from_spec(spec)
spec.loader.exec_module(art)


def sample_days(through):
    first = through - timedelta(days=167)
    days = [
        {"date": (first + timedelta(days=i)).isoformat(), "count": i % 9,
         "level": 0 if i % 9 == 0 else 1}
        for i in range(168)
    ]
    return first, days


def calendar_html(days):
    parts = []
    for day in days:
        identity = "day-" + day["date"]
        label = (f'{day["count"]} contributions on this day.'
                 if day["count"] else "No contributions on this day.")
        parts.append(f'<td id="{identity}" data-date="{day["date"]}" data-level="{day["level"]}"></td>')
        parts.append(f'<tool-tip for="{identity}">{label}</tool-tip>')
    return "".join(parts)


class CalendarTests(unittest.TestCase):
    def test_parser_handles_zero_singular_and_grouped_counts(self):
        parser = art.CalendarParser()
        parser.feed(
            '<td id="a" data-date="2026-10-23" data-level="0"></td>'
            '<td id="b" data-date="2026-10-24" data-level="1"></td>'
            '<td id="c" data-date="2026-10-25" data-level="4"></td>'
            '<tool-tip for="a">No contributions on October 23rd.</tool-tip>'
            '<tool-tip for="b">1 contribution on October 24th.</tool-tip>'
            '<tool-tip for="c">1,234 contributions on October 25th.</tool-tip>'
        )
        self.assertEqual([item["count"] for item in parser.days().values()], [0, 1, 1234])

    def test_unknown_tooltip_fails_instead_of_inventing_a_zero(self):
        parser = art.CalendarParser()
        parser.feed('<td id="a" data-date="2026-10-25" data-level="0"></td>'
                    '<tool-tip for="a">Calendar unavailable.</tool-tip>')
        with self.assertRaisesRegex(ValueError, "Unrecognized"):
            parser.days()

    def test_collection_crosses_the_year_boundary_without_missing_days(self):
        through = date(2027, 1, 4)
        first, days = sample_days(through)
        requested = []

        def public_calendar(request, timeout):
            requested.append(request.full_url)
            self.assertFalse(request.has_header("Authorization"))
            year = int(request.full_url.split("from=")[1][:4])
            subset = [day for day in days if day["date"].startswith(str(year))]
            return io.BytesIO(calendar_html(subset).encode())

        with patch.object(art, "urlopen", side_effect=public_calendar):
            actual_first, actual_days, sources = art.collect_days(through, None)
        self.assertEqual(actual_first, first)
        self.assertEqual(actual_days, days)
        self.assertEqual(len(requested), 2)
        self.assertEqual(sources, requested)

    def test_missing_public_calendar_day_stops_generation(self):
        through = date(2026, 10, 25)
        _, days = sample_days(through)
        with patch.object(art, "urlopen", return_value=io.BytesIO(calendar_html(days[:-1]).encode())):
            with self.assertRaisesRegex(ValueError, "Missing calendar day"):
                art.collect_days(through, None)

    def test_cached_data_rejects_gaps_and_negative_or_noninteger_counts(self):
        through = date(2026, 10, 25)
        first, days = sample_days(through)
        for value in [-1, True, 1.5]:
            invalid = copy.deepcopy(days)
            invalid[0]["count"] = value
            with self.subTest(count=value), self.assertRaises(ValueError):
                art.validate_days(invalid, first, through)
        invalid = copy.deepcopy(days)
        invalid[1]["date"] = invalid[0]["date"]
        with self.assertRaisesRegex(ValueError, "consecutive"):
            art.validate_days(invalid, first, through)

    def test_all_four_images_preserve_calendar_values(self):
        through = date(2026, 10, 25)
        first, days = sample_days(through)
        for dark in (False, True):
            for mobile in (False, True):
                with self.subTest(dark=dark, mobile=mobile):
                    root = ET.fromstring(art.render(days, first, through, dark, mobile))
                    records = [
                        (node.attrib["data-date"], int(node.attrib["data-count"]))
                        for node in root.iter() if "data-date" in node.attrib
                    ]
                    self.assertEqual(records, [(day["date"], day["count"]) for day in days])
                    self.assertEqual(int(root.attrib["data-total"]), sum(day["count"] for day in days))

    def test_skyline_labels_and_building_heights_follow_daily_counts(self):
        through = date(2027, 1, 1)
        first, days = sample_days(through)
        days[-1].update(count=157, level=4)
        total = sum(day["count"] for day in days)
        active = sum(day["count"] > 0 for day in days)
        for mobile in (False, True):
            with self.subTest(mobile=mobile):
                root = ET.fromstring(art.render(days, first, through, True, mobile))
                labels = [node.text for node in root.findall(".//{*}text")]
                self.assertEqual(labels[:6], [
                    f"{total:,}", "Contributions", str(active), "Active days", "157", "Most in a day"
                ])
                bars = root.findall(".//{*}rect[@data-count]")
                unit = float(bars[-1].get("height")) / 157
                self.assertGreater(unit, 0)
                for bar, day in zip(bars, days, strict=True):
                    if day["count"]:
                        self.assertAlmostEqual(float(bar.get("height")), unit * day["count"], delta=.006)

    def test_a_completely_quiet_period_renders_without_dividing_by_zero(self):
        through = date(2026, 10, 25)
        first, days = sample_days(through)
        for day in days:
            day.update(count=0, level=0)
        root = ET.fromstring(art.render(days, first, through, True, True))
        self.assertEqual(root.attrib["data-total"], "0")
        self.assertEqual(root.attrib["data-active-days"], "0")


class RotationTests(unittest.TestCase):
    def test_cycle_is_stable_across_year_and_leap_day_boundaries(self):
        expected = ("classic", "mountain", "mixtape", "koi")
        self.assertEqual(art.THEMES, expected)
        for start in (date(2026, 12, 29), date(2028, 2, 27)):
            cycle = [art.theme_for_day(start + timedelta(days=i)) for i in range(8)]
            self.assertEqual(cycle[:4], cycle[4:])
            self.assertEqual(set(cycle[:4]), set(expected))
            for a, b in zip(cycle, cycle[1:]):
                self.assertEqual(b, expected[(expected.index(a) + 1) % 4])

    def test_each_edition_keeps_the_same_content_and_resolves_all_artwork(self):
        source = (art.ROOT / "README.md").read_text(encoding="utf-8")
        current = source
        headers = set()
        for theme in art.THEMES:
            with self.subTest(theme=theme):
                current = art.themed_readme(current, theme)
                self.assertEqual(current, art.themed_readme(current, theme))
                self.assertEqual(current, art.themed_readme(source, theme))
                self.assertEqual(art.themed_readme(current, "mountain"),
                                 art.themed_readme(source, "mountain"))
                featured, tools = current.split("<details>")
                groups = featured.split("### ")[1:]
                self.assertEqual([group.count("stack/compact/") for group in groups], [9, 9])
                self.assertIn("More technologies &amp; tools (40)", tools)
                self.assertEqual(tools.count("stack/"), 40)
                names = re.findall(r'stack/[^"]+" alt="([^"]+)"', current)
                self.assertEqual(len(set(names)), 58)
                self.assertNotIn("Weekly activity", current)
                paths = re.findall(r'(?:src|srcset)="\./(assets/[^"]+)"', current)
                self.assertEqual(len(paths), 72)
                for path in paths:
                    svg = ET.parse(art.ROOT / path)
                    if "/stack/compact/" in path:
                        badge = svg.getroot()
                        self.assertEqual(badge.get("viewBox"), "0 0 88 30", path)
                        self.assertEqual((badge.get("width"), badge.get("height")), ("88", "30"), path)
                        title = badge.find("{*}title").text
                        self.assertEqual(badge.findall("{*}text")[-1].text, title, path)
                        self.assertIn(f'src="./{path}" alt="{title}" width="88"', current)
                    if path.endswith("/header.svg"):
                        headers.add(ET.tostring(svg.getroot()))
        self.assertEqual(len(headers), 4)

    def test_every_design_plots_all_days_in_all_sizes_and_color_modes(self):
        through = date(2027, 1, 1)
        first, days = sample_days(through)
        for dark in (True, False):
            for mobile in (True, False):
                designs = set()
                for theme in art.THEMES:
                    with self.subTest(theme=theme, dark=dark, mobile=mobile):
                        svg = art.render(days, first, through, dark, mobile, theme)
                        designs.add(svg)
                        root = ET.fromstring(svg)
                        bars = root.findall(".//{*}rect[@data-count]")
                        self.assertEqual([(b.get("data-date"), int(b.get("data-count"))) for b in bars],
                                         [(d["date"], d["count"]) for d in days])
                self.assertEqual(len(designs), 4)


class RefreshTests(unittest.TestCase):
    def setUp(self):
        self.workspace = tempfile.TemporaryDirectory()
        self.addCleanup(self.workspace.cleanup)
        self.root = Path(self.workspace.name)
        self.output = self.root / "assets" / "activity"
        self.readme = self.root / "README.md"
        self.readme.write_text(
            '<p>Keep my other profile content.</p>\n'
            f'<sub>A 24-week snapshot of my <a href="https://github.com/{art.ACCOUNT}?tab=overview">'
            'public GitHub calendar</a>, through October 24, 2026.</sub>\n',
            encoding="utf-8",
        )
        self.through = date(2026, 10, 25)
        self.first, self.days = sample_days(self.through)
        self.patches = [
            patch.object(art, "ROOT", self.root),
            patch.object(art, "OUTPUT", self.output),
            patch("sys.argv", ["update-activity-art.py", "--through", self.through.isoformat()]),
            patch("sys.stdout", new_callable=io.StringIO),
        ]
        for item in self.patches:
            item.start()
            self.addCleanup(item.stop)

    def refresh(self, days=None):
        records = copy.deepcopy(self.days if days is None else days)
        with patch.object(art, "collect_days", return_value=(self.first, records, ["https://github.com/public-calendar"])):
            art.main()

    def files(self):
        return {file.relative_to(self.root).as_posix(): file.read_bytes()
                for file in self.root.rglob("*") if file.is_file()}

    def test_identical_fetches_do_not_change_files_even_when_time_changes(self):
        self.refresh()
        before = self.files()
        with patch.object(art, "datetime") as clock:
            clock.now.return_value = datetime(2099, 1, 1, tzinfo=timezone.utc)
            self.refresh()
        self.assertEqual(self.files(), before)
        self.assertIn("Updated daily.", self.readme.read_text(encoding="utf-8"))
        self.assertIn("Keep my other profile content.", self.readme.read_text(encoding="utf-8"))

    def test_a_backfilled_contribution_changes_data_and_images(self):
        self.refresh()
        before = self.files()
        changed = copy.deepcopy(self.days)
        changed[4]["count"] += 3
        self.refresh(changed)
        after = self.files()
        self.assertNotEqual(before["assets/activity/calendar.json"], after["assets/activity/calendar.json"])
        for name in ("skyline.svg", "skyline-light.svg", "skyline-mobile.svg", "skyline-mobile-light.svg"):
            self.assertNotEqual(before["assets/activity/" + name], after["assets/activity/" + name])

    def test_daily_run_switches_readme_and_skyline_together_and_retries_cleanly(self):
        source = (SCRIPT.parents[1] / "README.md").read_text(encoding="utf-8")
        self.readme.write_text(source, encoding="utf-8")
        for i, theme in enumerate(art.THEMES):
            self.through = art.FIRST_DAY + timedelta(days=i - 1)
            self.first, self.days = sample_days(self.through)
            with patch("sys.argv", [str(SCRIPT), "--through", self.through.isoformat()]):
                self.refresh()
                before = self.files()
                self.refresh()
                self.assertEqual(before, self.files())
                actual = self.readme.read_text(encoding="utf-8")
                self.assertEqual(actual, art.themed_readme(actual, theme))
                self.assertIn(f"through {self.through:%B} {self.through.day}, {self.through.year}", actual)
                skyline = (self.output / "skyline.svg").read_text(encoding="utf-8")
                self.assertEqual(skyline, art.render(self.days, self.first, self.through, True, False, theme))

    def test_missing_theme_asset_stops_before_writing(self):
        self.readme.write_text('<img src="./assets/header.svg" />\n' +
                               self.readme.read_text(encoding="utf-8"), encoding="utf-8")
        before = self.files()
        with patch.object(art, "ASSETS", self.root), self.assertRaises(FileNotFoundError):
            self.refresh()
        self.assertEqual(before, self.files())

    def test_missing_caption_does_not_publish_partial_outputs(self):
        self.readme.write_text("A different README.\n", encoding="utf-8")
        before = self.files()
        with self.assertRaisesRegex(ValueError, "snapshot caption"):
            self.refresh()
        self.assertEqual(self.files(), before)


if __name__ == "__main__":
    unittest.main()
