import importlib.util
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

SCRIPT_PATH = (
    Path(__file__).parents[1] / ".github" / "scripts" / "build_release_catalog.py"
)
SPEC = importlib.util.spec_from_file_location("build_release_catalog", SCRIPT_PATH)
catalog = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(catalog)


class BuildReleaseCatalogTest(TestCase):
    def test_build_catalog_selects_latest_release_for_each_xcube_cci_version(self):
        releases = [
            _release("v2026.12.1", "2026-12-19T10:00:00Z"),
            _release("v2026.12.0", "2026-12-18T10:00:00Z"),
            _release("v2026.07.0", "2026-07-17T10:00:00Z"),
        ]
        release_data = {
            "v2026.12.1": _release_data("b", "0.14.3"),
            "v2026.12.0": _release_data("a", "0.14.3"),
            "v2026.07.0": _release_data("7", "0.14.1"),
        }

        latest, manifests = catalog.build_catalog(
            "esa-cci/xcube-cci-registry",
            releases,
            release_data.__getitem__,
        )

        self.assertEqual(
            "releases/v2026.12.1.json",
            latest["latest_by_xcube_cci"]["0.14.3"]["manifest"],
        )
        self.assertEqual(
            "releases/v2026.07.0.json",
            latest["latest_by_xcube_cci"]["0.14.1"]["manifest"],
        )
        self.assertEqual(3, len(manifests))

    def test_build_catalog_uses_commit_pinned_artifact_urls(self):
        commit = "a" * 40

        _, manifests = catalog.build_catalog(
            "esa-cci/xcube-cci-registry",
            [_release("v2026.12.0", "2026-12-18T10:00:00Z")],
            lambda tag: _release_data("a", "0.14.3"),
        )

        artifacts = manifests["releases/v2026.12.0.json"]["artifacts"]
        self.assertIn(commit, artifacts["archive_url"])
        self.assertIn(commit, artifacts["build_info_url"])

    def test_write_catalog_writes_index_and_release_manifests(self):
        latest = {
            "schema_version": 1,
            "updated_at": "2026-12-18T10:00:00Z",
            "latest_by_xcube_cci": {},
        }
        manifests = {
            "releases/v2026.12.0.json": {"registry_version": "2026.12.0"}
        }

        with TemporaryDirectory() as tmp_dir:
            output_dir = Path(tmp_dir)
            catalog.write_catalog(output_dir, latest, manifests)

            written_latest = json.loads((output_dir / "latest.json").read_text())
            written_manifest = json.loads(
                (output_dir / "releases" / "v2026.12.0.json").read_text()
            )

        self.assertEqual(latest, written_latest)
        self.assertEqual(manifests["releases/v2026.12.0.json"], written_manifest)


def _release(tag, published_at):
    return {
        "tag_name": tag,
        "published_at": published_at,
        "draft": False,
        "prerelease": False,
    }


def _release_data(commit_character, xcube_cci_version):
    return (
        commit_character * 40,
        {
            "xcube_cci": {"version": xcube_cci_version},
            "xcube": {"version": "1.13.3"},
        },
    )
