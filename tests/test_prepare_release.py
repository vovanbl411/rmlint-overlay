import base64
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))
import prepare_release as prepare
from overlay_policy import OverlayPolicyError
from release_handoff import MANIFEST, archive_integrity, distfile, git
from test_release_handoff import dist_line

REPO = Path(__file__).parents[1]
COMMIT = "a" * 40
TAG_OBJECT = "b" * 40


def copy_overlay(root, versions=("5.5.0", "5.6.0")):
    package = root / "app-misc/rmlint"
    package.mkdir(parents=True)
    for version in versions:
        (package / f"rmlint-{version}.ebuild").write_text(
            f'EAPI=8\n# Commit referenced by the upstream v{version} release tag.\n'
            f'RMLINT_COMMIT="{"c" * 40}"\n{prepare.SOURCE_URI}\n')
    fixture = root / "verified"
    fixture.write_bytes(b"verified")
    (root / MANIFEST).write_bytes(b"".join(dist_line(version, archive_integrity(fixture))
                                         for version in versions))
    fixture.unlink()
    rows = "".join(f"`app-misc/rmlint-{v}`\n" for v in reversed(versions))
    for name in ("README.md", "README.en.md"):
        (root / name).write_text(f"<!-- rmlint-versions:start -->\n{rows}<!-- rmlint-versions:end -->\n")
    (root / "scripts").mkdir()
    git(root, "init", "--object-format=sha256", "-q")
    git(root, "add", "-A")
    git(root, "-c", "user.name=test", "-c", "user.email=test@example.invalid", "commit", "-qm", "base")
    return git(root, "rev-parse", "HEAD").decode().strip()


def source_evidence():
    return {"tag": "v5.7.0", "target_commit_sha": COMMIT, "tag_object_sha": TAG_OBJECT,
            "signature_verified": True, "verification_reason": "valid", "url": prepare.source_url(COMMIT),
            "packaging_changes": dict.fromkeys(prepare.PACKAGING_FILES, "unchanged")}


class PrepareTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.temp = Path(temp.name)
        self.root = self.temp / "overlay"
        self.root.mkdir()
        self.base = copy_overlay(self.root)
        self.env = {"GITHUB_SHA": self.base, "RUNNER_TEMP": str(self.temp), "GITHUB_RUN_ID": "100",
                    "GITHUB_RUN_ATTEMPT": "1", "GITHUB_STEP_SUMMARY": str(self.temp / "summary")}

    def test_rotation_retains_old_current_updates_both_readmes(self):
        before = (self.root / "app-misc/rmlint/rmlint-5.6.0.ebuild").read_bytes()
        result = prepare.prepare_release(self.root, (5, 7, 0), commit=COMMIT, dry_run=False)
        self.assertEqual(result.outcome, "prepared")
        self.assertFalse((self.root / "app-misc/rmlint/rmlint-5.5.0.ebuild").exists())
        self.assertEqual((self.root / "app-misc/rmlint/rmlint-5.7.0.ebuild").read_bytes(),
                         before.replace(b"5.6.0", b"5.7.0").replace(b"c" * 40, COMMIT.encode()))
        self.assertEqual((self.root / "app-misc/rmlint/rmlint-5.6.0.ebuild").read_bytes(), before)
        for name in ("README.md", "README.en.md"):
            self.assertIn("rmlint-5.7.0", (self.root / name).read_text())
        self.assertEqual(prepare.prepare_release(self.root, (5, 7, 0), commit=COMMIT, dry_run=False).outcome, "up-to-date")

    def test_dry_run_never_creates_workspace_or_artifact(self):
        with patch.object(prepare, "inspect_upstream", return_value=source_evidence()), \
             patch.object(prepare, "download_source") as download, patch.object(prepare, "validate_candidate") as gentoo:
            prepare.prepare(self.root, "v5.7.0", COMMIT, TAG_OBJECT, True, self.env)
        download.assert_not_called()
        gentoo.assert_not_called()
        self.assertFalse((self.temp / "rmlint-overlay").exists())
        self.assertFalse((self.temp / "release-handoff").exists())
        self.assertEqual(git(self.root, "status", "--porcelain"), b"")

    def test_moved_tag_and_invalid_version_fail(self):
        with patch.object(prepare, "resolve_tag", return_value={"target_commit_sha": "c" * 40, "tag_object_sha": TAG_OBJECT, "verification": {}}):
            with self.assertRaisesRegex(OverlayPolicyError, "changed"):
                prepare.upstream_tag("v5.7.0", COMMIT, TAG_OBJECT)
        with patch.object(prepare, "gh_api", return_value={"type": "file", "encoding": "base64", "content": base64.b64encode(b"5.6.0\n").decode()}):
            with self.assertRaisesRegex(OverlayPolicyError, ".version"):
                prepare.upstream_version(COMMIT, "5.7.0")

    def test_verified_signature_metadata_must_match_tag(self):
        verification = {"verified": True, "reason": "valid", "payload": f"object {COMMIT}\ntype commit\ntag v5.7.0\n"}
        identity = {"target_commit_sha": COMMIT, "tag_object_sha": TAG_OBJECT, "verification": verification}
        with patch.object(prepare, "resolve_tag", return_value=dict(identity)):
            self.assertTrue(prepare.upstream_tag("v5.7.0", COMMIT, TAG_OBJECT)["signature_verified"])
        verification["payload"] = "wrong"
        with patch.object(prepare, "resolve_tag", return_value=dict(identity)), self.assertRaises(OverlayPolicyError):
            prepare.upstream_tag("v5.7.0", COMMIT, TAG_OBJECT)

    def test_watcher_cannot_omit_expected_commit(self):
        with self.assertRaisesRegex(OverlayPolicyError, "Watcher must"):
            prepare.prepare(self.root, "v5.7.0", "", "", True,
                            {**self.env, "GITHUB_WORKFLOW_REF": "owner/repo/.github/workflows/release-watcher.yml@refs/heads/main"})

    def test_validation_commands_and_failures(self):
        workspace = self.temp / "candidate"
        distdir = self.temp / "distfiles"
        expected = [
            ["pmaint", "sync", "--import-masters", "."],
            ["pkgdev", "manifest", "--distdir", str(distdir), "app-misc/rmlint"],
            ["pkgcheck", "scan", "--exit", "warning,error,-UnknownCategoryDirs"],
        ]
        with patch.object(prepare.subprocess, "run") as run:
            prepare.validate_candidate(workspace, distdir)
        self.assertEqual([call.args[0] for call in run.call_args_list], expected)
        for call in run.call_args_list:
            self.assertEqual(call.kwargs["cwd"], workspace)
            self.assertTrue(call.kwargs["check"])
            self.assertNotIn("GH_TOKEN", call.kwargs["env"])
            self.assertNotIn("GITHUB_TOKEN", call.kwargs["env"])
        for index in range(len(expected)):
            with self.subTest(command=expected[index][0]), \
                 patch.object(prepare.subprocess, "run") as run:
                run.side_effect = [None] * index + [subprocess.CalledProcessError(1, expected[index])]
                with self.assertRaises(subprocess.CalledProcessError):
                    prepare.validate_candidate(workspace, distdir)
                self.assertEqual(run.call_count, index + 1)

    def test_changed_distfile_prevents_artifact(self):
        def download(tag, commit, path):
            path.write_bytes(b"verified")
            return archive_integrity(path)

        def tamper(workspace, distdir):
            (distdir / distfile("5.7.0", COMMIT)).write_bytes(b"changed")

        with patch.object(prepare, "inspect_upstream", return_value=source_evidence()), \
             patch.object(prepare, "download_source", side_effect=download), \
             patch.object(prepare, "validate_candidate", side_effect=tamper):
            with self.assertRaisesRegex(OverlayPolicyError, "Distfile changed"):
                prepare.prepare(self.root, "v5.7.0", COMMIT, TAG_OBJECT, False, self.env)
        self.assertFalse((self.temp / "release-handoff").exists())

    def test_validation_cannot_stage_changes_to_prepared_files(self):
        def download(tag, commit, path):
            path.write_bytes(b"verified")
            return archive_integrity(path)

        def tamper(workspace, distdir):
            integrity = archive_integrity(distdir / distfile("5.7.0", COMMIT))
            fallback = (self.root / MANIFEST).read_bytes().splitlines(keepends=True)[1]
            (workspace / MANIFEST).write_bytes(fallback + dist_line("5.7.0", integrity))
            with (workspace / "README.md").open("a") as readme:
                readme.write("unexpected change\n")
            git(workspace, "add", "README.md")

        with patch.object(prepare, "inspect_upstream", return_value=source_evidence()), \
             patch.object(prepare, "download_source", side_effect=download), \
             patch.object(prepare, "validate_candidate", side_effect=tamper):
            with self.assertRaisesRegex(OverlayPolicyError, "README.md"):
                prepare.prepare(self.root, "v5.7.0", COMMIT, TAG_OBJECT, False, self.env)
        self.assertFalse((self.temp / "release-handoff").exists())

    def test_changed_fallback_manifest_prevents_artifact(self):
        def download(tag, commit, path):
            path.write_bytes(b"verified")
            return archive_integrity(path)

        def tamper(workspace, distdir):
            integrity = archive_integrity(distdir / distfile("5.7.0", COMMIT))
            fallback = (self.root / MANIFEST).read_bytes().splitlines(keepends=True)[1]
            (workspace / MANIFEST).write_bytes(fallback.replace(b" 8 ", b" 9 ", 1) + dist_line("5.7.0", integrity))

        with patch.object(prepare, "inspect_upstream", return_value=source_evidence()), \
             patch.object(prepare, "download_source", side_effect=download), \
             patch.object(prepare, "validate_candidate", side_effect=tamper):
            with self.assertRaisesRegex(OverlayPolicyError, "Retained DIST changed"):
                prepare.prepare(self.root, "v5.7.0", COMMIT, TAG_OBJECT, False, self.env)
        self.assertFalse((self.temp / "release-handoff").exists())

    def test_prepare_failure_creates_no_artifact(self):
        def download(tag, commit, path):
            path.write_bytes(b"verified")
            return archive_integrity(path)
        with patch.object(prepare, "inspect_upstream", return_value=source_evidence()), \
             patch.object(prepare, "download_source", side_effect=download), \
             patch.object(prepare, "validate_candidate", side_effect=OverlayPolicyError("pkgcheck failed")):
            with self.assertRaisesRegex(OverlayPolicyError, "pkgcheck"):
                prepare.prepare(self.root, "v5.7.0", COMMIT, TAG_OBJECT, False, self.env)
        self.assertFalse((self.temp / "release-handoff").exists())

    def test_unsigned_or_unverified_tags_fail(self):
        for obj in (None, TAG_OBJECT):
            identity = {"target_commit_sha": COMMIT, "tag_object_sha": obj,
                        "verification": {"verified": False, "reason": "unsigned"}}
            with patch.object(prepare, "resolve_tag", return_value=identity), self.assertRaises(OverlayPolicyError):
                prepare.upstream_tag("v5.7.0")

    def test_tag_and_commit_archive_must_agree(self):
        with patch.object(prepare, "fetch_archive"), \
             patch.object(prepare, "verify_git_archive", side_effect=[{"file": 1}, {"file": 2}]), \
             self.assertRaisesRegex(OverlayPolicyError, "contents differ"):
            prepare.download_source("v5.7.0", COMMIT, self.temp / "archive")
