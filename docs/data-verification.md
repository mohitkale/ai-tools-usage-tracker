# Collector data verification

## UI data contract

An available provider snapshot supplied to the desktop UI must include:

- Stable provider identifier and display label.
- Status and source classification.
- UTC collection time for freshness display.
- At least one labeled quota window.
- A percentage, used value, or remaining value.
- Reset time and window duration when exposed by the provider.

The UI handles absent reset times and providers that report only consumption or
remaining credits rather than a percentage.

Run the deterministic contract check with:

```bash
python3 scripts/usage_probe.py --pretty verify-fixtures
```

## Verified adapters

### Claude Code

The parser follows Anthropic's official status-line payload: `rate_limits`
contains `five_hour` and `seven_day` windows with `used_percentage` and
`resets_at`. The parser is covered with synthetic fixtures because obtaining a
live payload requires the user to explicitly configure a Claude status-line
command. It reads the payload from stdin and has no credential or network
permission.

Anthropic supplies `rate_limits` only to eligible Claude.ai subscribers after
an API response. When that object is absent, the adapter uses the official
`context_window.used_percentage` field and labels it `Session context`; it does
not misrepresent session context as an account allowance. Claude Code is not
included in the free Claude.ai plan, and Claude Desktop Chat does not emit this
status-line payload.

Behind a Claude apps gateway, `rate_limits.spend_limit` replaces those windows.
The adapter shows its percentage, capped at 100, and the dollar amounts when
Claude supplies both of them.

The `claude-capture` command can serve as that status-line target. It writes one
normalized snapshot atomically with user-only permissions and prints a short
status-line summary. It does not retain the incoming payload. The widget can add
the capture command after confirmation. The installer uses an atomic user-only
file update, preserves unrelated settings, and refuses to replace an existing
status line or follow a settings symlink.


### Codex

The local probe was exercised against the installed official Codex app-server.
It successfully returned an available quota snapshot containing a usage
percentage, rolling-window duration, and reset time. Live values were observed
only in process output and were not written to this repository.

The adapter:

- Starts Codex directly without a shell.
- Uses JSONL over local stdio, not a listening socket.
- Disables app-server analytics.
- Does not read `auth.json` or request authentication tokens.
- Discards initialization metadata, notifications, plan information, balances,
  reset-credit identifiers, and raw responses.
- Returns only the normalized snapshot.
- Reads the spend limit in `individualLimit` when Codex reports one. An
  uncapped account shows the amount spent without a percentage.

Per-model limits (`rateLimitsByLimitId`) are not shown yet.

The method is experimental in Codex, so schema changes must fail closed and be
covered by new fixtures before release.

### Grok Build (formerly Cursor)

[Cursor became Grok Build](https://grok.com/news/cursor-is-now-grok-build) on
30 November 2026. The
[data folder is still `Cursor`](https://docs.grok.com/build/agents-window/enterprise/endpoint-security)
and the service still uses `cursor.sh`, so the adapter and its `cursor` id are
unchanged. The two usage pools are now called
[first-party and other models](https://docs.grok.com/build/agents-window/help/models-and-usage/usage-limits);
they were Auto and API. The renamed app has not been checked with a live
account.

Before the rename, the private, default-disabled adapter was exercised against
the installed Cursor desktop client and returned an available billing-cycle
snapshot with a total-usage amount, its total/Auto/API percentages, window
duration, and reset time. Live values were observed only in process output and
were not written to this repository.

The adapter:

- Requires `--allow-private-cursor-session` before reading any credential.
- Opens only the app's `User/globalStorage/state.vscdb` in SQLite read-only and
  query-only modes.
- Selects only the exact `cursorAuth/accessToken` key; it does not read the
  refresh token, profile, conversations, prompts, or source code.
- Sends an empty protobuf request only to the official `api2.cursor.sh` host
  and does not follow redirects.
- Parses only billing-cycle, plan-usage, and spend-limit numeric fields from a
  size-bounded response.
- Does not print, persist, log, or include the token or raw response in errors.

This RPC is the interface used by the installed desktop application, but
it is undocumented. The adapter therefore remains experimental and disabled by
default; a schema or authentication change must fail closed.

### GitHub Copilot

The installed official Copilot CLI was verified to record exact numeric
AI-credit values in `~/.copilot/session-store.db`. The adapter opens that
database read-only/query-only and runs one aggregate query over
`assistant_usage_events`: `COUNT(*)`, `SUM(total_nano_aiu)`, and
`MAX(created_at)`. It never selects prompt text, session identifiers, model
names, token counts, logs, configuration, or credentials.

The live probe on this machine returned one normalized local usage value after
a Copilot CLI prompt. It does not claim to be the user's remaining plan balance:
Copilot CLI's account `/usage` view is interactive, and no reviewed
non-interactive individual-account quota interface is used by this project.
Because the event-table schema is not documented by GitHub, this remains a
default-disabled private-state adapter even though the database belongs to the
official CLI.

### Devin

Devin documents its [per-user data folder](https://docs.devin.ai/desktop/devin-desktop-faq)
and its [daily and weekly quota](https://docs.devin.ai/desktop/accounts/quota),
but not the record that caches the quota. Several independent open-source
clients report that current releases store it as
`windsurf.reactSettings.cachedPlanInfoData:<account>` with flat fields. The
adapter reads that record first and falls back to the older
`windsurf.settings.cachedPlanInfo`.

- The key contains an account identifier. It is matched, never selected.
- With several accounts, the plan that ends last is shown.
- Only quota percentages, message counts, and reset times are read. `-1` means
  "not applicable" and is skipped, as is any window whose reset has passed.
- Devin writes the record when the app starts, so the card always says
  **Cached**. Restart Devin to refresh it.

The current layout is covered by synthetic fixtures only and has not been
checked against a live account. The schema remains private and experimental.

### Antigravity

Google documents [`agy usage`](https://antigravity.google/docs/cli/commands/usage/)
for checking model quota from a script. It was added in CLI 1.5.22. The adapter
requires 1.5.28, which added `agy login --status` and
[stopped reporting a missing count as zero](https://github.com/google-antigravity/antigravity-cli/blob/main/CHANGELOG.md).

The adapter:

- Starts `agy` directly without a shell, with closed stdin, discarded stderr,
  a private temporary working directory, and a minimal environment.
- Checks the version and sign-in state first, so a refresh never opens a
  browser sign-in.
- Discards the CLI log, which can name the signed-in account.
- Labels rows from reviewed limit identifiers, not from text in the report.
- Skips limits marked `disabled` and limits without a reported value.

Google documents the command but not the JSON layout. The parser therefore
follows the layout that several independent open-source clients read, is covered
by synthetic fixtures only, and has **not** been exercised against a live
account. It stays experimental and fails closed on anything unexpected.

Earlier versions read a model-credit value from the desktop app's private
database. That reader was removed: credits are now an optional overage balance
and the quota itself was never in that record.
