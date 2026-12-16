# Horéveil Home Assistant 0.6.0-beta.3

Prerelease for Home Assistant Core 2026.10.0 or later. A single HACS **Integration** installation provides all four Horéveil cards. The cards read shared data from the selected installation.

| Card | What it shows |
| --- | --- |
| **Next alarm (Prochain réveil)** | The next known target time, with three layouts and options for the date, first sound and other available details. |
| **My alarms (Mes réveils)** | Shared alarms sorted by their next known occurrence. A shared alarm can appear without an occurrence. Unknown individual enablement and a covered period with no occurrence are distinct states. |
| **Horéveil schedule (Planning Horéveil)** | Occurrences grouped by target date over 1, 3, 7, 14 or 30 calendar days. A covered day with no occurrences is distinct from partial coverage or a date outside the forecast window. |
| **Horéveil overview (Synthèse Horéveil)** | Remaining occurrences today, tomorrow or over seven days, plus available receipt and validity information. A partial count is labeled as a known count. |

The cards follow the dashboard theme. A recently received forecast indicates data freshness. The phone’s connection status remains unknown.

## Update with HACS

1. Back up Home Assistant.
2. In **HACS → Horéveil → Redownload**, select **0.6.0-beta.3** from the prereleases. For a first installation, add `Moosketair/horeveil-homeassistant` as a custom **Integration** repository and choose this prerelease.
3. Restart Home Assistant with the existing Horéveil entry and pairing in place, then reload the dashboard. The Lovelace resources load automatically.
4. Edit the dashboard. Choose **Add card**, search for **Horéveil**, and select a card. Select the source phone and, where available, filter by category and alarm. Use the preview to set the title, icon, visible fields and card-specific options, then save.

The cards use forecast data shared by the paired installation. Depending on coverage and permissions, data can be unavailable, expired or withdrawn. If you roll back to **0.6.0-beta.2**, remove the cards from the affected dashboards before redownloading that version, then restart with the existing Horéveil entry.

## Fixes since beta.2

- When an absence condition specifies both an alarm and a mode, the two filters must share a compatible category. Incompatible filters can no longer confirm absence.
- Cards follow the target date even when the first sound falls on the previous day. Editor choices refresh at validity boundaries and when the page returns to the foreground.
- Catalogue data remains isolated per installation. Withdrawing sharing removes the affected data from the projection. Recorder excludes the new private `alarms` attribute on the projection sensor.

## Known network limitations

- **Core 2026.10.0.** After a full browser network interruption, Home Assistant may try to remove a notification subscription from the previous connection. Core may respond with `not_found / Subscription not found`. The rejection also occurred with a native Markdown card alone. Some trials briefly showed **Configuration error** on an immediate reload. The controlled WebSocket suspend and resume test passes.
- **Core 2026.12.0.** Interrupting the connection during a native device registry refresh produced `Connection lost` (code 3). The final test passes when the refresh completes before the interruption. This result covers that test sequence.

[Notes en français](RELEASE_0.6.0-beta.3.md) · [Qualification report in French](MACRO_LOT_05.md) · [Trigger and condition guide](ADVANCED_AUTOMATIONS.en.md)
