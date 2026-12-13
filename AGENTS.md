# Maintaining rmlint-overlay

## Sources of truth and scope

- Follow [Gentoo Overlay Standard v0.6](https://github.com/vovanbl411/gentoo-overlay-standard/blob/6873ecfe3765c95a1d258d8f0f32f8048b2b50b2/STANDARD.md),
  the accepted `main` tree, [official releases](https://github.com/sahib/rmlint/releases),
  selected upstream source and current Gentoo eclasses.
- Work only in this independent overlay. Keep `app-misc/rmlint` CLI-only,
  EAPI 8, `~amd64`. Retain current and previous stable releases (only the
  initial 2.11.0 may stand alone). Keep both language versions in sync.
- Seek owner approval for changes beyond routine rotation, including source,
  dependency, license, build or retention policy, automation and GitHub settings.
  Never use privileges or change active configuration or other overlays.

## Automation and verification

- Keep policy and release logic in the [local scripts](docs/AUTOMATION.en.md#source-map),
  orchestration in `.github/workflows/` and focused offline tests in `tests/`.
- Verify stable release, signed tag, full SHA and matching archives before
  generating Manifest. Follow [local checks](docs/AUTOMATION.en.md#local-checks),
  review the complete diff including new files and check whitespace.
- For package updates verify Portage resolution, isolated build and CLI smoke
  tests on the exact candidate. Report skipped checks separately from passes.
- Only trusted Publish may create a candidate branch and Draft PR. Never
  overwrite a branch or bypass CI. The owner controls recovery, signed commits,
  [acceptance](docs/CI_AND_SECURITY.en.md#owner-acceptance) and merge.
