import gzip
import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))
from overlay_policy import OverlayPolicyError
from prepare_release import verify_git_archive
from release_handoff import archive_integrity, distfile, git, read_artifact, verify_manifest


def dist_line(version, integrity):
    name = distfile(version, ("a" if version == "5.7.0" else "c") * 40)
    return (f"DIST {name} {integrity['size']} BLAKE2B "
            f"{integrity['blake2b']} SHA512 {integrity['sha512']}\n").encode()


class HandoffTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.download = self.root / "download"
        self.download.mkdir()
    def test_artifact_exact_files(self):
        (self.download / "release.json").write_text(json.dumps({"base": "a" * 64}))
        (self.download / "candidate.patch").write_bytes(b"patch")
        self.assertEqual(read_artifact(self.download), ({"base": "a" * 64}, b"patch"))
        (self.download / "extra").write_text("unexpected")
        with self.assertRaisesRegex(OverlayPolicyError, "paths"):
            read_artifact(self.download)
        (self.download / "extra").unlink()
        (self.download / "candidate.patch").unlink()
        (self.download / "candidate.patch").symlink_to(self.download / "release.json")
        with self.assertRaisesRegex(OverlayPolicyError, "file"):
            read_artifact(self.download)

    def test_local_git_failure_preserves_stdout_and_stderr(self):
        result = subprocess.CompletedProcess(["git"], 128, b"stdout detail\n", b"stderr detail\n")
        with patch("release_handoff.subprocess.run", return_value=result):
            with self.assertRaises(OverlayPolicyError) as raised:
                git(self.root, "apply", "--index")
        self.assertIn("stdout detail", str(raised.exception))
        self.assertIn("stderr detail", str(raised.exception))
        self.assertIn("exit 128", str(raised.exception))

    def test_git_failure_does_not_expose_credentials(self):
        secret = b"Authorization: Bearer secret https://user:password@example.invalid/"
        result = subprocess.CompletedProcess(["git"], 128, secret, secret)
        for args, env in ((("fetch", "origin"), None), (("config", "--list"), {"GH_TOKEN": "secret"})):
            with self.subTest(args=args), patch("release_handoff.subprocess.run", return_value=result):
                with self.assertRaises(OverlayPolicyError) as raised:
                    git(self.root, *args, env=env)
            message = str(raised.exception)
            self.assertIn("exit 128", message)
            self.assertIn(args[0], message)
            for private in ("secret", "password", "Authorization"):
                self.assertNotIn(private, message)

    def test_manifest_binds_verified_source_and_retained_entry(self):
        archive = self.root / "archive"
        archive.write_bytes(b"checked source")
        integrity = archive_integrity(archive)
        self.assertEqual(integrity["sha512"], hashlib.sha512(b"checked source").hexdigest())
        self.assertEqual(integrity["blake2b"], hashlib.blake2b(b"checked source").hexdigest())
        self.assertEqual(integrity["size"], len(b"checked source"))
        fallback = dist_line("5.6.0", {"size": 1, "blake2b": "a" * 128, "sha512": "b" * 128})
        candidate = dist_line("5.7.0", integrity)
        verify_manifest(fallback + candidate, fallback, distfile("5.7.0", "a" * 40), distfile("5.6.0", "c" * 40), integrity)
        for manifest in (candidate, fallback + candidate + candidate,
                         fallback + candidate.replace(b"5.7.0", b"5.8.0"),
                         fallback.replace(b" a", b" c", 1) + candidate,
                         fallback + candidate.replace(str(integrity["size"]).encode(), b"99", 1)):
            with self.subTest(manifest=manifest[:30]), self.assertRaises(OverlayPolicyError):
                verify_manifest(manifest, fallback, distfile("5.7.0", "a" * 40), distfile("5.6.0", "c" * 40), integrity)

    def test_source_archive_exact_commit_and_truncation(self):
        repo = self.root / "git"
        repo.mkdir()
        subprocess.run(["git", "init", "--object-format=sha1", "-q", str(repo)], check=True)
        (repo / ".version").write_text("5.7.0 Test Release\n")
        subprocess.run(["git", "-C", str(repo), "add", ".version"], check=True)
        subprocess.run(["git", "-C", str(repo), "-c", "user.name=test", "-c", "user.email=test@example.invalid", "commit", "-qm", "source"], check=True)
        commit = subprocess.check_output(["git", "-C", str(repo), "rev-parse", "HEAD"]).decode().strip()
        tar = subprocess.check_output(["git", "-C", str(repo), "archive", "--prefix=rmlint-5.7.0/", "HEAD"])
        path = self.root / "source.tar.gz"
        path.write_bytes(gzip.compress(tar))
        verify_git_archive(path, commit, "rmlint-5.7.0", "5.7.0")
        with self.assertRaises(OverlayPolicyError):
            verify_git_archive(path, "a" * 40, "rmlint-5.7.0", "5.7.0")
        with self.assertRaisesRegex(OverlayPolicyError, ".version"):
            verify_git_archive(path, commit, "rmlint-5.7.0", "5.8.0")
        path.write_bytes(path.read_bytes()[:-10])
        with self.assertRaises(OverlayPolicyError):
            verify_git_archive(path, commit, "rmlint-5.7.0", "5.7.0")
