# Widget security boundary

## Default behavior

The desktop widget starts with every provider disabled. Before the user enables
a provider, opening the widget does not read a provider database or credential,
start a provider process, or make a provider network request.

The Settings dialog and the per-card Connect confirmation are the permission
boundary. Both explain an adapter's access before enabling it and store only
these non-sensitive preferences:

- Enabled provider identifiers.
- Refresh interval.
- Always-on-top preference.
- Settings schema version.

The settings file is size-bounded, rejects symlinks and non-regular files, and
uses user-only directory and file permissions on POSIX systems. It never stores
tokens, cookies, account details, usage responses, paths, or provider payloads.

## Setup diagnostics

**Settings → Copy diagnostics** puts a short setup report on the clipboard. The
app does not send or save it. Every value is a fixed word, a version number, or
a boolean; see [collector-cli.md](collector-cli.md#setup-diagnostics). Demo mode
reports preferences only and does not look at provider files.

## Refresh behavior

Enabled collectors run on background daemon threads. UI updates pass only the
normalized `ProviderSnapshot` fields through an in-memory queue. Refreshes do
not persist Grok Build, Codex, GitHub, Devin, or Antigravity responses. Claude uses
the already-normalized local snapshot produced by its explicit status-line
capture hook.

Unexpected collector exceptions are replaced with a generic `Needs attention`
status. Exception messages, response bodies, local paths, and account metadata
are not rendered. Disabling a provider prevents future scheduled collection;
results from an in-flight refresh are discarded if the provider was disabled
before it completed.

Reviewed provider failures may be mapped by exact match to static troubleshooting
text. Unrecognized exception content is always replaced with generic guidance;
raw exception messages are never passed through to the interface.

## Provider-specific access

- **Claude Code:** reads only the normalized app-owned snapshot. With explicit
  confirmation, the widget adds its capture command only when no status line
  exists; unrelated settings are preserved and raw status JSON is not retained.
  Claude Desktop Chat does not expose this payload, so the widget does not read
  its chats, cookies, credentials, or other local state.
- **Codex:** starts the reviewed official local app-server with analytics
  disabled. Codex retains control of its own authentication.
- **Grok Build (formerly Cursor):** reads only `cursorAuth/accessToken` from the
  app's SQLite state in
  read-only/query-only mode and sends an empty usage request only to the pinned
  `api2.cursor.sh` endpoint.
- **GitHub Copilot:** opens only `~/.copilot/session-store.db` in SQLite
  read-only/query-only mode and selects `COUNT(*)`, `SUM(total_nano_aiu)`, and
  `MAX(created_at)` from `assistant_usage_events`. It does not select prompt
  text, session identifiers, model names, token counts, logs, configuration, or
  credentials. The result is local Copilot CLI consumption, not an account plan
  balance, and the widget performs no GitHub network request. The event-table
  schema is undocumented, so this adapter is classified as private and
  experimental.
- **Devin:** selects only the values of the
  `windsurf.reactSettings.cachedPlanInfoData` plan records, or the older
  `windsurf.settings.cachedPlanInfo`, from Devin's local SQLite database in
  read-only/query-only mode. Record keys, auth rows, and session rows are not
  selected.
- **Antigravity:** starts the official local `agy` CLI with fixed arguments to
  read its quota report. The CLI retains control of its own authentication, no
  prompt is sent, and no Antigravity file or database is opened.

No adapter enumerates the operating-system keychain. The widget has no
telemetry, crash uploader, remote configuration, automatic update client, or
third-party service connection.

## Packaging boundary

The runtime application uses Python's standard library, including Tkinter,
SQLite, TLS, and HTTP support. PyInstaller is used only during packaging and is
not imported by the running application. Its default one-folder output makes
the bundled files easier to inventory than a self-extracting one-file build.

Builds are platform-specific. CI packages and smoke-tests Windows and Ubuntu,
but public binary releases still require dependency hash locks, artifact
checksums, an SBOM, and the target platform's signing process.
