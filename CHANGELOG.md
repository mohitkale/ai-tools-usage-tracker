# Changelog

All notable changes to this project will be documented in this file.

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).
The package remains a source preview; no public binary release has been
published.

## [Unreleased]

## [0.2.0] - 2026-08-06

### Changed

- Hide native window chrome before the widget is first shown, display the app
  version in the custom header, reduce the header control size, and preserve
  the saved always-on-top level after frameless window remaps.
- Use the concise `AI Usage` title in both display modes and remove the
  space-constrained last-updated text from the header.
- Move the title and smaller controls into a slim compact-mode footer so the
  minimized view is focused almost entirely on the provider grid.
- Collapse compact mode into one draggable provider row with adaptive width,
  retaining only expand and close controls.
- Move quota reset information beside provider names to eliminate the mostly
  empty final line in expanded cards.

## [0.1.0] - 2026-07-24

### Added

- Offline in-memory demo mode with synthetic data for every supported provider.
- Authentic detailed, compact, and provider-settings product assets.
- Product-led onboarding, roadmap, community templates, and contributor guides.
- Privacy architecture and dedicated collector, capture, and trademark
  documentation.

### Changed

- Reframed the README around the user problem, supported providers, and quick
  start.
- Replaced personal window branding with the project name.
- Updated data-verification and release-readiness documentation to match the
  current widget and successful CI packaging runs.

### Security

- Demo mode cannot read provider files, launch provider processes, access the
  network, or persist settings.

[Unreleased]: https://github.com/mohitkale/ai-tools-usage-tracker/compare/v0.2.0...HEAD
[0.2.0]: https://github.com/mohitkale/ai-tools-usage-tracker/compare/v0.1.0...v0.2.0
[0.1.0]: https://github.com/mohitkale/ai-tools-usage-tracker/releases/tag/v0.1.0
