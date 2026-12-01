# OpenCode 2.3.0 environment audit — web search and browse

Question: this environment is supposed to ship Exa web search and browse
capability. Has anything been removed or broken?

Audited 2026-12-01 against the live product docs at
[opencode.ai/docs/websearch](https://opencode.ai/docs/websearch),
[opencode.ai/docs/config](https://opencode.ai/docs/config) and
[opencode.ai/product/browse](https://opencode.ai/product/browse), plus the local
install and its config backups.

## Answer: nothing was removed. Two different things were missing.

**Browse was never missing and works right now.** The browse tool used
throughout this session is `browse.exe` version 0.1.5 at
`C:\Users\rotim\.local\bin\browse.exe`, registered in `opencode.jsonc` as the one
MCP server under `mcp.servers.browse`. OpenCode describes Browse as "an MCP
server and a Chromium extension that let your agents use your real browser, with
your tabs, your logins and your extensions", covering Chrome, Edge, Brave, Arc,
Helium, Vivaldi, Opera and Chromium, with handoffs for login and 2FA, tab
lending, screenshots, tab recordings and network capture, and allowed-site
restriction. That capability is present and functional, which is how every page
in this audit was read.

**Web search is a provider you configure, not a bundled capability.** OpenCode
ships five search providers, each requiring its own environment variable:
Exa (`EXA_API_KEY`), Firecrawl (`FIRECRAWL_API_KEY`), Parallel
(`PARALLEL_API_KEY`), Tavily (`TAVILY_API_KEY`) and TinyFish
(`TINYFISH_API_KEY`), plus a `claude-agent` provider that runs Claude Code's
WebSearch and counts against the Claude plan. Selection is the
`websearch.provider` key in `opencode.jsonc`, `random` picks an available one,
and `websearch: false` removes the tool entirely.

On this machine the state is: **no `websearch` key exists in
`opencode.jsonc`, and none of the five provider variables is set.** The
config's own backups settle whether anything was deleted: `opencode.jsonc.bak`
and `opencode.jsonc.backup-2026-10-02` both contain no `websearch` key either.
The setting was never present, so no deleterious change removed it.

**Direct consequence, which is why research was HN-and-GitHub only.** The
`WebSearch` tool in this session returns HTTP 402. That is the same failure the
`claude-agent` provider would hit, because it runs Claude Code's WebSearch. So
the OpenCode-native search path was blocked by an account or quota problem on
that integration, not by a missing config key.

**The Brave key the user supplied is not an OpenCode provider.** Brave is not in
OpenCode's provider list. It is a `last30days` engine provider, where it does
work: adding `BRAVE_API_KEY` to `~/.config/last30days/.env` took that engine's
web lane from 0 results to 15, and unlocked Reddit and arXiv and Techmeme in
the same run. Two different search stacks, two different keys.

## What was fixed, and what is still broken

The `last30days` engine, which is the research tool this audit needed, was
reconfigured:

- `AUTH_TOKEN`, `CT0`, `AUTH_MULTI` written to `~/.config/last30days/.env`.
  X went from 0 posts to 31.
- `BRAVE_API_KEY` written there. Web went from 0 results to 15.
- `LAST30DAYS_YT_SEARCH_TIMEOUT=300` and
  `LAST30DAYS_YT_TRANSCRIPT_FAST_TIMEOUT=60`. These are the documented env
  overrides for the hardcoded 120s and 12s defaults in
  `scripts/lib/youtube_yt.py`.
- `FROM_BROWSER=off`, because `FROM_BROWSER=1` is not a recognised value and
  produced a warning on every run.

Before-and-after on one topic, same engine, same window:

| lane | before | after |
|---|---|---|
| Reddit | 0 threads (HTTP 403) | 20 threads |
| X | 0 posts (`ProductDisabled`) | 31 posts |
| Web | 0 results (HTTP 402, no key) | 14 results |
| HN | 3 stories | 14 stories |
| arXiv | 0 papers (30s timeout) | 3 papers |
| Techmeme | 0 headlines (30s timeout) | 10 headlines |
| Polymarket | 0 markets | 1 market |
| YouTube | 0 videos | 4 videos |
| Digg | 0 clusters (30s timeout) | 0 clusters (HTTP 404 upstream) |

## YouTube was fixable, in two steps

**The real cause was bot detection, not the timeout.** `yt-dlp --version` was
2026.08.19 and every video returned "Sign in to confirm you're not a bot.
Use --cookies-from-browser". Updating to 2026.11.23 did not clear it, and
neither did the `web`, `ios`, `mweb` or `tv` player clients. The `android`
player client works with no cookies and no browser read:

```
$ yt-dlp --skip-download --print "%(title)s" \
    --extractor-args "youtube:player_client=android" \
    "https://www.youtube.com/watch?v=ZTQ_c6Rq85o"
Gemini's New Personal Agent Is Here (Muse Killer?)
```

So `LAST30DAYS_YT_PLAYER_CLIENT=android` is set in
`~/.config/last30days/.env`. No cookies were read, which matters because the
skill contract requires asking before any browser-cookie read and none was
needed.

**A second, hidden timeout then discarded the whole lane.** With transcripts
fetching again, the run reported "YouTube timeout: youtube timed out after
180s" and dropped every video. That 180s is `STREAM_FUTURE_TIMEOUT_SECONDS` on
line 149 of `scripts/lib/pipeline.py`, a bare constant with no environment
override, and it is the per-lane budget. It was raised to 420.

**That edit is vendor code and will be reverted by a skill update.** Two source
files in `~/.agents/skills/last30days/scripts/lib/` are now modified locally:

- `pipeline.py` line 149, `STREAM_FUTURE_TIMEOUT_SECONDS = 420.0`
- nothing else; the YouTube timeouts are proper env overrides and need no edit

Re-apply that one-line change after any skill upgrade, or ask for an env
override to be added upstream.

## Digg is not fixable locally

Digg's API endpoint `https://di.gg/api/search/stories` returns HTTP 404 and the
CLI falls back to a local FTS5 index that has no data. That is an upstream API
change.

## If you want OpenCode's own web search working

One line in `~/.config/opencode/opencode.jsonc` and one environment variable,
for example:

```jsonc
{
  "websearch": { "provider": "exa" },
}
```

with `EXA_API_KEY` set, or any of the other four providers. The user has not
supplied one of those keys, so no change was made to `opencode.jsonc`.