# rmlint-overlay

[Русский](README.md) | English

An independent Gentoo overlay for [rmlint](https://github.com/sahib/rmlint), a
command-line tool for finding duplicate files and other filesystem lint.
Stage 1 covers manual packaging under [Gentoo Overlay Standard v0.5](https://github.com/vovanbl411/gentoo-overlay-standard/blob/5a471980b05a351bf57b7b60e6ebf0b2a8aa46c8/STANDARD.md).
Release automation is deferred to Stage 2; adoption of the standard is not yet complete.

## Registration and installation

From the overlay checkout, the owner runs the following in a shell authorized
to edit `/etc/portage` and install packages. The snippet creates the local
repository entry (stop if it already exists), adds rmlint to `65-terminal-cli`,
and accepts `~amd64` only for this package from this overlay:

```sh
repo=$(pwd -P)
test "$(cat "$repo/profiles/repo_name")" = rmlint-overlay &&
test ! -e /etc/portage/repos.conf/rmlint-overlay.conf &&
printf '[rmlint-overlay]\nlocation = %s\nauto-sync = no\n' "$repo" \
  > /etc/portage/repos.conf/rmlint-overlay.conf &&
{ grep -qxF 'app-misc/rmlint::rmlint-overlay ~amd64' /etc/portage/package.accept_keywords/65-terminal-cli ||
  printf '%s\n' 'app-misc/rmlint::rmlint-overlay ~amd64' >> /etc/portage/package.accept_keywords/65-terminal-cli; } &&
{ grep -qxF 'app-misc/rmlint' /etc/portage/sets/65-terminal-cli ||
  printf '%s\n' 'app-misc/rmlint' >> /etc/portage/sets/65-terminal-cli; }
```

Only after registration succeeds, preview and install the single package. These
commands keep the configured binhost/source fallback; `--oneshot` does not add a
world atom. Package membership remains in `65-terminal-cli`.

```sh
emerge --pretend --verbose --oneshot app-misc/rmlint::rmlint-overlay
emerge --ask --verbose --oneshot app-misc/rmlint::rmlint-overlay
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

## Sources and manual updates

Only stable releases from the [official release page](https://github.com/sahib/rmlint/releases)
are eligible. [v2.11.0](https://github.com/sahib/rmlint/releases/tag/v2.11.0)
points to `fd20430ef830eab25b5726df8498a04d9a4b804f`. GitHub reports the
annotated tag's signature as valid. The ebuild pins the GitHub commit archive;
its archived commit ID and extracted contents were checked against the tag archive.
The Manifest pins the bytes of the commit archive, not the differently named tag archive.

For an update, confirm the official release is neither a draft nor a prerelease,
verify the tag against upstream's published provenance, resolve its full commit
SHA, and check the archive against the tag and its embedded version. Stop on any
mismatch. Update the versioned ebuild, dependency and license declarations as
needed, and both READMEs. Keep the last validated version available in Git for
rollback. Run `pkgdev manifest -d /path/to/verified-distfiles` from the overlay
root with the verified distfiles for the retained ebuilds; review Manifest changes.

## Validation and rollback

Run `pkgcheck scan --repo "$PWD" --exit warning`, `git diff --check` (also check
new files), and the Portage preview above. Build and stage the candidate in an
isolated Gentoo environment with its build dependencies. Verify `rmlint --version`,
no GUI files in the staged image, and a JSON-only scan of a temporary dataset with
a duplicate pair, a dangling symlink, and an empty directory. Check that the input
contents, links and metadata are unchanged apart from possible read access times.
The upstream pytest suite is not run by the ebuild; it needs extra test tooling.

If needed, restore the last validated overlay revision in a review checkout,
point Portage to it, and install the previous version with
`emerge --ask --oneshot '=app-misc/rmlint-<previous-version>::rmlint-overlay'`
(substitute the actual version). On the initial release there is no previous
version: remove rmlint's set and keyword entries, then review and run
`emerge --ask --depclean app-misc/rmlint`. Remove the repository entry only if
nothing else uses it.
