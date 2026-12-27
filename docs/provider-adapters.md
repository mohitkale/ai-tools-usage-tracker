# Provider adapters

An adapter reads one provider's usage and returns it in the project's own
format. The interface is in
[`adapters.py`](../src/ai_usage_tracker/adapters.py). It is internal to this
repository: adapters are reviewed and merged here, not loaded as plugins.

## The interface

```python
@dataclass(frozen=True, slots=True)
class ProviderAdapter:
    id: str
    read: Callable[[], ProviderSnapshot]
    explain: Callable[[Exception], SafeError | None] | None = None
```

| Field | Contract |
| --- | --- |
| `id` | Matches the id in `config/providers.json` |
| `read` | Takes no arguments and returns a `ProviderSnapshot` with the same id, or raises. Runs on a background thread, only after the user enables the provider |
| `explain` | Optional. Turns a known exception into fixed text. Return `None` for anything else |

`read` must:

- open only the paths, processes, and hosts declared in the manifest;
- open local databases read-only and select exact records;
- limit the size of everything it reads and the time it can take;
- return `NO_DATA` or raise when a value is missing or has the wrong type, and
  never guess a number;
- keep tokens, account details, prompts, and provider-supplied text out of the
  snapshot and out of exception messages.

The widget shows a generic message for every exception that `explain` does not
handle. It never shows exception text.

## The snapshot

`ProviderSnapshot` and `QuotaWindow` are in
[`model.py`](../src/ai_usage_tracker/model.py) and validate their values.

| `QuotaWindow` field | Meaning |
| --- | --- |
| `label` | Fixed text chosen by the adapter. About 13 characters fit beside the bar |
| `unit` | `percent`, `currency_cents`, `ai_credits`, `credits`, or `count` |
| `used`, `limit`, `remaining` | Amounts in that unit. Leave out what the provider does not report |
| `used_percent` | 0 to 100. Draws the bar |
| `resets_at` | Time with a timezone |

Set `collected_at` to the time the provider measured the usage, not the time the
file was read. Data older than 30 minutes is shown as **Cached**. Put the most
important window first, because compact view shows only that one.

## Providers that push

Claude Code sends its usage to a status-line command. There is nothing to call,
so it is not in `ADAPTERS`. `--claude-capture` stores a normalized snapshot and
the widget reads that. Use the same route for a provider with a similar hook,
and add its id to `PUSH_PROVIDERS`.

## Add a provider

1. Open a [provider request](https://github.com/mohitkale/ai-tools-usage-tracker/issues/new?template=provider_request.yml)
   and link the official documentation for the data source.
2. Declare every path, process, host, and permission in `config/providers.json`,
   with `enabled_by_default` set to `false`.
3. Write the reader and parser in `src/ai_usage_tracker/providers/`.
4. Add it to `ADAPTERS`, and its id to `SUPPORTED_PROVIDERS` in
   `widget_settings.py`.
5. Add its name, description, summary, color, and mark to the tables at the top
   of `widget.py`. The description is what users agree to, so it must say what
   is read, started, and contacted.
6. Add a synthetic snapshot to `fixtures.py` for demo mode.
7. Test the parser with synthetic data, including wrong types, oversized input,
   and planted `CANARY_SECRET` values.
8. Describe the source and its limits in
   [data-verification.md](data-verification.md) and
   [widget-security.md](widget-security.md).

If an existing adapter starts to need more access, also make users opt in again.

[`tests/test_adapters.py`](../tests/test_adapters.py) checks steps 2 and 4 to 6
for every provider. It also checks that a missing provider reports no usage and
that exception text stays off the screen.
