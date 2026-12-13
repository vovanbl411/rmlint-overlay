#!/usr/bin/env python3
"""Prepare and validate one stable release in a disposable workspace."""
from __future__ import annotations

import argparse
import base64
import gzip
import hashlib
import re
import json
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
import zlib
from dataclasses import dataclass
from pathlib import Path

from overlay_policy import OverlayPolicyError, Version, overlay_state, parse_version, update_readme_versions, validate_overlay, version_text
from release_handoff import MANIFEST, SHA, archive_integrity, canonical_version, distfile, ebuild, git, require, verify_candidate_index, verify_checkout, verify_distfile, verify_manifest
from watch_release import UPSTREAM, gh_api, resolve_tag

SOURCE_URI = 'SRC_URI="https://github.com/sahib/rmlint/archive/${RMLINT_COMMIT}.tar.gz -> ${P}-${RMLINT_COMMIT}.tar.gz"'
PACKAGING_FILES = ("SConstruct", "COPYING")


@dataclass(frozen=True)
class Rotation:
    """The ebuild changes required to make a release candidate."""

    removed: Version | None
    fallback: Version
    candidate: Version
    source_ebuild: Path
    target_ebuild: Path


@dataclass(frozen=True)
class PrepareResult:
    """The outcome of preparing one release."""

    outcome: str
    rotation: Rotation | None = None


def plan_rotation(repository_root: Path, release_version: Version) -> Rotation | None:
    """Return the safe two-version rotation, or None when already packaged."""
    state = validate_overlay(repository_root)
    if release_version <= state.current.version:
        return None
    target = state.current.path.with_name(
        f"rmlint-{version_text(release_version)}.ebuild"
    )
    if target.exists():
        raise OverlayPolicyError(f"Target ebuild already exists: {target.name}.")
    return Rotation(
        removed=state.fallback.version if state.fallback else None,
        fallback=state.current.version,
        candidate=release_version,
        source_ebuild=state.current.path,
        target_ebuild=target,
    )


def pinned_commit(path: Path) -> str:
    lines = path.read_text().splitlines()
    pins = [line for line in lines if line.startswith("RMLINT_COMMIT=")]
    require(len(pins) == 1 and re.fullmatch(r'RMLINT_COMMIT="[0-9a-f]{40}"', pins[0])
            and SOURCE_URI in lines, "Unexpected ebuild source pin.")
    return pins[0].split('"')[1]


def candidate_ebuild(path: Path, current: str, version: str, commit: str) -> str:
    previous = pinned_commit(path)
    require(SHA.fullmatch(commit) and previous != commit, "Invalid new commit.")
    comment = f"# Commit referenced by the upstream v{current} release tag."
    text = path.read_text()
    require(comment in text.splitlines(), "Unexpected release tag comment.")
    return text.replace(comment, comment.replace(current, version)).replace(
        f'RMLINT_COMMIT="{previous}"', f'RMLINT_COMMIT="{commit}"')


def prepare_release(
    repository_root: Path, release_version: Version, *, commit: str, dry_run: bool
) -> PrepareResult:
    """Copy current, remove old fallback, and update README as one rotation."""
    rotation = plan_rotation(repository_root, release_version)
    if rotation is None:
        return PrepareResult("up-to-date")
    if dry_run:
        return PrepareResult("dry-run", rotation)

    rotation.target_ebuild.write_text(candidate_ebuild(
        rotation.source_ebuild, version_text(rotation.fallback), version_text(release_version), commit))
    if rotation.removed:
        (repository_root / ebuild(version_text(rotation.removed))).unlink()
    state = overlay_state(repository_root)
    for readme_name in ("README.md", "README.en.md"):
        update_readme_versions(repository_root / readme_name, state)
    validate_overlay(repository_root)
    return PrepareResult("prepared", rotation)


def upstream_tag(tag: str, commit: str = "", tag_object: str = "") -> dict:
    canonical_version(tag)
    identity = resolve_tag(tag)
    if commit:
        require(identity["target_commit_sha"] == commit and (identity["tag_object_sha"] or "") == tag_object,
                "Upstream tag changed after discovery.")
    verification = identity.pop("verification")
    require(identity["tag_object_sha"] and isinstance(verification, dict)
            and verification.get("verified") is True and verification.get("reason") == "valid",
            "Expected a verified annotated upstream tag.")
    payload = verification.get("payload")
    require(isinstance(payload, str) and payload.splitlines()[:3] == [
        f"object {identity['target_commit_sha']}", "type commit", f"tag {tag}"],
        "GitHub verified payload does not identify this tag and commit.")
    return {"tag": tag, **identity, "signature_verified": True, "verification_reason": "valid"}


def check_version(content: bytes, version: str) -> None:
    number, _, name = content.decode().strip().partition(" ")
    require(number == version and name.strip(), "Upstream .version differs from release.")


def upstream_version(commit: str, version: str) -> None:
    payload = gh_api(f"repos/{UPSTREAM}/contents/.version", f"ref={commit}")
    require(isinstance(payload, dict) and payload.get("type") == "file" and payload.get("encoding") == "base64",
            "Invalid upstream .version response.")
    check_version(base64.b64decode("".join(payload["content"].split()), validate=True), version)


def packaging_blobs(commit: str) -> dict:
    obj = gh_api(f"repos/{UPSTREAM}/git/commits/{commit}")
    require(isinstance(obj, dict) and obj.get("sha") == commit, "Unexpected upstream commit.")
    tree = obj["tree"]["sha"]
    require(isinstance(tree, str) and SHA.fullmatch(tree) is not None, "Invalid tree SHA.")
    payload = gh_api(f"repos/{UPSTREAM}/git/trees/{tree}")
    require(isinstance(payload, dict) and payload.get("sha") == tree
            and payload.get("truncated") is False and isinstance(payload.get("tree"), list), "Incomplete upstream tree.")
    files = {}
    for entry in payload["tree"]:
        name = entry["path"]
        if name in PACKAGING_FILES:
            require(name not in files and entry["type"] == "blob" and SHA.fullmatch(entry["sha"]) is not None,
                    "Invalid packaging file identity.")
            files[name] = entry["sha"]
    return files


def stable_release(tag: str) -> None:
    release = gh_api(f"repos/{UPSTREAM}/releases/tags/{tag}")
    require(isinstance(release, dict) and release.get("tag_name") == tag
            and release.get("draft") is False and release.get("prerelease") is False,
            "Not a stable upstream release.")


def inspect_upstream(tag: str, current: str, commit: str, tag_object: str, retained: str) -> dict:
    stable_release(tag)
    provenance = upstream_tag(tag, commit, tag_object)
    upstream_version(provenance["target_commit_sha"], canonical_version(tag))
    previous = upstream_tag(f"v{current}")
    require(previous["target_commit_sha"] == retained, "Packaged tag moved.")
    upstream_version(previous["target_commit_sha"], current)
    before, after = packaging_blobs(previous["target_commit_sha"]), packaging_blobs(provenance["target_commit_sha"])
    changes = {name: "unchanged" if before.get(name) == after.get(name) else "modified" for name in PACKAGING_FILES}
    return {**provenance, "url": source_url(provenance["target_commit_sha"]), "packaging_changes": changes}


def verify_git_archive(path: Path, commit: str, prefix: str, version: str) -> dict:
    """Read the whole gzip and tar before accepting Git's early commit-ID result."""
    try:
        with tempfile.TemporaryFile() as tar, gzip.open(path, "rb") as compressed:
            shutil.copyfileobj(compressed, tar)
            tar.seek(0)
            with tarfile.open(fileobj=tar, mode="r:") as archive:
                initial_comment = archive.pax_headers.get("comment")
                contents = {}
                for member in archive:
                    root, _, name = member.name.partition("/")
                    require(root == prefix and ".." not in name.split("/") and name not in contents,
                            "Unexpected source archive path.")
                    require(member.isfile() or member.isdir() or member.issym(), "Unexpected source file type.")
                    digest = None
                    if member.isfile():
                        with archive.extractfile(member) as stream:
                            digest = hashlib.file_digest(stream, "sha256").digest()
                    contents[name] = (member.type, member.mode, member.linkname, digest)
                require(".version" in contents and archive.getmember(f"{prefix}/.version").isfile(),
                        "Missing .version in archive.")
                check_version(archive.extractfile(f"{prefix}/.version").read(), version)
                final_comment = archive.pax_headers.get("comment")
                tar.seek(archive.offset)
                # tarfile can stop at an invalid header or EOF. Require the tar
                # terminator and zero-only padding beyond the last parsed member.
                if tar.read(1024) != bytes(1024) or any(
                    any(block) for block in iter(lambda: tar.read(65536), b"")
                ):
                    raise OverlayPolicyError("Source tar is incomplete or has invalid trailing data.")
            tar.seek(0)
            # Git intentionally reads only a prefix. A seekable file avoids SIGPIPE.
            result = subprocess.run(
                ["git", "get-tar-commit-id"], stdin=tar, capture_output=True, check=False
            )
    except (EOFError, OSError, tarfile.TarError, zlib.error) as error:
        raise OverlayPolicyError("Source gzip/tar integrity check failed.") from error
    if (
        result.returncode or result.stdout != (commit + "\n").encode("ascii")
        or initial_comment != commit or final_comment != commit
    ):
        raise OverlayPolicyError("Source tar commit ID is missing, malformed or different from discovery.")
    return contents


def source_url(tag: str) -> str:
    return f"https://github.com/{UPSTREAM}/archive/{tag}.tar.gz"


def fetch_archive(tag: str, path: Path) -> None:
    url = source_url(tag)
    result = subprocess.run(["curl", "--disable", "--fail", "--silent", "--show-error", "--location",
                             "--max-redirs", "3", "--proto", "=https", "--proto-redir", "=https",
                             "--max-time", "180", "--output", str(path), "--write-out", "%{url_effective}", url],
                            check=True, capture_output=True, text=True)
    require(result.stdout in {url, f"https://codeload.github.com/{UPSTREAM}/tar.gz/refs/tags/{tag}",
                              f"https://codeload.github.com/{UPSTREAM}/tar.gz/{tag}"}, "Unexpected archive URL.")


def download_source(tag: str, commit: str, path: Path) -> dict:
    version = canonical_version(tag)
    tagged = path.with_name(f"{tag}.tar.gz")
    fetch_archive(commit, path)
    fetch_archive(tag, tagged)
    require(verify_git_archive(path, commit, f"rmlint-{commit}", version) ==
            verify_git_archive(tagged, commit, f"rmlint-{version}", version),
            "Commit and tag archive contents differ.")
    return archive_integrity(path)


def validate_candidate(workspace: Path, distdir: Path) -> None:
    # Do not pass the GitHub token or runner credentials to package tools.
    env = {key: os.environ[key] for key in ("PATH", "HOME", "USER", "LANG", "LC_ALL", "TMPDIR", "PYTHONDONTWRITEBYTECODE") if key in os.environ}
    subprocess.run(["pmaint", "sync", "--import-masters", "."], cwd=workspace, env=env, check=True)
    subprocess.run(["pkgdev", "manifest", "--distdir", str(distdir), "app-misc/rmlint"], cwd=workspace, env=env, check=True)
    subprocess.run(["pkgcheck", "scan", "--exit", "warning,error,-UnknownCategoryDirs"], cwd=workspace, env=env, check=True)


def prepare(root: Path, tag: str, commit: str, tag_object: str, dry_run: bool, env: dict) -> None:
    base = env["GITHUB_SHA"]
    verify_checkout(root, base)
    version = canonical_version(tag)
    state = validate_overlay(root)
    current = version_text(state.current.version)
    require(parse_version(version) > parse_version(current), "Release is not newer than the packaged version.")
    require(not tag_object or bool(commit), "Tag object requires an expected commit.")
    if "/release-watcher.yml@" in env.get("GITHUB_WORKFLOW_REF", ""):
        require(bool(commit), "Watcher must provide the expected commit.")
    removed = version_text(state.fallback.version) if state.fallback else None
    retained = pinned_commit(state.current.path)
    source = inspect_upstream(tag, current, commit, tag_object, retained)
    target = source["target_commit_sha"]
    print(f"Candidate {tag} at {source['target_commit_sha']}; retain {current}")
    if dry_run:
        with Path(env["GITHUB_STEP_SUMMARY"]).open("a") as summary:
            print(f"Dry-run: remove {removed or 'nothing'}, retain {current}, add {version}.", file=summary)
            print("Source archive, pkgcore validation, artifact and Publish: not run.", file=summary)
        return
    temp = Path(env["RUNNER_TEMP"])
    workspace = temp / "rmlint-overlay"
    # Check out the verified local commit without carrying the checkout's remote or credentials.
    subprocess.run(["git", "clone", "--no-local", "--no-checkout", str(root.resolve()), str(workspace)],
                   check=True, capture_output=True)
    git(workspace, "remote", "remove", "origin")
    git(workspace, "checkout", "--detach", base)
    verify_checkout(workspace, base)
    rotation = prepare_release(workspace, parse_version(version), commit=target, dry_run=False).rotation
    require(rotation is not None, "Missing rotation.")
    require(SOURCE_URI in (workspace / ebuild(version)).read_text().splitlines(), "Unexpected SRC_URI.")
    git(workspace, "add", "-A", "--", ".", ":(exclude)metadata/md5-cache/**")
    rotation_tree = git(workspace, "write-tree").decode().strip()
    distdir = temp / "rmlint-distfiles"
    distdir.mkdir()
    path = distdir / distfile(version, target)
    integrity = download_source(tag, target, path)
    fallback = distdir / distfile(current, retained)
    previous = download_source(f"v{current}", retained, fallback)
    base_manifest = (root / MANIFEST).read_bytes()
    verify_distfile(base_manifest, fallback.name, previous)
    validate_candidate(workspace, distdir)
    require(archive_integrity(path) == integrity, "Distfile changed during pkgcore checks.")
    require(archive_integrity(fallback) == previous, "Retained distfile changed during pkgcore checks.")
    verify_manifest((workspace / MANIFEST).read_bytes(), base_manifest, path.name, fallback.name, integrity)
    source["archive"] = integrity
    # Validation may create metadata cache, but must not change the prepared files.
    for options in ((), ("--cached", rotation_tree)):
        changes = git(workspace, "diff", "--no-renames", "--name-status", "-z", *options, "--", ".",
                      ":(exclude)app-misc/rmlint/Manifest", ":(exclude)metadata/md5-cache/**")
        if changes:
            entries = changes.split(b"\0")[:-1]
            raise OverlayPolicyError(f"Validation changed prepared paths and operations: {entries!r}.")
    git(workspace, "add", "-A", "--", ".", ":(exclude)metadata/md5-cache/**")
    tree = verify_candidate_index(workspace, version, removed)
    validate_overlay(workspace)
    evidence = {"base": base, "tree": tree, "run": env["GITHUB_RUN_ID"],
                "attempt": env["GITHUB_RUN_ATTEMPT"], "tag": tag, "source": source}
    handoff = temp / "release-handoff"
    handoff.mkdir()
    (handoff / "release.json").write_text(json.dumps(evidence, indent=2) + "\n")
    (handoff / "candidate.patch").write_bytes(git(workspace, "diff", "--cached", "--binary", "--full-index", "--no-renames", "--no-ext-diff", "--no-textconv"))
    with Path(env["GITHUB_STEP_SUMMARY"]).open("a") as summary:
        summary.write(f"\nSource, rotation, Manifest and pkgcheck: passed.\n\n```json\n{json.dumps(evidence, indent=2)}\n```\n")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--repository-root", type=Path, default=Path.cwd())
    parser.add_argument("--release-tag", required=True)
    parser.add_argument("--commit", default="")
    parser.add_argument("--tag-object", default="")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    try:
        prepare(args.repository_root, args.release_tag, args.commit, args.tag_object, args.dry_run, dict(os.environ))
        return 0
    except (OverlayPolicyError, OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as error:
        print(f"Prepare failed: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
