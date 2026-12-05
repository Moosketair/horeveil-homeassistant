# Horéveil diagnostics in Home Assistant

[Guide en français](GUIDE_DIAGNOSTICS.md)

Horéveil records local observations when it receives a message, validates data or schedules a trigger. The last successful exchange is a timestamped observation. It provides no live reachability signal for a sleeping phone. Failures observed only on Android are unknown to Home Assistant.

## Read and download

Sign in as an administrator. Go to **Settings → Devices & services → Horéveil**, open the receiver entry’s **⋮** menu and select **Download diagnostics**. Open the downloaded JSON and read the `data` section.

Diagnostic sensors show calendar and state receipt times, forecast validity and expiry, and the number of armed advanced deadlines. The existing **Horéveil Events** entity shows the last observed native publication during the current session. The Horéveil panel shows the last reported app version when the phone provides metadata.

The report distinguishes a request observed by Home Assistant, a successful result produced by the receiver and a persisted projection. A duplicate can update the last communication time while the original projection receipt time stays the same. Android can lose an acknowledgement while the corresponding revision remains stored in Home Assistant.

Capabilities in a signed status response describe what the server offers. The received schema version establishes what the client actually sent. Forecasts can be valid, expired, awaiting their coverage start, unshared or of unknown coverage. An absent projection leaves its status unknown.

Events have distinct receive, acknowledgement and native publication observations. A trigger handed off by Horéveil has reached Home Assistant. Open the automation trace to see what happened to its actions.

## Report contents and retention

The report can contain timestamps, result and event types, protocol versions, HTTP status, revision, consent generation, sequence number, deadline reference time, offset and counts. Source aliases are local to each export. Failures before authentication appear at instance scope. Horéveil omits names, full identifiers, signed bodies and their hashes, keys, tokens, private URLs and detailed absence data. The download also includes Core’s standard diagnostic envelope. Review the complete file before sharing it. Recorder handles explicitly shared names under its own configuration.

The journal retains up to **4,096 rows**, **5 MB** in total and **seven rolling days**. Short bursts of identical observations are combined. The row limit may evict older observations sooner. Cleanup runs automatically while Core is running and resumes on startup. Writes are batched. An abrupt shutdown may lose recent in-memory observations. The journal and its maintenance operate locally.

For an isolated test, compare the UTC timestamps and event types in the Android and Home Assistant logs. Android export aliases and Home Assistant event sequence numbers provide no shared exact correlation key.

## Clear

Open **Developer tools → Actions** as an administrator. Run **Clear diagnostic journal** (`horeveil.clear_diagnostic_journal`). This erases the journal for every Horéveil entry on the instance. New observations are recorded as they arrive. Projections, associations, consents, acknowledgements, pending deadlines and deduplication data remain in their functional stores.
