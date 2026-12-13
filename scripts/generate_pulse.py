from __future__ import annotations

import argparse
from collections import Counter
from dataclasses import dataclass
import html
import json
import os
from pathlib import Path
from typing import Sequence
import urllib.request


@dataclass(frozen=True)
class PulseMetrics:
    username: str
    public_repos: int
    contributions_12m: int
    since_year: int
    languages: tuple[tuple[str, int], ...]


THEMES = {
    "dark": {
        "bg": "#11151b",
        "border": "#262d36",
        "divider": "#21262d",
        "fg": "#f3f1ec",
        "muted": "#8b949e",
        "accent": "#d97706",
        "track": "#161b22",
        "segments": ("#d97706", "#64748b", "#94a3b8", "#475569", "#cbd5e1"),
    },
    "light": {
        "bg": "#faf8f5",
        "border": "#e2dcd1",
        "divider": "#e8e4dc",
        "fg": "#18181b",
        "muted": "#59636e",
        "accent": "#b45309",
        "track": "#efeae2",
        "segments": ("#b45309", "#64748b", "#94a3b8", "#475569", "#a1a1aa"),
    },
}


GRAPHQL_QUERY = """
query($login: String!) {
  user(login: $login) {
    createdAt
    repositories(first: 100, privacy: PUBLIC, ownerAffiliations: OWNER, isFork: false) {
      totalCount
      nodes {
        primaryLanguage {
          name
        }
      }
    }
    contributionsCollection {
      contributionCalendar {
        totalContributions
      }
    }
  }
}
""".strip()


def fetch_metrics(username: str, token: str) -> PulseMetrics:
    payload = json.dumps({"query": GRAPHQL_QUERY, "variables": {"login": username}}).encode("utf-8")
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=payload,
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "User-Agent": f"{username}-profile-pulse",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        data = json.loads(resp.read().decode("utf-8"))

    if "errors" in data:
        raise RuntimeError(f"GitHub GraphQL error: {data['errors']}")

    user = data["data"]["user"]
    counts: Counter[str] = Counter()
    for node in user["repositories"]["nodes"]:
        lang = (node.get("primaryLanguage") or {}).get("name")
        if lang:
            counts[lang] += 1

    top_langs = tuple(counts.most_common(5))
    return PulseMetrics(
        username=username,
        public_repos=int(user["repositories"]["totalCount"]),
        contributions_12m=int(user["contributionsCollection"]["contributionCalendar"]["totalContributions"]),
        since_year=int(user["createdAt"][:4]),
        languages=top_langs,
    )


def load_snapshot(path: Path) -> PulseMetrics:
    raw = json.loads(path.read_text(encoding="utf-8"))
    langs = tuple((str(name), int(count)) for name, count in raw.get("languages", []))
    return PulseMetrics(
        username=str(raw["username"]),
        public_repos=int(raw["public_repos"]),
        contributions_12m=int(raw["contributions_12m"]),
        since_year=int(raw["since_year"]),
        languages=langs,
    )


def compute_segment_widths(counts: Sequence[int], total_width: float) -> list[float]:
    total = sum(counts)
    if total <= 0 or not counts:
        return []
    widths = [round((c / total) * total_width, 2) for c in counts]
    # Keep the filled bar exact to total_width so the rounded clip has no trailing gap.
    diff = round(total_width - sum(widths), 2)
    widths[-1] = round(widths[-1] + diff, 2)
    return widths


def render_pulse_svg(metrics: PulseMetrics, mode: str) -> str:
    if mode not in THEMES:
        raise ValueError(f"Unsupported theme mode: {mode}")

    t = THEMES[mode]
    bar_x = 36
    bar_y = 128
    bar_w = 788
    bar_h = 8
    clip_id = f"lang-bar-{mode}"

    widths = compute_segment_widths([c for _, c in metrics.languages], bar_w)
    bar_rects: list[str] = []
    cursor_x = float(bar_x)
    for idx, ((name, _), seg_w) in enumerate(zip(metrics.languages, widths)):
        color = t["segments"][idx % len(t["segments"])]
        bar_rects.append(
            f'    <rect x="{cursor_x:.2f}" y="{bar_y}" width="{seg_w:.2f}" height="{bar_h}" fill="{color}"><title>{html.escape(name)}</title></rect>'
        )
        cursor_x += seg_w

    legend_items: list[str] = []
    legend_x = 36
    for idx, (name, _) in enumerate(metrics.languages):
        color = t["segments"][idx % len(t["segments"])]
        safe_name = html.escape(name)
        legend_items.append(
            f'  <circle cx="{legend_x + 4}" cy="156" r="4" fill="{color}" />'
        )
        legend_items.append(
            f'  <text x="{legend_x + 14}" y="160" fill="{t["muted"]}" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" font-size="12">{safe_name}</text>'
        )
        legend_x += max(96, len(name) * 8 + 34)

    if not legend_items:
        legend_items.append(
            f'  <text x="36" y="160" fill="{t["muted"]}" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" font-size="12">No public language data yet</text>'
        )

    aria = html.escape(
        f"{metrics.username} GitHub pulse: {metrics.public_repos} public repositories, "
        f"{metrics.contributions_12m} contributions in the last 12 months, on GitHub since {metrics.since_year}"
    )

    bar_markup = "\n".join(bar_rects)
    legend_markup = "\n".join(legend_items)

    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 860 184" width="860" height="184" role="img" aria-label="{aria}">
  <defs>
    <clipPath id="{clip_id}">
      <rect x="{bar_x}" y="{bar_y}" width="{bar_w}" height="{bar_h}" rx="4" />
    </clipPath>
  </defs>

  <rect x="0.5" y="0.5" width="859" height="183" rx="10" fill="{t['bg']}" stroke="{t['border']}" />

  <text x="36" y="40" fill="{t['muted']}" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" font-size="12">Public repositories</text>
  <text x="36" y="72" fill="{t['fg']}" font-family="system-ui, -apple-system, Segoe UI, Helvetica, Arial, sans-serif" font-size="28" font-weight="700">{metrics.public_repos}</text>

  <text x="316" y="40" fill="{t['muted']}" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" font-size="12">Contributions (12m)</text>
  <text x="316" y="72" fill="{t['accent']}" font-family="system-ui, -apple-system, Segoe UI, Helvetica, Arial, sans-serif" font-size="28" font-weight="700">{metrics.contributions_12m}</text>

  <text x="596" y="40" fill="{t['muted']}" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" font-size="12">On GitHub since</text>
  <text x="596" y="72" fill="{t['fg']}" font-family="system-ui, -apple-system, Segoe UI, Helvetica, Arial, sans-serif" font-size="28" font-weight="700">{metrics.since_year}</text>

  <line x1="36" y1="92" x2="824" y2="92" stroke="{t['divider']}" stroke-width="1" />

  <text x="36" y="114" fill="{t['muted']}" font-family="system-ui, -apple-system, Segoe UI, Helvetica, Arial, sans-serif" font-size="12">Public repo languages (private .NET work excluded)</text>

  <rect x="{bar_x}" y="{bar_y}" width="{bar_w}" height="{bar_h}" rx="4" fill="{t['track']}" />
  <g clip-path="url(#{clip_id})">
{bar_markup}
  </g>

{legend_markup}
</svg>
"""


def write_pulse_assets(metrics: PulseMetrics, output_dir: Path) -> tuple[Path, Path]:
    output_dir.mkdir(parents=True, exist_ok=True)
    dark_path = output_dir / "pulse-dark.svg"
    light_path = output_dir / "pulse-light.svg"
    dark_path.write_text(render_pulse_svg(metrics, "dark"), encoding="utf-8")
    light_path.write_text(render_pulse_svg(metrics, "light"), encoding="utf-8")
    return dark_path, light_path


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate dark and light GitHub Pulse SVG cards.")
    parser.add_argument("--username", default="GedeOke", help="GitHub username to query.")
    parser.add_argument("--output-dir", default="assets", help="Directory to write SVG files.")
    parser.add_argument("--snapshot", help="Optional JSON snapshot file for offline generation.")
    args = parser.parse_args()

    if args.snapshot:
        metrics = load_snapshot(Path(args.snapshot))
    else:
        token = os.environ.get("GITHUB_TOKEN")
        if not token:
            raise SystemExit("GITHUB_TOKEN environment variable is required when --snapshot is not provided.")
        metrics = fetch_metrics(args.username, token)

    write_pulse_assets(metrics, Path(args.output_dir))


if __name__ == "__main__":
    main()
