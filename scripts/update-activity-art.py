"""Rotate the profile theme and render its skyline from the public calendar."""
from __future__ import annotations

import argparse
from datetime import date, datetime, timedelta, timezone
from html import escape
from html.parser import HTMLParser
import json
from pathlib import Path
import re
import xml.etree.ElementTree as ET
from urllib.parse import urlencode
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "assets" / "activity"
ACCOUNT = "pokharelsandeep333-commits"
WEEKS = 24
ASSETS = ROOT / "assets"
THEMES = ("classic", "mountain", "mixtape", "koi")
FIRST_DAY = date(2026, 12, 29)


def theme_for_day(day: date) -> str:
    """A retry on the same date always selects the same design."""
    return THEMES[(day - FIRST_DAY).days % len(THEMES)]


def themed_readme(content: str, theme: str) -> str:
    """Keep one editable README. Switch only local presentation assets."""
    if theme not in THEMES:
        raise ValueError("Unknown profile theme")

    def change_path(match):
        asset = match["asset"]
        # Mountain is the base design. Classic uses its navy stack badges.
        shared = theme == "mountain" or (theme == "classic" and asset.startswith("stack/"))
        path = Path(asset) if shared else Path("themes") / theme / asset
        if not (ASSETS / path).is_file():
            raise FileNotFoundError(path)
        return f'{match["attr"]}="./assets/{path.as_posix()}"'

    return re.sub(
        r'(?P<attr>src|srcset)="\./assets/(?:themes/[a-z]+/)?'
        r'(?P<asset>(?:header[\w-]*|(?:connect|projects|stack)/(?:featured/)?[\w-]+)\.svg)"',
        change_path, content,
    )


class CalendarParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.cells = {}
        self.tooltips = {}
        self.current_id = None
        self.parts = []

    def handle_starttag(self, tag, attributes):
        attributes = dict(attributes)
        if tag == "td" and "data-date" in attributes:
            self.cells[attributes["id"]] = {
                "date": attributes["data-date"],
                "level": int(attributes["data-level"]),
            }
        if tag == "tool-tip":
            self.current_id = attributes.get("for")
            self.parts = []

    def handle_endtag(self, tag):
        if tag == "tool-tip" and self.current_id:
            self.tooltips[self.current_id] = "".join(self.parts).strip()
            self.current_id = None

    def handle_data(self, value):
        if self.current_id:
            self.parts.append(value)

    def days(self):
        result = {}
        for cell_id, item in self.cells.items():
            tooltip = self.tooltips.get(cell_id, "")
            match = re.fullmatch(r"([\d,]+) contributions? on .+", tooltip)
            if match:
                count = int(match.group(1).replace(",", ""))
            elif tooltip.startswith("No contributions on "):
                count = 0
            else:
                raise ValueError(f"Unrecognized contribution tooltip for {item['date']}")
            if count < 0 or not 0 <= item["level"] <= 4:
                raise ValueError("Invalid contribution data")
            date.fromisoformat(item["date"])
            result[item["date"]] = {**item, "count": count}
        if not result:
            raise ValueError("The public calendar contained no day cells")
        return result


def calendar_url(year: int, through: date) -> str:
    end = min(through, date(year, 12, 31))
    query = urlencode({"from": f"{year}-01-01", "to": end.isoformat()})
    return f"https://github.com/users/{ACCOUNT}/contributions?{query}"


def collect_days(through: date, html_file: Path | None):
    first = through - timedelta(days=WEEKS * 7 - 1)
    available = {}
    sources = []
    for year in range(first.year, through.year + 1):
        url = calendar_url(year, through)
        sources.append(url)
        if html_file:
            content = html_file.read_text(encoding="utf-8")
        else:
            request = Request(url, headers={"User-Agent": "Mozilla/5.0 (GitHub profile artwork)"})
            with urlopen(request, timeout=25) as response:
                content = response.read().decode("utf-8")
        parser = CalendarParser()
        parser.feed(content)
        available.update(parser.days())
    days = []
    for offset in range(WEEKS * 7):
        day = (first + timedelta(days=offset)).isoformat()
        if day not in available:
            raise ValueError(f"Missing calendar day: {day}. No zero values were invented.")
        days.append(available[day])
    return first, days, sources


def validate_days(days, first: date, through: date):
    if len(days) != WEEKS * 7 or first + timedelta(days=len(days) - 1) != through:
        raise ValueError("Expected a complete 168-day calendar range")
    for offset, day in enumerate(days):
        if day["date"] != (first + timedelta(days=offset)).isoformat():
            raise ValueError("Calendar days must be consecutive and ordered")
        if type(day["count"]) is not int or day["count"] < 0:
            raise ValueError("Contribution counts must be nonnegative integers")
        if type(day["level"]) is not int or not 0 <= day["level"] <= 4:
            raise ValueError("Contribution levels must be integers from 0 to 4")


def keep_fetch_time_if_unchanged(data, previous):
    comparable = lambda item: {key: value for key, value in item.items() if key != "fetchedAtUtc"}
    if comparable(data) == comparable(previous) and previous.get("fetchedAtUtc"):
        data["fetchedAtUtc"] = previous["fetchedAtUtc"]
    return data


def short_date(day: date):
    return f"{day:%b} {day.day}"


def blend(hex_color: str, amount: float):
    values = [int(hex_color[i:i + 2], 16) for i in (1, 3, 5)]
    return "#" + "".join(f"{round(value + (255 - value) * amount):02x}" for value in values)


def render_classic(days, first: date, through: date, dark: bool, mobile: bool):
    width, height = (640, 410) if mobile else (1280, 340)
    bg = "#050e1f" if dark else "#F4F7FC"
    ink = "#e8edf5" if dark else "#002D62"
    muted = "#9AACCA" if dark else "#50627D"
    gold = "#FFC72C"
    rule = "#24446C" if dark else "#CDD8E8"
    total = sum(day["count"] for day in days)
    active = sum(day["count"] > 0 for day in days)
    peak = max(day["count"] for day in days)
    chart_x, chart_width, baseline = (28, 578, 330) if mobile else (338, 892, 263)
    chart_height = 146 if mobile else 158
    step = chart_width / len(days)
    bar_width = step * 0.64
    depth = step * 0.22
    palette = ["#142943" if dark else "#DDE6F1", "#2C5F94", "#4C8DC2", "#C5A336", gold]
    buildings = []
    months = []
    last_label = -30
    for index, day in enumerate(days):
        parsed = date.fromisoformat(day["date"])
        x = chart_x + index * step
        count = day["count"]
        bar_height = count / peak * chart_height if peak else 0
        color = palette[day["level"]]
        title = escape(f"{day['date']}: {count} GitHub contributions")
        if (index == 0 or parsed.day == 1) and index - last_label >= 14:
            months.append((min(x, chart_x + chart_width - 32), f"{parsed:%b}"))
            last_label = index
        if count == 0:
            buildings.append(f'<rect x="{x:.2f}" y="{baseline:.2f}" width="{bar_width:.2f}" height="1.5" fill="{palette[0]}" data-date="{day["date"]}" data-count="0"><title>{title}</title></rect>')
            continue
        top = baseline - bar_height
        buildings.append(
            f'<g><title>{title}</title>'
            f'<rect x="{x:.2f}" y="{top:.2f}" width="{bar_width:.2f}" height="{bar_height:.2f}" fill="{color}" data-date="{day["date"]}" data-count="{count}"/>'
            f'<path d="M{x:.2f} {top:.2f}l{depth:.2f} {-depth:.2f}h{bar_width:.2f}l{-depth:.2f} {depth:.2f}Z" fill="{blend(color,.22)}"/>'
            f'<path d="M{x+bar_width:.2f} {top:.2f}l{depth:.2f} {-depth:.2f}v{bar_height:.2f}l{-depth:.2f} {depth:.2f}Z" fill="{color}" opacity=".55"/>'
            '</g>'
        )
    month_labels = "".join(
        f'<text x="{x:.2f}" y="{baseline+27}" fill="{muted}" font-family="Consolas,monospace" font-size="{16 if mobile else 14}">{label}</text>'
        for x, label in months
    )
    if mobile:
        total_label_x = 52 + len(f"{total:,}") * 34
        labels = f'''
  <text x="28" y="41" fill="{ink}" font-family="Segoe UI,Arial,sans-serif" font-size="30" font-weight="600">Contribution skyline</text>
  <text x="26" y="108" fill="{ink}" font-family="Segoe UI,Arial,sans-serif" font-size="58" font-weight="700">{total:,}</text>
  <text x="{total_label_x}" y="89" fill="{muted}" font-family="Segoe UI,Arial,sans-serif" font-size="22">GitHub contributions</text>
  <text x="28" y="144" fill="{muted}" font-family="Segoe UI,Arial,sans-serif" font-size="20">{active} active days · {WEEKS} weeks · {short_date(first)} to {short_date(through)}</text>
  <text x="28" y="390" fill="{muted}" font-family="Consolas,monospace" font-size="16">PUBLIC CALENDAR / THROUGH {through.isoformat()} / UTC</text>'''
    else:
        labels = f'''
  <text x="32" y="44" fill="{gold if dark else '#002D62'}" font-family="Consolas,monospace" font-size="15" letter-spacing="1.3">GITHUB / CONTRIBUTION SKYLINE</text>
  <text x="29" y="139" fill="{ink}" font-family="Segoe UI,Arial,sans-serif" font-size="76" font-weight="700" letter-spacing="-2">{total:,}</text>
  <text x="33" y="174" fill="{muted}" font-family="Segoe UI,Arial,sans-serif" font-size="22">GitHub contributions</text>
  <text x="33" y="217" fill="{ink}" font-family="Segoe UI,Arial,sans-serif" font-size="20">{active} active days · {WEEKS} weeks</text>
  <text x="33" y="251" fill="{muted}" font-family="Segoe UI,Arial,sans-serif" font-size="18">{short_date(first)} to {short_date(through)}, {through.year}</text>
  <path d="M305 78V278" stroke="{rule}"/>
  <text x="33" y="317" fill="{muted}" font-family="Consolas,monospace" font-size="13">PUBLIC GITHUB CALENDAR · ONE BUILDING PER ACTIVE DAY · CALENDAR DATES ARE UTC · SNAPSHOT THROUGH {through.isoformat()}</text>'''
    svg = f'''<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}" role="img" aria-labelledby="title desc" data-total="{total}" data-active-days="{active}" data-days="{len(days)}">
  <title id="title">Contribution skyline</title>
  <desc id="desc">{total} GitHub contributions on {active} active days over {WEEKS} weeks, {first.isoformat()} to {through.isoformat()}. Each building represents an active day. Height is proportional to contribution count. Data is a dated snapshot of the publicly visible calendar.</desc>
  <rect x=".5" y=".5" width="{width-1}" height="{height-1}" rx="8" fill="{bg}" stroke="{rule}"/>
  <path d="M28 0H118" stroke="{gold}" stroke-width="3"/>
  <path d="M{chart_x} {baseline}H{chart_x+chart_width}" stroke="{rule}"/>
  {labels}
  {''.join(buildings)}
  {month_labels}
</svg>
'''
    return "\n".join(line.rstrip() for line in svg.splitlines()) + "\n"


def horizon(dark: bool, mobile: bool):
    """Distant ridges sit behind the data, well below the labels."""
    sky = "#0a1930" if dark else "#183852"
    # Match the sun's aspect ratio to the viewport after the background scales.
    radius = 85 if mobile else 46
    return f'''
    <defs>
      <linearGradient id="sky" x2="0" y2="1">
        <stop stop-color="{sky}"/><stop offset=".38" stop-color="#213958"/>
        <stop offset=".67" stop-color="#875e79"/><stop offset=".85" stop-color="#ffab79"/>
      </linearGradient>
      <pattern id="stars" width="189" height="107" patternUnits="userSpaceOnUse">
        <path d="M30 6h2v2h-2zM174 29h2v2h-2zM121 83h3v3h-3zM62 51h1v1h-1zM6 99h2v2H6z" fill="#fcf3db" opacity=".5"/>
      </pattern>
    </defs>
    <path fill="url(#sky)" d="M0 0H1200V400H0Z"/>
    <path fill="url(#stars)" d="M0 114H1200V245H0Z"/>
    <ellipse cx="881" cy="240" rx="{radius}" ry="46" fill="#ffe4a8"/>
    <path fill="#ffc18b" d="M811 246h87v3h-87zM845 240h25v2h-25zM909 229h102v2H909z"/>
    <path fill="#735873" d="M0 205l79 51 43 -21 58 28 99 -45 46 21 22 -9 82 43 95 -35 85 39 106 -63 35 21 15 -4 61 32 64 -9 91 -48 66 43 50 -24 110 50V400H0Z"/>
    <path fill="#414469" d="M0 239l111 26 46 -13 113 32 72 -30 39 12 23 -9 60 19 102 -16 89 19 53 -27 69 15 119 24 109 -42 37 9 48 -29 20 7 90 -36V400H0Z"/>
    <path fill="#223653" d="M0 262l128 21 76 -11 73 25 129 -15 93 22 61 -16 60 10 55 -8 57 4 57 -14 90 21 150 -29 41 4 130 -23V400H0Z"/>
    <path fill="#102137" d="M0 300l80 -11 186 24 101 -12 122 11 54 -9 116 8 92 -5 86 6 155 -11 52 5 156 -19V400H0Z"/>'''


def render(days, first: date, through: date, dark: bool, mobile: bool, theme="mountain"):
    if theme == "classic":
        return render_classic(days, first, through, dark, mobile)
    if theme not in THEMES:
        raise ValueError("Unknown profile theme")
    width, height = (720, 446) if mobile else (1200, 400)
    total = sum(day["count"] for day in days)
    active = sum(day["count"] > 0 for day in days)
    peak = max(day["count"] for day in days)
    baseline = height - 62
    margin = 26 if mobile else 42
    step = (width - 2 * margin) / len(days)
    bar_width = step * .8
    chart_height = baseline - (150 if mobile else 125)
    if theme == "mountain":
        background = f'''<svg width="{width}" height="{height}" viewBox="0 0 1200 400" preserveAspectRatio="none">
      {horizon(dark, mobile)}
    </svg>'''
        palette = ["#516985", "#89c8ee", "#8de0db", "#ff9c79", "#ffda8e"]
        accent, ink, subtitle = "#ffcc90", "#fff8eb", "#e0eaf6"
        window, month = "#152641", "#d1dfec"
    else:
        scene = "background-mobile.svg" if mobile else "background.svg"
        background = (ASSETS / "themes" / theme / scene).read_text(encoding="utf-8").strip()
        window, month = "#f4edda", "#25383b"
        if theme == "mixtape":
            palette = ["#516985", "#123e56", "#077467", "#d94d20", "#b6311d"]
            accent, ink, subtitle = "#c33c1e", "#152428", "#263434"
        else:
            palette = ["#516985", "#305567", "#357977", "#b83016", "#8f2c16"]
            accent, ink, subtitle = "#b9321d", "#152f3e", "#223e4b"
    buildings = []
    months = []
    last_label = -30
    for index, day in enumerate(days):
        parsed = date.fromisoformat(day["date"])
        x = margin + index * step
        count = day["count"]
        bar_height = count / peak * chart_height if peak else 0
        color = palette[day["level"]]
        title = escape(f"{day['date']}: {count} GitHub contributions")
        # Don't crowd the first label or clip a month starting on the last day.
        if (index == 0 or parsed.day == 1) and index - last_label >= 14:
            label_x = min(x, width - margin - 36)
            months.append(f'<text x="{label_x:.1f}" y="{baseline+39}">{parsed:%b}</text>')
            last_label = index
        top = baseline - bar_height
        windows = ""
        if bar_height > 9:
            center = x + bar_width / 2
            windows = (f'<path d="M{center:.2f} {top+4:.2f}V{baseline}" stroke="{window}" '
                       f'stroke-width="{bar_width*.52:.2f}" stroke-dasharray="3 4" opacity=".63"/>')
        buildings.append(
            f'<g><title>{title}</title>'
            f'<rect x="{x:.2f}" y="{top:.2f}" width="{bar_width:.2f}" '
            f'height="{bar_height if count else 2:.2f}" fill="{color}" '
            f'data-date="{day["date"]}" data-count="{count}"/>{windows}</g>'
        )

    labels = []
    for i, (value, label) in enumerate([
        (total, "Contributions"), (active, "Active days"), (peak, "Most in a day")
    ]):
        x = margin + i * (width - margin) // 3
        color = accent if i == 0 else ink
        labels.append(
            f'<text x="{x}" y="72" fill="{color}" font-size="{50 if mobile else 54}" '
            f'font-weight="700" letter-spacing="-1">{value:,}</text>'
            f'<text x="{x}" y="107" fill="{subtitle}" font-size="{24 if mobile else 22}">{label}</text>'
        )

    svg = f'''<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}" role="img" aria-labelledby="title desc" data-total="{total}" data-active-days="{active}" data-days="{len(days)}">
  <title id="title">Contribution skyline</title>
  <desc id="desc">{total} GitHub contributions on {active} active days over {WEEKS} weeks, {first.isoformat()} to {through.isoformat()}. Each building represents an active day. Height is proportional to contribution count. Data is a dated snapshot of the publicly visible calendar.</desc>
  <clipPath id="frame"><rect width="{width}" height="{height}" rx="14"/></clipPath>
  <g clip-path="url(#frame)">
    {background}
    <g font-family="Segoe UI,Arial,sans-serif">{"".join(labels)}</g>
    <path d="M{margin} {baseline}H{width-margin}" stroke="#7993ad"/>
    {"".join(buildings)}
    <g font-family="Consolas,monospace" font-size="{22 if mobile else 19}" fill="{month}">{"".join(months)}</g>
  </g>
</svg>
'''
    return "\n".join(line.rstrip() for line in svg.splitlines()) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--through", type=date.fromisoformat, required=True, help="Last GitHub calendar date (YYYY-MM-DD, UTC)")
    parser.add_argument("--html-file", type=Path, help="Use a saved anonymous public calendar response")
    parser.add_argument("--from-cache", action="store_true", help="Regenerate artwork from the saved JSON, without network requests")
    args = parser.parse_args()
    if args.from_cache and args.html_file:
        parser.error("--from-cache and --html-file cannot be combined")
    if args.from_cache:
        data = json.loads((OUTPUT / "calendar.json").read_text(encoding="utf-8"))
        if data["through"] != args.through.isoformat():
            parser.error("The requested date does not match the saved snapshot")
        first = date.fromisoformat(data["from"])
        days = data["days"]
    else:
        first, days, sources = collect_days(args.through, args.html_file)
        data = {
            "account": ACCOUNT, "from": first.isoformat(), "through": args.through.isoformat(),
            "weeks": WEEKS, "calendarTimezone": "UTC", "source": "Anonymous public GitHub contribution calendar",
            "sourceUrls": sources, "fetchedAtUtc": datetime.now(timezone.utc).isoformat(),
            "days": days,
        }
    validate_days(days, first, args.through)
    previous_file = OUTPUT / "calendar.json"
    if not args.from_cache and previous_file.exists():
        try:
            previous = json.loads(previous_file.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            previous = {}
        data = keep_fetch_time_if_unchanged(data, previous)
    readme = ROOT / "README.md"
    content = readme.read_text(encoding="utf-8")
    caption = f'A 24-week snapshot of my <a href="https://github.com/{ACCOUNT}?tab=overview">public GitHub calendar</a>, through {args.through:%B} {args.through.day}, {args.through.year}. Updated daily.'
    content, count = re.subn(r'A 24-week snapshot of my <a href="https://github.com/[^"]+">public GitHub calendar</a>, (?:refreshed|through) [^<]+',caption,content)
    if count != 1:
        raise ValueError("Could not update the README snapshot caption")
    theme = theme_for_day(args.through + timedelta(days=1))
    content = themed_readme(content, theme)
    artwork = {
        f"skyline{suffix}.svg": render(days, first, args.through, dark, mobile, theme)
        for suffix, dark, mobile in [("",True,False),("-light",False,False),("-mobile",True,True),("-mobile-light",False,True)]
    }
    for svg in artwork.values():
        ET.fromstring(svg)
    print(f"Profile theme: {theme}")
    OUTPUT.mkdir(parents=True, exist_ok=True)
    (OUTPUT / "calendar.json").write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    for name, svg in artwork.items():
        (OUTPUT / name).write_text(svg, encoding="utf-8")
    readme.write_text(content,encoding="utf-8")
    print(json.dumps({"days":len(days),"contributions":sum(day["count"] for day in days),"activeDays":sum(day["count"]>0 for day in days),"from":first.isoformat(),"through":args.through.isoformat(),"svgVariants":4},indent=2))


if __name__ == "__main__":
    main()
