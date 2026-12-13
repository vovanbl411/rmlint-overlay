# rmlint-overlay

[Русский](README.md) | English

An independent Gentoo overlay for [rmlint](https://github.com/sahib/rmlint), a
command-line tool for finding duplicate files and other filesystem lint.

## Packages

<!-- rmlint-versions:start -->
| Package | Purpose |
| --- | --- |
| `app-misc/rmlint-2.11.0` | Current stable release |
<!-- rmlint-versions:end -->

`main` keeps the current and previous stable releases. Only the initial
2.11.0 may stand alone. No live ebuild or GUI package is provided.

## Adding the overlay

The main Gentoo repository is required. With permission to manage Portage,
create `/etc/portage/repos.conf/rmlint-overlay.conf` unless the repository
is already configured. The first sync clones it; subsequent syncs update it.

```ini
[rmlint-overlay]
location = /var/db/repos/rmlint-overlay
sync-type = git
sync-uri = https://github.com/vovanbl411/rmlint-overlay.git
auto-sync = yes
```

```sh
emaint sync -r rmlint-overlay
```

## Installation and USE flags

Add the following line to `package.accept_keywords`. Preview the plan, check
the version and repository, then confirm installation. This adds rmlint to world.

```text
app-misc/rmlint::rmlint-overlay ~amd64
```

```sh
emerge --pretend --verbose app-misc/rmlint::rmlint-overlay
emerge --ask app-misc/rmlint::rmlint-overlay
```

## CLI configuration

`~amd64`, with no package USE flags. Includes the CLI, man page, translations,
JSON output/replay, and upstream Linux support such as FIEMAP, xattrs, mount
probing and Btrfs where supported. Shredder and its GUI dependencies are not
included. Use `man rmlint` to select scan types and outputs. A diagnostic scan
can write only JSON to a path outside the input tree:

```sh
report=$(mktemp /tmp/rmlint-report.XXXXXX) &&
rmlint --types=duplicates,badlinks,emptydirs -o "json:$report" /path/to/scan
```

Inspect results before acting. Do not execute generated cleanup scripts or
request xattr writes/clears in a diagnostic scan.

## Updates and rollback

Sync again and review the installation plan before upgrading. To roll back,
substitute the previous version from the table; `--oneshot` leaves world alone.

```sh
emerge --ask --oneshot '=app-misc/rmlint-<previous-version>::rmlint-overlay'
```

If no fallback exists, restore a known-good overlay checkout or review removal
with `emerge --ask --depclean app-misc/rmlint` after removing the world entry.

## Validation and maintenance

Only [official stable releases](https://github.com/sahib/rmlint/releases) with
verified annotated tags are eligible. The ebuild pins the full commit SHA;
Manifest covers the commit archive, not the differently named tag archive.
For manual updates follow the same [source and rotation checks](docs/AUTOMATION.en.md)
and [CI, isolated CLI tests and recovery](docs/CI_AND_SECURITY.en.md).
