"""Policy helpers for the two-version rmlint overlay."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path


Version = tuple[int, int, int]
EBUILD_PATTERN = re.compile(r"^rmlint-(\d+)\.(\d+)\.(\d+)\.ebuild$")
VERSION_BLOCK_PATTERN = re.compile(
    r"(?P<start><!-- rmlint-versions:start -->)"
    r".*?"
    r"(?P<end><!-- rmlint-versions:end -->)",
    re.DOTALL,
)
README_VERSION_PATTERN = re.compile(r"`app-misc/rmlint-(\d+\.\d+\.\d+)`")
README_PATHS = ("README.md", "README.en.md")
README_TABLE_LABELS = {
    "README.md": (
        "Пакет",
        "Назначение",
        "Текущий стабильный релиз",
        "Предыдущая версия для отката",
    ),
    "README.en.md": (
        "Package",
        "Purpose",
        "Current stable release",
        "Previous release for rollback",
    ),
}


class OverlayPolicyError(RuntimeError):
    """Raised when the overlay does not satisfy its release policy."""


@dataclass(frozen=True, order=True)
class StableEbuild:
    """A stable ebuild and its parsed version."""

    version: Version
    path: Path


@dataclass(frozen=True)
class OverlayState:
    """The stable ebuild set required on the main branch."""

    fallback: StableEbuild | None
    current: StableEbuild


def parse_version(value: str) -> Version:
    """Parse a strict X.Y.Z version string."""
    match = re.fullmatch(r"(\d+)\.(\d+)\.(\d+)", value)
    if match is None:
        raise OverlayPolicyError(f"Not a stable rmlint version: {value}.")
    return tuple(map(int, match.groups()))


def version_text(version: Version) -> str:
    """Return a Version tuple in ebuild filename form."""
    return ".".join(map(str, version))


def stable_ebuilds(repository_root: Path) -> list[StableEbuild]:
    """Return only ebuilds whose names use the strict stable version format."""
    package_dir = repository_root / "app-misc" / "rmlint"
    ebuilds = []
    for path in package_dir.glob("rmlint-*.ebuild"):
        match = EBUILD_PATTERN.fullmatch(path.name)
        if match is not None:
            ebuilds.append(StableEbuild(tuple(map(int, match.groups())), path))
    return sorted(ebuilds)


def overlay_state(repository_root: Path) -> OverlayState:
    """Validate the two-version policy and return fallback/current ebuilds."""
    ebuilds = stable_ebuilds(repository_root)
    if len(ebuilds) != 2 and not (len(ebuilds) == 1 and ebuilds[0].version == (2, 11, 0)):
        raise OverlayPolicyError(
            "Expected two stable rmlint ebuilds (only 2.11.0 may stand alone), "
            f"found {len(ebuilds)}."
        )
    # stable_ebuilds() сортирует семантические версии, поэтому этот порядок
    # задаёт политику двух версий и не зависит от порядка обхода файловой системы.
    return OverlayState(fallback=ebuilds[0] if len(ebuilds) == 2 else None, current=ebuilds[-1])


def rendered_version_block(state: OverlayState, readme_name: str) -> str:
    """Render the version table for a supported localized README."""
    labels = README_TABLE_LABELS.get(readme_name)
    if labels is None:
        raise OverlayPolicyError(f"Unsupported localized README: {readme_name}.")
    rows = ["<!-- rmlint-versions:start -->", f"| {labels[0]} | {labels[1]} |", "| --- | --- |"]
    for item, label in zip((state.current, state.fallback), labels[2:]):
        if item:
            rows.append(f"| `app-misc/rmlint-{version_text(item.version)}` | {label} |")
    return "\n".join([*rows, "<!-- rmlint-versions:end -->"])


def readme_matches_state(readme_path: Path, state: OverlayState) -> bool:
    """Check that the dedicated README version table matches the ebuild pair."""
    matches = list(VERSION_BLOCK_PATTERN.finditer(readme_path.read_text(encoding="utf-8")))
    return len(matches) == 1 and README_VERSION_PATTERN.findall(matches[0].group()) == [
        version_text(item.version) for item in (state.current, state.fallback) if item
    ]


def validate_overlay(repository_root: Path) -> OverlayState:
    """Validate the ebuild policy and localized README version tables."""
    state = overlay_state(repository_root)
    for readme_name in README_PATHS:
        readme_path = repository_root / readme_name
        if not readme_matches_state(readme_path, state):
            raise OverlayPolicyError(
                f"{readme_name} does not match the current/fallback rmlint ebuilds."
            )
    return state


def update_readme_versions(readme_path: Path, state: OverlayState) -> None:
    """Replace the dedicated README version table with the supplied state."""
    text = readme_path.read_text(encoding="utf-8")
    replacement, count = VERSION_BLOCK_PATTERN.subn(
        rendered_version_block(state, readme_path.name), text
    )
    if count != 1:
        raise OverlayPolicyError(
            "README.md must contain exactly one rmlint version table."
        )
    readme_path.write_text(replacement, encoding="utf-8")
