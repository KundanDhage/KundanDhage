#!/usr/bin/env python3
"""Generate an OSS contribution dashboard README from live GitHub PR data."""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

USERNAME = os.environ.get("PROFILE_USERNAME", "KundanDhage")
DISPLAY_NAME = os.environ.get("PROFILE_DISPLAY_NAME", "Kundan Dhage")
TOKEN = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
API = "https://api.github.com"
OUT = Path(os.environ.get("README_PATH", "README.md"))

ORG_LABELS = {
    "openshift": "OpenShift",
    "buildbot": "Buildbot",
    "deepset-ai": "deepset-ai",
    "OneBusAway": "OneBusAway",
    "firstcontributions": "firstcontributions",
    "google": "Google",
    "huggingface": "Hugging Face",
    "helm": "Helm",
    "coredns": "CoreDNS",
    "fluxcd": "Flux CD",
    "pydantic": "Pydantic",
    "kubevirt": "KubeVirt",
}


def gh_get(path: str, params: dict | None = None) -> dict | list:
    url = f"{API}{path}"
    if params:
        url += "?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(
        url,
        headers={
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            **({"Authorization": f"Bearer {TOKEN}"} if TOKEN else {}),
            "User-Agent": f"{USERNAME}-profile-readme",
        },
    )
    with urllib.request.urlopen(req, timeout=60) as resp:
        return json.load(resp)


def search_prs(query: str, per_page: int = 100) -> list[dict]:
    items: list[dict] = []
    page = 1
    while True:
        data = gh_get(
            "/search/issues",
            {
                "q": query,
                "per_page": str(per_page),
                "page": str(page),
                "sort": "updated",
                "order": "desc",
            },
        )
        batch = data.get("items", [])
        items.extend(batch)
        if len(batch) < per_page or page >= 10:
            break
        page += 1
    return items


def is_upstream(item: dict) -> bool:
    repo = item.get("repository_url", "")
    # https://api.github.com/repos/owner/name
    parts = repo.rstrip("/").split("/")
    if len(parts) < 2:
        return False
    owner = parts[-2]
    return owner.lower() != USERNAME.lower()


def repo_full_name(item: dict) -> str:
    repo = item.get("repository_url", "").rstrip("/")
    parts = repo.split("/")
    return f"{parts[-2]}/{parts[-1]}"


def org_of(full_name: str) -> str:
    owner = full_name.split("/")[0]
    return ORG_LABELS.get(owner, owner)


def esc(text: str) -> str:
    return text.replace("|", "\\|").replace("\n", " ").strip()


def build_readme(merged: list[dict], open_prs: list[dict]) -> str:
    merged_repos = Counter(repo_full_name(p) for p in merged)
    open_repos = {repo_full_name(p) for p in open_prs}
    touched = sorted(set(merged_repos) | open_repos)

    # Sort projects by merged count desc, then name
    project_rows = sorted(merged_repos.items(), key=lambda x: (-x[1], x[0].lower()))

    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")

    lines = [
        f"# {DISPLAY_NAME}",
        "",
        "Open source contributions: **OpenShift**, cloud-native, and AI tooling.",
        "",
        "---",
        "",
        "## Snapshot",
        "",
        "| | Count |",
        "| --- | ---: |",
        f"| Merged PRs (upstream) | **{len(merged)}** |",
        f"| Open PRs in progress | **{len(open_prs)}** |",
        f"| Upstream projects touched | **{len(touched)}** |",
        "",
        "---",
        "",
        "## Where I’ve contributed",
        "",
    ]

    if project_rows:
        lines += [
            "Merged pull requests landed in these projects:",
            "",
            "| Project | Org | Merged PRs |",
            "| --- | --- | ---: |",
        ]
        for full, count in project_rows:
            name = full.split("/")[1]
            lines.append(
                f"| [{name}](https://github.com/{full}) | {org_of(full)} | {count} |"
            )
    else:
        lines.append("_No merged upstream PRs found yet._")

    # PR detail lists are collapsed; section headings stay visible
    lines += [
        "",
        "---",
        "",
        "## PRs in progress",
        "",
    ]

    if open_prs:
        lines += [
            "<details>",
            f"<summary>Click to expand ({len(open_prs)})</summary>",
            "",
            "| PR | Where |",
            "| --- | --- |",
        ]
        for p in open_prs:
            full = repo_full_name(p)
            title = esc(p.get("title") or f"#{p.get('number')}")
            url = p.get("html_url", "")
            lines.append(f"| [{title}]({url}) | `{full}` |")
        lines += ["", "</details>", ""]
    else:
        lines.append("_No open upstream PRs right now._")
        lines.append("")

    lines += [
        "## Merged PRs",
        "",
    ]

    if merged:
        lines += [
            "<details>",
            f"<summary>Click to expand ({len(merged)})</summary>",
            "",
            "| PR | Project |",
            "| --- | --- |",
        ]
        for p in merged:
            full = repo_full_name(p)
            title = esc(p.get("title") or f"#{p.get('number')}")
            url = p.get("html_url", "")
            lines.append(f"| [{title}]({url}) | `{full}` |")
        lines += ["", "</details>", ""]
    else:
        lines.append("_No merged upstream PRs found yet._")
        lines.append("")

    lines += [
        f"<sub>Counts exclude PRs on personal forks. Last updated: {now}.</sub>",
        "",
    ]
    return "\n".join(lines)


def main() -> None:
    merged_raw = search_prs(f"author:{USERNAME} is:pr is:merged")
    open_raw = search_prs(f"author:{USERNAME} is:pr is:open")

    merged = [p for p in merged_raw if is_upstream(p)]
    open_prs = [p for p in open_raw if is_upstream(p)]

    # Newest first for open; merged already sorted by updated
    readme = build_readme(merged, open_prs)
    OUT.write_text(readme, encoding="utf-8")
    print(f"Wrote {OUT} — merged={len(merged)} open={len(open_prs)}")


if __name__ == "__main__":
    try:
        main()
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", errors="replace")
        raise SystemExit(f"GitHub API error {e.code}: {body}") from e
