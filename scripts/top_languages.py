#!/usr/bin/env python3
"""Build the profile language card from every owned repo and every branch.

The default branch uses GitHub's own language totals. Files that exist only on
other branches are added once, by unique blob, so a feature branch is included
without counting the same file again for every branch.
"""

import json
import os
import subprocess
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "top-langs.svg"
MAX_BLOB = 512 * 1024

SKIP_DIRS = {
    "node_modules",
    "vendor",
    "dist",
    "build",
    ".next",
    "out",
    "coverage",
    ".dart_tool",
    "pods",
    "third_party",
    "__pycache__",
    "venv",
    ".venv",
    "target",
    "generated",
    ".gradle",
    ".turbo",
    "site-packages",
}

LOCKFILES = {
    "package-lock.json",
    "yarn.lock",
    "pnpm-lock.yaml",
    "composer.lock",
    "cargo.lock",
    "pubspec.lock",
    "go.sum",
    "gemfile.lock",
    "poetry.lock",
    "packages.lock.json",
}

EXT_LANG = {
    ".php": "PHP",
    ".vue": "Vue",
    ".js": "JavaScript",
    ".mjs": "JavaScript",
    ".cjs": "JavaScript",
    ".jsx": "JavaScript",
    ".ts": "TypeScript",
    ".tsx": "TypeScript",
    ".mts": "TypeScript",
    ".cts": "TypeScript",
    ".dart": "Dart",
    ".rs": "Rust",
    ".css": "CSS",
    ".scss": "SCSS",
    ".sass": "Sass",
    ".less": "Less",
    ".py": "Python",
    ".pyw": "Python",
    ".go": "Go",
    ".rb": "Ruby",
    ".java": "Java",
    ".kt": "Kotlin",
    ".kts": "Kotlin",
    ".swift": "Swift",
    ".c": "C",
    ".h": "C",
    ".cpp": "C++",
    ".cc": "C++",
    ".cxx": "C++",
    ".hpp": "C++",
    ".hh": "C++",
    ".cs": "C#",
    ".svelte": "Svelte",
    ".astro": "Astro",
    ".html": "HTML",
    ".htm": "HTML",
    ".sql": "SQL",
    ".sh": "Shell",
    ".bash": "Shell",
    ".zsh": "Shell",
    ".lua": "Lua",
    ".zig": "Zig",
    ".ex": "Elixir",
    ".exs": "Elixir",
    ".rsx": "Rust",
    ".graphql": "GraphQL",
    ".gql": "GraphQL",
    ".sol": "Solidity",
    ".tf": "HCL",
    ".yml": "YAML",
    ".yaml": "YAML",
    ".json": "JSON",
    ".toml": "TOML",
    ".xml": "XML",
    ".md": "Markdown",
    ".mdx": "MDX",
}

COLORS = {
    "Vue": "#41b883",
    "JavaScript": "#f1e05a",
    "TypeScript": "#3178c6",
    "PHP": "#4F5D95",
    "Dart": "#00B4AB",
    "Rust": "#dea584",
    "CSS": "#563d7c",
    "SCSS": "#c6538c",
    "Sass": "#a53b70",
    "Less": "#1d365d",
    "Python": "#3572A5",
    "Go": "#00ADD8",
    "HTML": "#e34c26",
    "Svelte": "#ff3e00",
    "Astro": "#ff5a03",
    "Java": "#b07219",
    "Kotlin": "#A97BFF",
    "Swift": "#F05138",
    "C": "#555555",
    "C++": "#f34b7d",
    "C#": "#178600",
    "Ruby": "#701516",
    "Shell": "#89e051",
    "JSON": "#292929",
    "YAML": "#cb171e",
    "Markdown": "#083fa1",
    "MDX": "#fcb32c",
    "SQL": "#e38c00",
    "Lua": "#000080",
    "Zig": "#ec915c",
    "Elixir": "#6e4a7e",
    "GraphQL": "#e10098",
    "HCL": "#844FBA",
    "Solidity": "#AA6746",
    "TOML": "#9c4221",
    "XML": "#0060ac",
    "Blade": "#f7523f",
    "Dockerfile": "#384d54",
    "Other": "#6e7681",
}


def token():
    for key in ("GH_TOKEN", "GITHUB_TOKEN"):
        value = os.environ.get(key)
        if value:
            return value
    return subprocess.check_output(["gh", "auth", "token"], text=True).strip()


TOKEN = token()


def api(path):
    url = "https://api.github.com" + path
    request = urllib.request.Request(
        url,
        headers={
            "Authorization": f"Bearer {TOKEN}",
            "Accept": "application/vnd.github+json",
            "User-Agent": "top-languages",
            "X-GitHub-Api-Version": "2022-11-28",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            return json.load(response)
    except urllib.error.HTTPError as error:
        if error.code in (404, 409, 451):
            return None
        raise SystemExit(f"GitHub API {error.code} for {path}") from error


def owned_repos():
    repos = []
    page = 1
    while True:
        batch = api(
            f"/user/repos?per_page=100&page={page}&affiliation=owner&visibility=all"
        )
        if not batch:
            break
        repos.extend(batch)
        if len(batch) < 100:
            break
        page += 1
    return [repo for repo in repos if not repo.get("fork")]


def languages(owner, repo):
    data = api(f"/repos/{owner}/{repo}/languages")
    return data or {}


def branches(owner, repo):
    names = []
    page = 1
    while True:
        batch = api(f"/repos/{owner}/{repo}/branches?per_page=100&page={page}")
        if not batch:
            break
        names.extend(item["name"] for item in batch)
        if len(batch) < 100:
            break
        page += 1
    return names


def blobs(owner, repo, ref):
    quoted = urllib.parse.quote(ref, safe="")
    data = api(f"/repos/{owner}/{repo}/git/trees/{quoted}?recursive=1")
    if data is None:
        return []
    if not data.get("truncated"):
        return [item for item in data.get("tree", []) if item.get("type") == "blob"]

    found = []

    def walk(sha):
        tree = api(f"/repos/{owner}/{repo}/git/trees/{sha}")
        if not tree:
            return
        for item in tree.get("tree", []):
            if item.get("type") == "blob":
                found.append(item)
            elif item.get("type") == "tree":
                walk(item["sha"])

    walk(data["sha"])
    return found


def ignored(path):
    parts = {part.lower() for part in path.split("/")}
    if parts & SKIP_DIRS:
        return True
    name = path.rsplit("/", 1)[-1].lower()
    if name in LOCKFILES or name.endswith(".min.js") or name.endswith(".min.css"):
        return True
    if name.endswith(".d.ts"):
        return True
    return False


def language_of(path):
    name = path.rsplit("/", 1)[-1]
    lower = name.lower()
    if lower == "dockerfile" or lower.startswith("dockerfile."):
        return "Dockerfile"
    if lower.endswith(".blade.php"):
        return "PHP"
    suffix = Path(lower).suffix
    return EXT_LANG.get(suffix)


def extra_bytes(owner, repo, default_branch, branch_names):
    others = [name for name in branch_names if name != default_branch]
    if not others:
        return {}, 0
    seen = set()
    for item in blobs(owner, repo, default_branch):
        sha = item.get("sha")
        if sha:
            seen.add(sha)
    totals = {}
    added = 0
    for branch in others:
        for item in blobs(owner, repo, branch):
            sha = item.get("sha")
            if not sha or sha in seen:
                continue
            seen.add(sha)
            size = item.get("size") or 0
            if size <= 0 or size > MAX_BLOB:
                continue
            path = item.get("path") or ""
            if ignored(path):
                continue
            lang = language_of(path)
            if not lang:
                continue
            totals[lang] = totals.get(lang, 0) + size
            added += size
    return totals, added


def collect():
    totals = {}
    default_bytes = 0
    branch_bytes = 0
    private = 0
    public = 0
    branch_count = 0
    for repo in owned_repos():
        owner = repo["owner"]["login"]
        name = repo["name"]
        if repo.get("private"):
            private += 1
        else:
            public += 1
        for lang, size in languages(owner, name).items():
            totals[lang] = totals.get(lang, 0) + size
            default_bytes += size
        names = branches(owner, name)
        branch_count += len(names)
        extra, added = extra_bytes(owner, name, repo.get("default_branch") or "main", names)
        branch_bytes += added
        for lang, size in extra.items():
            totals[lang] = totals.get(lang, 0) + size
    return {
        "totals": totals,
        "default_bytes": default_bytes,
        "branch_bytes": branch_bytes,
        "private": private,
        "public": public,
        "branches": branch_count,
    }


def slices(totals):
    ranked = sorted(totals.items(), key=lambda item: item[1], reverse=True)
    total = sum(size for _, size in ranked)
    if total == 0:
        return [], 0
    shown = list(ranked[:8])
    rest = sum(size for _, size in ranked[8:])
    if rest:
        shown.append(("Other", rest))
    return shown, total


def esc(text):
    return (
        text.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


def render_clean(shown, total):
    width = 348
    pad = 16
    row_h = 24
    rows = (len(shown) + 1) // 2
    height = 78 + rows * row_h
    bar_w = width - pad * 2
    bar_y = 48
    body = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}" role="img" aria-label="Most Used Languages">',
        '<rect width="100%" height="100%" fill="#0d1117"/>',
        f'<text x="{pad}" y="28" fill="#4379E5" font-family="Segoe UI, Helvetica, Arial, sans-serif" font-size="18" font-weight="600">Most Used Languages</text>',
        f'<defs><clipPath id="bar"><rect x="{pad}" y="{bar_y}" width="{bar_w}" height="8" rx="4"/></clipPath></defs>',
        '<g clip-path="url(#bar)">',
    ]
    x = pad
    for lang, size in shown:
        segment = bar_w * (size / total)
        color = COLORS.get(lang, "#8b949e")
        body.append(
            f'<rect x="{x:.2f}" y="{bar_y}" width="{segment:.2f}" height="8" fill="{color}"/>'
        )
        x += segment
    body.append("</g>")
    midpoint = (len(shown) + 1) // 2
    left = shown[:midpoint]
    right = shown[midpoint:]
    font = "Segoe UI, Helvetica, Arial, sans-serif"

    def column(items, x0, y0):
        for index, (lang, size) in enumerate(items):
            y = y0 + index * row_h
            pct = f"{(size / total) * 100:.2f}".replace(".", ",") + "%"
            color = COLORS.get(lang, "#8b949e")
            body.append(f'<circle cx="{x0 + 5}" cy="{y - 4}" r="5" fill="{color}"/>')
            body.append(
                f'<text x="{x0 + 18}" y="{y}" fill="#c9d1d9" font-family="{font}" font-size="13">{esc(lang)} {pct}</text>'
            )

    column(left, pad, 86)
    column(right, 188, 86)
    body.append("</svg>")
    return "\n".join(body) + "\n", 348, height


def main():
    stats = collect()
    shown, total = slices(stats["totals"])
    if total == 0:
        raise SystemExit("No language data found.")
    svg, _, _ = render_clean(shown, total)
    OUT.write_text(svg)
    summary = {
        "repos": stats["public"] + stats["private"],
        "public": stats["public"],
        "private": stats["private"],
        "branches": stats["branches"],
        "default_bytes": stats["default_bytes"],
        "other_branch_bytes": stats["branch_bytes"],
        "languages": [
            {
                "name": lang,
                "percent": round(size / total * 100, 2),
            }
            for lang, size in sorted(stats["totals"].items(), key=lambda item: item[1], reverse=True)
        ],
    }
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
