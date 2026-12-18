#!/usr/bin/env python3
"""
Updates the longest-streak SVG badge and README stats block for a GitHub profile.

Live mode (used by the GitHub Action): reads GITHUB_TOKEN + GH_USERNAME env
vars, pulls the 365-day contribution calendar from the GitHub GraphQL API,
generates assets/badges/streak.svg matching assets/badges/gemini.svg, and
rewrites the section of README.md between STATS:START / STATS:END markers.

Offline/preview mode:
    python3 generate_card.py --preview
"""
import argparse
from datetime import datetime, time, timedelta, timezone
import json
import os
from pathlib import Path
import sys
import urllib.request

API_ROOT = "https://api.github.com"
START_MARKER = "<!-- STATS:START -->"
END_MARKER = "<!-- STATS:END -->"
DEFAULT_BADGE_PATH = "assets/badges/streak.svg"


def _graphql(query, variables, token):
    body = json.dumps({"query": query, "variables": variables}).encode("utf-8")
    req = urllib.request.Request(
        API_ROOT + "/graphql",
        data=body,
        headers={
            "Authorization": "Bearer " + token,
            "Content-Type": "application/json",
            "User-Agent": "profile-dashboard-script",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        return json.loads(resp.read().decode("utf-8"))


def longest_streak(days):
    """days: list of {'date': 'YYYY-MM-DD', 'contributionCount': int}, chronological."""
    longest = 0
    running = 0
    for d in days:
        if d["contributionCount"] > 0:
            running += 1
            longest = max(longest, running)
        else:
            running = 0
    return longest


def fetch_live_stats(username, token, now=None):
    now = now or datetime.now(timezone.utc)
    now = now.astimezone(timezone.utc)
    first_day = now.date() - timedelta(days=364)
    start = datetime.combine(first_day, time.min, tzinfo=timezone.utc)

    query = """
    query($login: String!, $from: DateTime!, $to: DateTime!) {
      user(login: $login) {
        contributionsCollection(from: $from, to: $to) {
          contributionCalendar {
            weeks { contributionDays { date contributionCount } }
          }
        }
      }
    }
    """
    variables = {
        "login": username,
        "from": start.isoformat().replace("+00:00", "Z"),
        "to": now.isoformat().replace("+00:00", "Z"),
    }
    gql = _graphql(query, variables, token)
    if gql.get("errors"):
        raise ValueError("GitHub GraphQL returned errors; existing stats were not changed.")
    try:
        weeks = gql["data"]["user"]["contributionsCollection"]["contributionCalendar"]["weeks"]
        days = [d for w in weeks for d in w["contributionDays"]]
    except (KeyError, TypeError) as exc:
        raise ValueError("GitHub returned an incomplete contribution calendar.") from exc
    days = sorted(
        (d for d in days if first_day.isoformat() <= d["date"] <= now.date().isoformat()),
        key=lambda d: d["date"],
    )
    expected_dates = [(first_day + timedelta(days=i)).isoformat() for i in range(365)]
    if [d["date"] for d in days] != expected_dates:
        raise ValueError("GitHub did not return the complete 365-day contribution window.")
    streak = longest_streak(days) if days else 0

    return {
        "LONGEST_STREAK": streak,
    }


def sample_stats():
    return {
        "LONGEST_STREAK": 18,
    }


def render_streak_svg(streak_days):
    days = int(streak_days)
    if days < 0:
        raise ValueError("Longest streak must be non-negative.")
    value = f"{days}d"
    value_width = max(34, len(value) * 8 + 18)
    label_width = 104
    total_width = label_width + 1 + value_width
    value_x = label_width + 1 + value_width / 2

    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{total_width}" height="32" '
        f'viewBox="0 0 {total_width} 32" role="img" aria-label="longest streak: {value}">\n'
        f"  <title>longest streak (365d): {value}</title>\n"
        f'  <rect x="0" y="0" width="{total_width}" height="32" rx="0" fill="#111318"/>\n'
        f'  <rect x="{label_width}" y="8" width="1" height="16" fill="#2A2F3A"/>\n'
        f'  <g font-family="-apple-system, BlinkMacSystemFont, \'Segoe UI\', Helvetica, Arial, sans-serif" '
        f'text-anchor="middle">\n'
        f'    <text x="{label_width / 2:g}" y="16" dy="0.35em" font-size="11.5" font-weight="500" '
        f'letter-spacing="0.02em" fill="#9AA3B2">longest streak</text>\n'
        f'    <text x="{value_x:g}" y="16" dy="0.35em" font-size="12.5" font-weight="700" '
        f'fill="#F4F6FA">{value}</text>\n'
        f"  </g>\n"
        f"</svg>\n"
    )


def write_streak_badge(badge_path, stats):
    path = Path(badge_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(render_streak_svg(stats["LONGEST_STREAK"]), encoding="utf-8", newline="\n")
    print("updated " + str(path))


def build_badges_line(stats, badge_href="./assets/badges/streak.svg"):
    value = f'{int(stats["LONGEST_STREAK"])}d'
    img = (
        f'  <img src="{badge_href}" alt="longest streak: {value}" '
        f'title="longest streak (365d): {value}" height="32">'
    )
    return START_MARKER + "\n" + img + "\n" + END_MARKER


def update_readme(readme_path, stats, badge_href="./assets/badges/streak.svg"):
    with open(readme_path, "r", encoding="utf-8") as f:
        content = f.read()

    if content.count(START_MARKER) != 1 or content.count(END_MARKER) != 1:
        raise ValueError("README must contain exactly one pair of STATS markers.")
    start_pos = content.index(START_MARKER)
    end_pos = content.index(END_MARKER)
    if end_pos < start_pos:
        raise ValueError("STATS markers are in the wrong order.")

    before = content[:start_pos]
    after = content[end_pos + len(END_MARKER):]
    new_content = before + build_badges_line(stats, badge_href=badge_href) + after

    with open(readme_path, "w", encoding="utf-8", newline="\n") as f:
        f.write(new_content)
    print("updated " + str(readme_path))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--preview", action="store_true", help="skip network calls, use sample data")
    parser.add_argument("--readme", default="README.md")
    parser.add_argument("--badge", default=DEFAULT_BADGE_PATH)
    args = parser.parse_args()

    username = os.environ.get("GH_USERNAME", "d1d2dopamine")

    if args.preview:
        stats = sample_stats()
    else:
        token = os.environ.get("GITHUB_TOKEN")
        if not token:
            print("GITHUB_TOKEN is not set; use --preview for a local dry run.", file=sys.stderr)
            return 1
        stats = fetch_live_stats(username, token)

    write_streak_badge(args.badge, stats)
    update_readme(args.readme, stats)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
