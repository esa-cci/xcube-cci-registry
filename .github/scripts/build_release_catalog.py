#!/usr/bin/env python3
"""Build the GitHub Pages catalog for published registry releases."""

from __future__ import annotations

import argparse
import base64
import html
import json
import re
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Callable

_TAG_PATTERN = re.compile(r"^v(\d{4}\.\d{2}\.\d+)$")


def build_catalog(
    repository: str,
    releases: list[dict[str, Any]],
    load_release_data: Callable[[str], tuple[str, dict[str, Any]]],
) -> tuple[dict[str, Any], dict[str, dict[str, Any]]]:
    """Build the latest index and immutable per-release manifests."""

    manifests = {}
    latest = {}
    published_times = []
    for release in releases:
        if release.get("draft") or release.get("prerelease"):
            continue
        tag = release.get("tag_name")
        match = _TAG_PATTERN.fullmatch(tag or "")
        published_at = release.get("published_at")
        if match is None or not isinstance(published_at, str):
            continue

        commit, build_info = load_release_data(tag)
        xcube_cci_version = build_info["xcube_cci"]["version"]
        xcube_version = build_info["xcube"]["version"]
        registry_version = match.group(1)
        manifest_path = f"releases/{tag}.json"
        manifests[manifest_path] = {
            "schema_version": 1,
            "registry_version": registry_version,
            "tag": tag,
            "commit": commit,
            "published_at": published_at,
            "compatibility": {
                "xcube_cci": xcube_cci_version,
                "xcube": xcube_version,
            },
            "artifacts": {
                "archive_url": (
                    f"https://github.com/{repository}/archive/{commit}.tar.gz"
                ),
                "build_info_url": (
                    "https://raw.githubusercontent.com/"
                    f"{repository}/{commit}/build_info.json"
                ),
            },
        }
        current = latest.get(xcube_cci_version)
        if current is None or published_at > current["published_at"]:
            latest[xcube_cci_version] = {
                "registry_version": registry_version,
                "manifest": manifest_path,
                "published_at": published_at,
            }
        published_times.append(published_at)

    if not manifests:
        raise ValueError("No published registry releases found")

    latest_index = {
        "schema_version": 1,
        "updated_at": max(published_times),
        "latest_by_xcube_cci": {
            version: {
                "registry_version": value["registry_version"],
                "manifest": value["manifest"],
            }
            for version, value in sorted(latest.items())
        },
    }
    return latest_index, dict(sorted(manifests.items()))


def write_catalog(
    output_dir: Path,
    latest_index: dict[str, Any],
    manifests: dict[str, dict[str, Any]],
) -> None:
    """Write a complete GitHub Pages artifact."""

    output_dir.mkdir(parents=True, exist_ok=True)
    _write_json(output_dir / "latest.json", latest_index)
    for relative_path, manifest in manifests.items():
        _write_json(output_dir / relative_path, manifest)
    links = "\n".join(
        f'<li><a href="{html.escape(path)}">{html.escape(path)}</a></li>'
        for path in manifests
    )
    (output_dir / "index.html").write_text(
        "<!doctype html>\n"
        '<html lang="en"><meta charset="utf-8">\n'
        "<title>xcube-cci registry releases</title>\n"
        "<h1>xcube-cci registry releases</h1>\n"
        '<p><a href="latest.json">latest.json</a></p>\n'
        f"<ul>\n{links}\n</ul>\n",
        encoding="utf-8",
    )
    (output_dir / ".nojekyll").touch()


class GitHubClient:
    """Small client for the GitHub endpoints needed by the catalog build."""

    def __init__(self, repository: str, token: str):
        self._repository = repository
        self._token = token
        self._api_root = f"https://api.github.com/repos/{repository}"

    def list_releases(self) -> list[dict[str, Any]]:
        releases = []
        page = 1
        while True:
            batch = self._get_json(f"{self._api_root}/releases?per_page=100&page={page}")
            if not isinstance(batch, list):
                raise TypeError("GitHub releases response is not a list")
            releases.extend(batch)
            if len(batch) < 100:
                return releases
            page += 1

    def load_release_data(self, tag: str) -> tuple[str, dict[str, Any]]:
        commit = self._resolve_tag(tag)
        encoded_path = urllib.parse.quote("build_info.json", safe="")
        url = f"{self._api_root}/contents/{encoded_path}?ref={commit}"
        payload = self._get_json(url)
        content = payload.get("content")
        if not isinstance(content, str):
            raise ValueError(f"Missing build_info.json content for {tag}")
        build_info = json.loads(base64.b64decode(content).decode("utf-8"))
        return commit, build_info

    def _resolve_tag(self, tag: str) -> str:
        encoded_tag = urllib.parse.quote(tag, safe="")
        payload = self._get_json(f"{self._api_root}/git/ref/tags/{encoded_tag}")
        git_object = payload["object"]
        while git_object["type"] == "tag":
            git_object = self._get_json(git_object["url"])["object"]
        if git_object["type"] != "commit":
            raise ValueError(f"Tag {tag} does not resolve to a commit")
        return git_object["sha"]

    def _get_json(self, url: str) -> Any:
        headers = {
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        }
        if self._token:
            headers["Authorization"] = f"Bearer {self._token}"
        request = urllib.request.Request(
            url,
            headers=headers,
        )
        with urllib.request.urlopen(request) as response:
            return json.load(response)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--repository", required=True)
    parser.add_argument("--token", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()

    client = GitHubClient(args.repository, args.token)
    latest_index, manifests = build_catalog(
        args.repository,
        client.list_releases(),
        client.load_release_data,
    )
    write_catalog(args.output, latest_index, manifests)


def _write_json(path: Path, value: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
