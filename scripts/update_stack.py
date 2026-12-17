#!/usr/bin/env python3
"""Fetch public non-fork GitHub repositories and update README.md tech stack badges."""

from __future__ import annotations

import argparse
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

# Extra libraries / quant / systems tech for stack.json custom entries
EXTRA_BADGES: dict[str, tuple[str, str]] = {
    "numpy": ("NumPy", "numpy"),
    "pandas": ("Pandas", "pandas"),
    "scipy": ("SciPy", "scipy"),
    "scikit-learn": ("scikit-learn", "scikitlearn"),
    "sklearn": ("scikit-learn", "scikitlearn"),
    "polars": ("Polars", "polars"),
    "duckdb": ("DuckDB", "duckdb"),
    "kafka": ("Kafka", "apachekafka"),
    "apachekafka": ("Kafka", "apachekafka"),
    "grpc": ("gRPC", "google"),
    "cuda": ("CUDA", "nvidia"),
    "cmake": ("CMake", "cmake"),
    "llvm": ("LLVM", "llvm"),
    "clickhouse": ("ClickHouse", "clickhouse"),
    "prometheus": ("Prometheus", "prometheus"),
    "grafana": ("Grafana", "grafana"),
    "onnx": ("ONNX", "onnx"),
    "ray": ("Ray", "ray"),
    "huggingface": ("Hugging Face", "huggingface"),
    "jupyter": ("Jupyter", "jupyter"),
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


def make_badge(label: str, logo: str | None = None) -> str:
    """Build a cohesive Midnight/Electric Blue shields.io markdown badge."""
    safe_label = urllib.parse.quote(label, safe="")
    badge_url = f"https://img.shields.io/badge/{safe_label}-161B22?{BADGE_PARAMS}"
    if logo:
        safe_logo = urllib.parse.quote(logo, safe="")
        badge_url += f"&logo={safe_logo}"
    return f"![{label}]({badge_url})"


def load_stack_config(config_path: Path) -> dict[str, Any]:
    """Load stack.json if present, returning normalized exclude and custom dicts."""
    if not config_path.exists():
        return {"exclude": [], "custom": {}}
    data = json.loads(config_path.read_text(encoding="utf-8"))
    return {
        "exclude": list(data.get("exclude") or []),
        "custom": dict(data.get("custom") or {}),
    }


def save_stack_config(config_path: Path, config: dict[str, Any]) -> None:
    """Persist stack.json cleanly with 2-space indentation."""
    config_path.write_text(json.dumps(config, indent=2) + "\n", encoding="utf-8")


def resolve_custom_badge(item: str | dict[str, str]) -> str:
    """Resolve a custom stack entry (string or {label, logo}) into a badge."""
    if isinstance(item, dict):
        label = item["label"]
        logo = item.get("logo")
        return make_badge(label, logo)

    key = item.strip().lower()
    lookup: dict[str, tuple[str, str]] = {}
    for lang, pair in LANGUAGE_BADGES.items():
        lookup[lang.lower()] = pair
    lookup.update(TOPIC_BADGES)
    lookup.update(EXTRA_BADGES)

    if key in lookup:
        label, logo = lookup[key]
        return make_badge(label, logo)

    return make_badge(item.strip(), None)


def render_stack_section(
    language_bytes: Counter[str],
    topic_counts: Counter[str],
    custom_groups: dict[str, list[Any]] | None = None,
    exclude: list[str] | None = None,
    max_languages: int = 12,
    max_tools: int = 16,
) -> str:
    """Render auto-detected repo stack and custom stack.json groups."""
    excluded = {item.strip().lower() for item in (exclude or [])}
    sections: list[str] = []

    filtered_langs = Counter(
        {
            lang: count
            for lang, count in language_bytes.items()
            if lang.strip().lower() not in excluded
            and LANGUAGE_BADGES.get(lang, (lang, ""))[0].strip().lower() not in excluded
        }
    )
    if filtered_langs:
        lang_badges: list[str] = []
        for lang, _ in filtered_langs.most_common(max_languages):
            if lang in LANGUAGE_BADGES:
                label, logo = LANGUAGE_BADGES[lang]
            else:
                label, logo = lang, lang.lower().replace(" ", "")
            lang_badges.append(make_badge(label, logo))
        sections.append("**Languages (From Repositories)**\n\n" + " ".join(lang_badges))

    filtered_topics = Counter(
        {
            label: count
            for label, count in topic_counts.items()
            if label.strip().lower() not in excluded
        }
    )
    if filtered_topics:
        label_to_logo = {lbl: slug for lbl, slug in TOPIC_BADGES.values()}
        sorted_topics = sorted(
            filtered_topics.items(), key=lambda item: (-item[1], item[0].lower())
        )[:max_tools]
        tool_badges = [
            make_badge(label, label_to_logo[label]) for label, _ in sorted_topics
        ]
        sections.append("**Tools & Frameworks (From Repositories)**\n\n" + " ".join(tool_badges))

    for group_name, items in (custom_groups or {}).items():
        if not items:
            continue
        badges = [resolve_custom_badge(item) for item in items]
        sections.append(f"**{group_name}**\n\n" + " ".join(badges))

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


def apply_cli_edits(config: dict[str, Any], args: argparse.Namespace) -> bool:
    """Apply --add, --remove, --exclude, or --unexclude edits to stack config."""
    modified = False

    if args.add:
        category, item = args.add
        items = config["custom"].setdefault(category, [])
        existing_lower = {
            (x["label"] if isinstance(x, dict) else x).strip().lower() for x in items
        }
        if item.strip().lower() not in existing_lower:
            items.append(item.strip())
            modified = True

    if args.remove:
        target = args.remove.strip().lower()
        for category in list(config["custom"].keys()):
            before = config["custom"][category]
            after = [
                x
                for x in before
                if (x["label"] if isinstance(x, dict) else x).strip().lower() != target
            ]
            if len(after) != len(before):
                modified = True
                if after:
                    config["custom"][category] = after
                else:
                    del config["custom"][category]

    if args.exclude:
        target = args.exclude.strip()
        if target.lower() not in {x.lower() for x in config["exclude"]}:
            config["exclude"].append(target)
            modified = True

    if args.unexclude:
        target = args.unexclude.strip().lower()
        before = config["exclude"]
        after = [x for x in before if x.strip().lower() != target]
        if len(after) != len(before):
            config["exclude"] = after
            modified = True

    return modified


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Update README.md Tech Stack from GitHub repos and stack.json."
    )
    parser.add_argument(
        "--add",
        nargs=2,
        metavar=("CATEGORY", "ITEM"),
        help="Add a library/tool to a custom category in stack.json",
    )
    parser.add_argument(
        "--remove",
        metavar="ITEM",
        help="Remove a library/tool from custom categories in stack.json",
    )
    parser.add_argument(
        "--exclude",
        metavar="ITEM",
        help="Exclude an auto-detected language or topic from README.md",
    )
    parser.add_argument(
        "--unexclude",
        metavar="ITEM",
        help="Remove an item from the exclude list in stack.json",
    )
    parser.add_argument(
        "--no-sync",
        action="store_true",
        help="Only update stack.json without fetching GitHub API",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    repo_root = Path(__file__).resolve().parent.parent
    readme_path = repo_root / "README.md"
    config_path = repo_root / "stack.json"

    config = load_stack_config(config_path)
    if apply_cli_edits(config, args):
        save_stack_config(config_path, config)
        print(f"Updated {config_path.name}.")

    if args.no_sync:
        return 0

    token = os.environ.get("GITHUB_TOKEN") or None
    owner = resolve_owner()

    repos = fetch_public_repos(owner, token=token)
    language_bytes, topic_counts = aggregate_stack(repos, token=token)
    rendered = render_stack_section(
        language_bytes,
        topic_counts,
        custom_groups=config["custom"],
        exclude=config["exclude"],
    )
    changed = update_readme(readme_path, rendered)

    print(
        f"Processed {len(repos)} public non-fork repos for {owner}. "
        f"README updated: {changed}."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
