#!/usr/bin/env python3
"""Fetch public non-fork GitHub repositories and update README.md tech stack badges."""

from __future__ import annotations

import json
import os
import re
import subprocess
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter
from pathlib import Path
from typing import Any

START_MARKER = "<!-- TECH_STACK:START -->"
END_MARKER = "<!-- TECH_STACK:END -->"
BADGE_PARAMS = "style=for-the-badge&labelColor=161B22&color=161B22&logoColor=38BDF8"

# (display_label, simpleicons_slug)
LANGUAGE_BADGES: dict[str, tuple[str, str]] = {
    "Python": ("Python", "python"),
    "TypeScript": ("TypeScript", "typescript"),
    "JavaScript": ("JavaScript", "javascript"),
    "Go": ("Go", "go"),
    "Rust": ("Rust", "rust"),
    "C": ("C", "c"),
    "C++": ("C++", "cplusplus"),
    "C#": ("C#", "csharp"),
    "Java": ("Java", "openjdk"),
    "Kotlin": ("Kotlin", "kotlin"),
    "Swift": ("Swift", "swift"),
    "Dart": ("Dart", "dart"),
    "Ruby": ("Ruby", "ruby"),
    "PHP": ("PHP", "php"),
    "HTML": ("HTML5", "html5"),
    "CSS": ("CSS3", "css3"),
    "SCSS": ("Sass", "sass"),
    "Shell": ("Bash", "gnubash"),
    "PowerShell": ("PowerShell", "powershell"),
    "Lua": ("Lua", "lua"),
    "Zig": ("Zig", "zig"),
    "Elixir": ("Elixir", "elixir"),
    "Haskell": ("Haskell", "haskell"),
    "Scala": ("Scala", "scala"),
    "R": ("R", "r"),
    "Dockerfile": ("Docker", "docker"),
    "Makefile": ("Make", "cmake"),
    "Nix": ("Nix", "nixos"),
}

# Topic aliases / canonical names -> (display_label, simpleicons_slug)
TOPIC_BADGES: dict[str, tuple[str, str]] = {
    "react": ("React", "react"),
    "reactjs": ("React", "react"),
    "nextjs": ("Next.js", "nextdotjs"),
    "next-js": ("Next.js", "nextdotjs"),
    "vue": ("Vue.js", "vuedotjs"),
    "vuejs": ("Vue.js", "vuedotjs"),
    "svelte": ("Svelte", "svelte"),
    "angular": ("Angular", "angular"),
    "tailwind": ("Tailwind CSS", "tailwindcss"),
    "tailwindcss": ("Tailwind CSS", "tailwindcss"),
    "nodejs": ("Node.js", "nodedotjs"),
    "node-js": ("Node.js", "nodedotjs"),
    "bun": ("Bun", "bun"),
    "deno": ("Deno", "deno"),
    "vite": ("Vite", "vite"),
    "fastapi": ("FastAPI", "fastapi"),
    "django": ("Django", "django"),
    "flask": ("Flask", "flask"),
    "spring": ("Spring", "spring"),
    "spring-boot": ("Spring Boot", "springboot"),
    "express": ("Express", "express"),
    "nestjs": ("NestJS", "nestjs"),
    "graphql": ("GraphQL", "graphql"),
    "docker": ("Docker", "docker"),
    "kubernetes": ("Kubernetes", "kubernetes"),
    "k8s": ("Kubernetes", "kubernetes"),
    "terraform": ("Terraform", "terraform"),
    "ansible": ("Ansible", "ansible"),
    "linux": ("Linux", "linux"),
    "neovim": ("Neovim", "neovim"),
    "nvim": ("Neovim", "neovim"),
    "git": ("Git", "git"),
    "github-actions": ("GitHub Actions", "githubactions"),
    "postgresql": ("PostgreSQL", "postgresql"),
    "postgres": ("PostgreSQL", "postgresql"),
    "mysql": ("MySQL", "mysql"),
    "sqlite": ("SQLite", "sqlite"),
    "redis": ("Redis", "redis"),
    "mongodb": ("MongoDB", "mongodb"),
    "supabase": ("Supabase", "supabase"),
    "firebase": ("Firebase", "firebase"),
    "aws": ("AWS", "amazonaws"),
    "gcp": ("GCP", "googlecloud"),
    "azure": ("Azure", "microsoftazure"),
    "pytorch": ("PyTorch", "pytorch"),
    "tensorflow": ("TensorFlow", "tensorflow"),
    "langchain": ("LangChain", "langchain"),
    "prisma": ("Prisma", "prisma"),
}


def resolve_owner() -> str:
    """Resolve the GitHub username from env or local git configuration."""
    env_owner = os.environ.get("GITHUB_REPOSITORY_OWNER", "").strip()
    if env_owner:
        return env_owner

    try:
        remote_url = subprocess.check_output(
            ["git", "remote", "get-url", "origin"],
            text=True,
            stderr=subprocess.DEVNULL,
        ).strip()
        match = re.search(r"[:/]([^/]+)/[^/]+?(?:\.git)?$", remote_url)
        if match:
            return match.group(1)
    except (subprocess.CalledProcessError, FileNotFoundError):
        pass

    try:
        git_user = subprocess.check_output(
            ["git", "config", "user.name"],
            text=True,
            stderr=subprocess.DEVNULL,
        ).strip()
        if git_user:
            return git_user
    except (subprocess.CalledProcessError, FileNotFoundError):
        pass

    raise RuntimeError(
        "Could not determine GitHub owner. Set GITHUB_REPOSITORY_OWNER."
    )


def github_get_json(url: str, token: str | None = None) -> Any:
    """Perform a GitHub REST API GET request and decode the JSON response."""
    headers = {
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "profile-tech-stack-updater",
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"

    request = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(request, timeout=20) as response:
        return json.loads(response.read().decode("utf-8"))


def fetch_public_repos(owner: str, token: str | None = None) -> list[dict[str, Any]]:
    """Fetch all public non-fork repositories owned by the user."""
    repos: list[dict[str, Any]] = []
    page = 1
    while True:
        encoded_owner = urllib.parse.quote(owner, safe="")
        url = (
            f"https://api.github.com/users/{encoded_owner}/repos"
            f"?type=owner&per_page=100&page={page}"
        )
        batch = github_get_json(url, token=token)
        if not batch:
            break
        for repo in batch:
            if not repo.get("fork") and not repo.get("private"):
                repos.append(repo)
        if len(batch) < 100:
            break
        page += 1
    return repos


def aggregate_stack(
    repos: list[dict[str, Any]],
    token: str | None = None,
    fetcher: Any = github_get_json,
) -> tuple[Counter[str], Counter[str]]:
    """Aggregate language byte counts and tool/framework topic counts across repos."""
    language_bytes: Counter[str] = Counter()
    topic_counts: Counter[str] = Counter()

    for repo in repos:
        languages_url = repo.get("languages_url")
        if languages_url:
            repo_langs = fetcher(languages_url, token=token)
            for lang, byte_count in repo_langs.items():
                if isinstance(byte_count, int) and byte_count > 0:
                    language_bytes[lang] += byte_count

        for topic in repo.get("topics") or []:
            normalized = topic.strip().lower()
            if normalized in TOPIC_BADGES:
                canonical_label = TOPIC_BADGES[normalized][0]
                topic_counts[canonical_label] += 1

    return language_bytes, topic_counts


def make_badge(label: str, logo: str) -> str:
    """Build a cohesive Midnight/Electric Blue shields.io markdown badge."""
    safe_label = urllib.parse.quote(label, safe="")
    safe_logo = urllib.parse.quote(logo, safe="")
    badge_url = (
        f"https://img.shields.io/badge/{safe_label}-161B22"
        f"?{BADGE_PARAMS}&logo={safe_logo}"
    )
    return f"![{label}]({badge_url})"


def render_stack_section(
    language_bytes: Counter[str],
    topic_counts: Counter[str],
    max_languages: int = 12,
    max_tools: int = 16,
) -> str:
    """Render the grouped Languages and Tools & Frameworks markdown block."""
    sections: list[str] = []

    if language_bytes:
        lang_badges: list[str] = []
        for lang, _ in language_bytes.most_common(max_languages):
            if lang in LANGUAGE_BADGES:
                label, logo = LANGUAGE_BADGES[lang]
            else:
                label, logo = lang, lang.lower().replace(" ", "")
            lang_badges.append(make_badge(label, logo))
        sections.append("**Languages**\n\n" + " ".join(lang_badges))

    if topic_counts:
        # Map canonical display label back to its logo slug
        label_to_logo = {lbl: slug for lbl, slug in TOPIC_BADGES.values()}
        sorted_topics = sorted(
            topic_counts.items(), key=lambda item: (-item[1], item[0].lower())
        )[:max_tools]
        tool_badges = [
            make_badge(label, label_to_logo[label]) for label, _ in sorted_topics
        ]
        sections.append("**Tools & Frameworks**\n\n" + " ".join(tool_badges))

    if not sections:
        return "_No public repositories or detected stack items yet._"

    return "\n\n".join(sections)


def update_readme(readme_path: Path, rendered_stack: str) -> bool:
    """Replace the TECH_STACK marker block in README.md. Returns True if changed."""
    original = readme_path.read_text(encoding="utf-8")
    pattern = re.compile(
        rf"({re.escape(START_MARKER)}).*?({re.escape(END_MARKER)})",
        re.DOTALL,
    )
    if not pattern.search(original):
        raise ValueError(
            f"Markers {START_MARKER} / {END_MARKER} not found in {readme_path}"
        )

    replacement = f"{START_MARKER}\n{rendered_stack}\n{END_MARKER}"
    updated = pattern.sub(lambda _: replacement, original, count=1)
    if updated == original:
        return False

    readme_path.write_text(updated, encoding="utf-8")
    return True


def main() -> int:
    repo_root = Path(__file__).resolve().parent.parent
    readme_path = repo_root / "README.md"
    token = os.environ.get("GITHUB_TOKEN") or None
    owner = resolve_owner()

    repos = fetch_public_repos(owner, token=token)
    language_bytes, topic_counts = aggregate_stack(repos, token=token)
    rendered = render_stack_section(language_bytes, topic_counts)
    changed = update_readme(readme_path, rendered)

    print(
        f"Processed {len(repos)} public non-fork repos for {owner}. "
        f"README updated: {changed}."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
