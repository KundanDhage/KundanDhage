#!/usr/bin/env python3
"""Generate an OSS contribution dashboard README from live GitHub data."""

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


def gh_request(url: str, method: str = "GET", body: dict | None = None):
    data = None if body is None else json.dumps(body).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=data,
        method=method,
        headers={
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "Content-Type": "application/json",
            **({"Authorization": f"Bearer {TOKEN}"} if TOKEN else {}),
            "User-Agent": f"{USERNAME}-profile-readme",
        },
    )
    with urllib.request.urlopen(req, timeout=60) as resp:
        return json.load(resp)


def gh_get(path: str, params: dict | None = None):
    url = f"{API}{path}"
    if params:
        url += "?" + urllib.parse.urlencode(params)
    return gh_request(url)


def gh_graphql(query: str, variables: dict | None = None) -> dict:
    payload: dict = {"query": query}
    if variables:
        payload["variables"] = variables
    data = gh_request(f"{API}/graphql", method="POST", body=payload)
    if data.get("errors"):
        raise RuntimeError(json.dumps(data["errors"]))
    return data["data"]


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


def fetch_forks() -> list[dict]:
    query = """
    query($login: String!, $cursor: String) {
      user(login: $login) {
        repositories(
          first: 100
          after: $cursor
          isFork: true
          ownerAffiliations: OWNER
          orderBy: { field: NAME, direction: ASC }
        ) {
          pageInfo { hasNextPage endCursor }
          nodes {
            name
            url
            description
            parent { nameWithOwner url }
            defaultBranchRef { name }
            refs(
              refPrefix: "refs/heads/"
              first: 30
              orderBy: { field: TAG_COMMIT_DATE, direction: DESC }
            ) {
              totalCount
              nodes { name }
            }
          }
        }
      }
    }
    """
    forks: list[dict] = []
    cursor = None
    while True:
        data = gh_graphql(query, {"login": USERNAME, "cursor": cursor})
        repos = data["user"]["repositories"]
        forks.extend(repos["nodes"])
        if not repos["pageInfo"]["hasNextPage"]:
            break
        cursor = repos["pageInfo"]["endCursor"]
    return forks


def is_upstream(item: dict) -> bool:
    repo = item.get("repository_url", "")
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


def work_branches(fork: dict) -> list[str]:
    default = (fork.get("defaultBranchRef") or {}).get("name") or "main"
    refs = (fork.get("refs") or {}).get("nodes") or []
    names = [r["name"] for r in refs if r.get("name") and r["name"] != default]
    return names


def build_readme(merged: list[dict], open_prs: list[dict], forks: list[dict]) -> str:
    merged_repos = Counter(repo_full_name(p) for p in merged)
    open_repos = {repo_full_name(p) for p in open_prs}
    touched = sorted(set(merged_repos) | open_repos)
    project_rows = sorted(merged_repos.items(), key=lambda x: (-x[1], x[0].lower()))
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")

    forks_url = f"https://github.com/{USERNAME}?tab=repositories&q=&type=fork"
    search_url = (
        "https://github.com/search?"
        + urllib.parse.urlencode(
            {"q": f"user:{USERNAME} fork:only", "type": "repositories"}
        )
    )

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
        f"| Forks on my account | **{len(forks)}** |",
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

    lines += ["", "---", "", "## PRs in progress", ""]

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
        lines += ["_No open upstream PRs right now._", ""]

    lines += ["## Merged PRs", ""]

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
        lines += ["_No merged upstream PRs found yet._", ""]

    # Forks + branch finder (README cannot run JS search; use GitHub search + lists)
    lines += [
        "---",
        "",
        "## My forks",
        "",
        "Find and filter forks on GitHub:",
        "",
        f"- [Browse forks]({forks_url})",
        f"- [Search forks]({search_url})",
        "",
    ]

    if forks:
        lines += [
            "<details>",
            f"<summary>Click to expand fork list ({len(forks)})</summary>",
            "",
            "| Fork | Upstream | Work branches |",
            "| --- | --- | --- |",
        ]
        for fork in forks:
            name = fork["name"]
            fork_url = fork["url"]
            parent = fork.get("parent") or {}
            parent_name = parent.get("nameWithOwner") or "-"
            parent_url = parent.get("url") or ""
            upstream = (
                f"[`{parent_name}`]({parent_url})" if parent_url else f"`{parent_name}`"
            )
            branches = work_branches(fork)
            if branches:
                # Cap long lists; link to full branch list for the rest
                shown = branches[:8]
                branch_links = ", ".join(
                    f"[`{b}`]({fork_url}/tree/{urllib.parse.quote(b, safe='')})"
                    for b in shown
                )
                total = (fork.get("refs") or {}).get("totalCount") or len(branches)
                if len(branches) > 8:
                    branch_links += (
                        f", [+{len(branches) - 8} more]({fork_url}/branches)"
                    )
                elif total > len(branches) + 1:
                    branch_links += f", [all branches]({fork_url}/branches)"
            else:
                branch_links = f"[branches]({fork_url}/branches)"
            lines.append(
                f"| [{name}]({fork_url}) | {upstream} | {branch_links} |"
            )

        lines += [
            "",
            "### Pick a fork (branches)",
            "",
        ]
        for fork in forks:
            name = fork["name"]
            fork_url = fork["url"]
            parent = fork.get("parent") or {}
            parent_name = parent.get("nameWithOwner") or "unknown"
            default = (fork.get("defaultBranchRef") or {}).get("name") or "main"
            branches = work_branches(fork)
            total = (fork.get("refs") or {}).get("totalCount") or (len(branches) + 1)
            lines += [
                "<details>",
                f"<summary><code>{name}</code> ← {parent_name} ({total} branches)</summary>",
                "",
                f"- Repo: [{fork_url}]({fork_url})",
                f"- Upstream: [`{parent_name}`]({parent.get('url') or '#'})",
                f"- Default: [`{default}`]({fork_url}/tree/{default})",
                f"- All branches: [{fork_url}/branches]({fork_url}/branches)",
                "",
            ]
            if branches:
                lines.append("| Branch | Open |")
                lines.append("| --- | --- |")
                for b in branches[:20]:
                    encoded = urllib.parse.quote(b, safe="")
                    lines.append(
                        f"| `{b}` | [tree]({fork_url}/tree/{encoded}) · [compare]({fork_url}/compare/{default}...{encoded}) |"
                    )
                if len(branches) > 20:
                    lines.append(
                        f"| … | [see all {total} branches]({fork_url}/branches) |"
                    )
            else:
                lines.append("_Only the default branch on this fork._")
            lines += ["", "</details>", ""]

        lines += ["</details>", ""]
    else:
        lines += ["_No forks found on this account._", ""]

    lines += [
        f"<sub>Counts exclude PRs on personal forks. Last updated: {now}.</sub>",
        "",
    ]
    return "\n".join(lines)


def main() -> None:
    merged_raw = search_prs(f"author:{USERNAME} is:pr is:merged")
    open_raw = search_prs(f"author:{USERNAME} is:pr is:open")
    forks = fetch_forks()

    merged = [p for p in merged_raw if is_upstream(p)]
    open_prs = [p for p in open_raw if is_upstream(p)]

    readme = build_readme(merged, open_prs, forks)
    OUT.write_text(readme, encoding="utf-8")
    print(
        f"Wrote {OUT} - merged={len(merged)} open={len(open_prs)} forks={len(forks)}"
    )


if __name__ == "__main__":
    try:
        main()
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", errors="replace")
        raise SystemExit(f"GitHub API error {e.code}: {body}") from e
