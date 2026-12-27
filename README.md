# AI Tools Usage Tracker

[![CI](https://github.com/mohitkale/ai-tools-usage-tracker/actions/workflows/ci.yml/badge.svg)](https://github.com/mohitkale/ai-tools-usage-tracker/actions/workflows/ci.yml)
[![License](https://img.shields.io/badge/license-Apache--2.0-blue.svg)](LICENSE)

**One local-first desktop widget for your AI coding usage, quotas, and reset
times.**

Track Claude Code, Codex, Grok Build (formerly Cursor), GitHub Copilot CLI,
Devin, and Antigravity across macOS, Windows, and Linux. No telemetry. Existing credentials are never
copied into or stored by the tracker.

<p align="center">
  <img
    src="docs/assets/dashboard.png"
    alt="AI Tools Usage Tracker showing synthetic Cursor, Claude Code, and Codex quota data"
    width="940"
  />
</p>

<p align="center">
  <em>The real application in its offline demo mode with synthetic data. Taken before Cursor was renamed Grok Build.</em>
</p>

If this saves you from checking six different usage screens,
[star the repository](https://github.com/mohitkale/ai-tools-usage-tracker)
and [request the provider](https://github.com/mohitkale/ai-tools-usage-tracker/issues/new?template=provider_request.yml)
you want supported next.

[Quick start](#quick-start) ·
[Supported providers](#supported-providers) ·
[Privacy model](#privacy-by-design) ·
[Project status](#project-status)

> **Source preview:** the source is ready for review and compatibility testing.
> Public binary downloads are not available while signing, notarization, and
> release-supply-chain work is completed.

## Why this exists

Every AI coding tool reports usage differently. Some expose rolling quota
windows, some show spend, and others provide only local counters or cached
credits. Checking several dashboards interrupts the work those tools are meant
to accelerate.

AI Tools Usage Tracker brings the available signals into one compact,
always-on-top view without sending your activity to another analytics service.

## Who is this for?

- Developers using several AI coding assistants.
- Teams comparing quotas across subscriptions.
- Heavy AI-tool users who regularly hit rolling limits.
- Privacy-conscious users who do not want another hosted analytics dashboard.

## What it gives you

- One dashboard for multiple AI coding tools.
- Usage, remaining allowance, and reset times where the provider exposes them.
- Clear Live, Local, Cached, and Unavailable states.
- A single-row compact mode sized to the enabled providers.
- Explicit permission controls for each provider.
- Local normalized snapshots only—never raw provider responses.
- Full keyboard control. See [Accessibility](docs/accessibility.md) for shortcuts
  and known limits.
- No telemetry, analytics, remote configuration, or automatic updates.

## Supported providers

| Provider | What the tracker can show | Availability |
| --- | --- | --- |
| Claude Code | 5-hour and 7-day limits, spend limit, or session context | Live, through the status line |
| Codex | 5-hour, 7-day, and other rolling limits, or spend limit | Live |
| Antigravity | 5-hour and weekly quota for Gemini and Claude/GPT models | Live, experimental |
| Grok Build (formerly Cursor) | Spend, first-party and other models, reset time | Live, experimental |
| Devin | Daily and weekly quota, included messages | Cached, experimental |
| GitHub Copilot CLI | AI credits used on this device | Local, experimental |

Every provider is off until you explicitly enable it.

**Experimental** means the provider does not fully document the data we read, so
an update on their side can break the card. When that happens the card shows an
error or no data, not a wrong number.

<details>
<summary><strong>Data sources, official documentation, and limits</strong></summary>

Last checked against the official documentation on 27 December 2026.

| Provider | Exact source | Official documentation | Limits |
| --- | --- | --- | --- |
| Claude Code | Status-line JSON | [Status line](https://code.claude.com/docs/en/statusline) | Needs Claude Code. Claude Desktop chats do not provide it |
| Codex | Local `codex app-server` process | [App server](https://learn.chatgpt.com/docs/app-server) | Per-model limits are not shown |
| Antigravity | `agy usage --json` | [`agy usage`](https://antigravity.google/docs/cli/commands/usage/) documents the command, not its JSON | Needs `agy` 1.5.28 or later, signed in with a Google account. API keys have no quota to show |
| Grok Build (formerly Cursor) | The desktop app's own usage request | None for individual accounts | Reads one existing access token, only after you opt in |
| Devin | The plan record in the desktop app's local database | [Quota](https://docs.devin.ai/desktop/accounts/quota) documents the limits, not the record | Updates only when Devin starts |
| GitHub Copilot CLI | Totals from the CLI's local database | [Config directory](https://docs.github.com/en/copilot/reference/copilot-cli-reference/cli-config-dir-reference) documents the file, not its tables | Shows use on this device, not what is left on the account |

Data older than 30 minutes is marked **Cached**.
[Provider data verification](docs/data-verification.md) says what has and has
not been tested against a real account.

</details>

## Quick start

### Requirements

- Python 3.11 or newer
- Tk support

### macOS

```bash
git clone https://github.com/mohitkale/ai-tools-usage-tracker.git
cd ai-tools-usage-tracker
python3 scripts/usage_widget.py
```

This command runs the source version for the current session. It does **not**
build an app bundle, install the app, or add it to Login Items.

If a Homebrew Python installation does not include Tk, install the matching
`python-tk@<version>` formula.

#### Build, install, and start automatically on macOS

Create the app bundle and copy it to a stable location:

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements-build.txt
.venv/bin/python scripts/build_app.py
ditto "dist/AI Usage Tracker.app" "/Applications/AI Usage Tracker.app"
```

Quit the running app before replacing its installed bundle.

Register the installed bundle as a macOS Login Item:

```bash
osascript \
  -e 'tell application "System Events"' \
  -e 'try' \
  -e 'delete login item "AI Usage Tracker"' \
  -e 'end try' \
  -e 'make login item at end with properties {path:"/Applications/AI Usage Tracker.app", hidden:false}' \
  -e 'end tell'
```

Launch the installed copy immediately with:

```bash
open "/Applications/AI Usage Tracker.app"
```

macOS may ask Terminal for permission to manage Login Items. You can verify the
entry under **System Settings → General → Login Items**.

The Login Item stores an absolute path. Future builds in `dist/` do not
automatically replace the installed copy. After rebuilding, run the `ditto`
command again; because the Login Item continues to point to the same
`/Applications/AI Usage Tracker.app` path, it does not need to be registered
again.

To remove automatic startup:

```bash
osascript -e 'tell application "System Events" to delete login item "AI Usage Tracker"'
```

### Windows

```powershell
git clone https://github.com/mohitkale/ai-tools-usage-tracker.git
cd ai-tools-usage-tracker
py scripts\usage_widget.py
```

The official Python installers for Windows normally include Tk.

### Ubuntu

```bash
sudo apt install python3-tk
git clone https://github.com/mohitkale/ai-tools-usage-tracker.git
cd ai-tools-usage-tracker
python3 scripts/usage_widget.py
```

The first launch connects to nothing. Open **Settings**, review the permission
requested by each provider, and enable only the tools you want to track.

### Try it without connecting anything

```bash
python3 scripts/usage_widget.py --demo
```

Demo mode renders synthetic in-memory data. It cannot read provider files,
start provider processes, use the network, or save settings.

### Explicit permissions

Every provider is disabled by default. The Settings screen explains the exact
files, processes, or network access requested before a provider is enabled.

<p align="center">
  <img
    src="docs/assets/settings.png"
    alt="Provider settings explaining the access requested by each integration"
    width="700"
  />
</p>

### If a provider shows no data

| Provider | Check |
| --- | --- |
| Claude Code | Choose **Configure** on the card, then send a prompt in Claude Code |
| Codex | Run `codex` once and sign in |
| Antigravity | Run `agy --version` (1.5.28 or later) and `agy login --status` |
| Grok Build | Open the app and sign in |
| Devin | Restart the Devin desktop app |
| GitHub Copilot CLI | Send a prompt in Copilot CLI |

Still stuck? Open **Settings → Copy diagnostics** and paste the result into a
[bug report](https://github.com/mohitkale/ai-tools-usage-tracker/issues/new?template=bug_report.yml).
It contains no usage figures, account details, tokens, or file paths.

## Detailed and compact modes

Use the minus button to switch to a draggable single-row provider strip; use
plus to restore the detailed view. Compact mode keeps only provider balances,
expand, and close controls visible. Its width adapts to the enabled providers.
The main widget uses the same frameless behavior on macOS, Windows, and Linux.

<p align="center">
  <img
    src="docs/assets/dashboard-compact.png"
    alt="Compact AI Tools Usage Tracker window showing remaining Cursor, Claude Code, and Codex allowance"
    width="676"
  />
</p>

The walkthrough below moves from the detailed dashboard to compact mode and
then to the explicit provider-permission screen.

<p align="center">
  <img
    src="docs/assets/demo.gif"
    alt="AI Tools Usage Tracker showing detailed usage, compact mode, and explicit provider permissions with synthetic data"
    width="720"
  />
</p>

## Privacy by design

<p align="center">
  <img
    src="docs/assets/privacy-architecture.svg"
    alt="Privacy architecture from installed AI tools through permission-controlled adapters and normalized local storage to the desktop widget"
    width="1000"
  />
</p>

- All providers are default-deny.
- Permissions are scoped per provider; enabling one grants nothing to another.
- The tracker does not enumerate an operating-system keychain, credential
  manager, browser storage, or home directory.
- Existing provider credentials are never copied into tracker settings.
- Raw provider payloads are ephemeral and never stored.
- Network destinations are adapter-specific allowlists; cross-host redirects
  are rejected.
- Logs and errors are tested against synthetic credential canaries.

Read [SECURITY.md](SECURITY.md), the
[threat model](docs/threat-model.md), and the
[widget data-flow documentation](docs/widget-security.md) for the complete
contract.

## Project status

| Area | Status |
| --- | --- |
| Source publication | Ready |
| macOS, Windows, and Ubuntu test suites | Passing in CI |
| Windows and Ubuntu packaged smoke tests | Passing in CI |
| macOS tester DMG | Available to build locally; ad-hoc signed |
| Public binary release | Blocked on signing, notarization, and remaining supply-chain gates |

The current version is intended for source-based compatibility testing. Do not
redistribute CI bundles or local tester builds as official releases. See the
[release-readiness audit](docs/security-audit.md) and [roadmap](ROADMAP.md).

## Contributing

Bug reports, documentation improvements, platform testing, and carefully
scoped provider work are welcome. Start with
[CONTRIBUTING.md](CONTRIBUTING.md) and read the security rules before proposing
a provider integration. [Provider adapters](docs/provider-adapters.md) explains
how to add one.

## Independent project

AI Tools Usage Tracker is an independent open-source project. It is not
affiliated with, endorsed by, or sponsored by Grok Build, Cursor,
OpenAI, Anthropic, GitHub, Devin, or Google. Provider names are used only for compatibility
identification. See the [trademark policy](docs/trademarks.md).

## Technical documentation

- [Collector CLI](docs/collector-cli.md)
- [Provider adapters](docs/provider-adapters.md)
- [Provider data verification](docs/data-verification.md)
- [Accessibility](docs/accessibility.md)
- [Demo and screenshot capture](docs/demo-capture.md)
- [Packaging and release status](docs/security-audit.md)
- [Security policy](SECURITY.md)
- [Threat model](docs/threat-model.md)

## License

The project source is licensed under the
[Apache License 2.0](LICENSE). Dependency and redistribution notices are in
[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
