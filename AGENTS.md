# Maintaining rmlint-overlay

- Use [Gentoo Overlay Standard v0.5](https://github.com/vovanbl411/gentoo-overlay-standard/blob/5a471980b05a351bf57b7b60e6ebf0b2a8aa46c8/STANDARD.md),
  the official [rmlint releases](https://github.com/sahib/rmlint/releases), the
  selected upstream source, and current Gentoo eclasses as sources of truth.
- Work only in this overlay. Keep it independent and CLI-only. Update both
  READMEs together. Stage 1 is manual; release automation is deferred to Stage 2.
- Verify the release tag, full commit SHA and source archive before generating
  the Manifest. Check the candidate with pkgcheck, Portage resolution, and an
  isolated build and CLI smoke test where available. Review the final diff and
  whitespace. Report skipped checks separately from passes.
- Do not use privileges or change other overlays or active system configuration.
  The owner reviews the candidate and controls signed commits and publication.
