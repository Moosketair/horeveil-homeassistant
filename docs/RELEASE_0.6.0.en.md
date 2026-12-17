# Horéveil Home Assistant 0.6.0

Stable release for Home Assistant Core 2026.10.0 or later. It has the same behavior as 0.6.0-beta.3. A single HACS **Integration** installation provides all four Horéveil cards. The cards read shared data from the selected installation.

| Card | What it shows |
| --- | --- |
| **Next alarm (Prochain réveil)** | The next known target time, with three layouts and options for the date, first sound and other available details. |
| **My alarms (Mes réveils)** | Shared alarms sorted by their next known occurrence. A shared alarm can appear without an occurrence. Unknown individual enablement and a covered period with no occurrence are distinct states. |
| **Horéveil schedule (Planning Horéveil)** | Occurrences grouped by target date over 1, 3, 7, 14 or 30 calendar days. A covered day with no occurrences is distinct from partial coverage or a date outside the forecast window. |
| **Horéveil overview (Synthèse Horéveil)** | Remaining occurrences today, tomorrow or over seven days, plus available receipt and validity information. A partial count is labeled as a known count. |

The cards follow the dashboard theme. A recently received forecast indicates data freshness. The phone’s connection status remains unknown.

## Update with HACS

1. Back up Home Assistant.
2. From **0.4.0** or **0.6.0-beta.3**, open **HACS → Horéveil → Redownload** and explicitly select **0.6.0**. HACS 2.0.5 may prioritize a prerelease when prereleases are shown. If the option is available, turn off prerelease visibility to return to the stable channel. For a first installation, add `Moosketair/horeveil-homeassistant` as a custom **Integration** repository and choose **0.6.0**.
3. Restart Home Assistant with your existing Horéveil entry, pairings, entities, automations and dashboard configuration in place. Reload the dashboard. The Lovelace resources load automatically.
4. To add a card, edit the dashboard. Choose **Add card**, search for **Horéveil**, and select a card. Select the source phone and, where available, filter by category and alarm. Use the preview to set the title, icon, visible fields and card-specific options, then save.

After restarting, check your existing pairing, calendar, automations and cards with shared data. Depending on coverage and permissions, data can be unavailable, expired or withdrawn. To roll back to **0.4.0**, save a copy of the card configuration and remove the cards from the affected dashboards before redownloading that version. **0.6.0-beta.3** uses the same cards if you roll back to that version.

## Since the 0.4.0 stable release

- The integration receives real-time events over the signed HTTPS connection. Later releases added device triggers, state and mode sensors, and per-category calendars. [Real-time events in French](RELEASE_0.5.0-beta.1.md) · [Mode sensors](RELEASE_0.5.2-beta.3.en.md)
- Advanced automations use forecast targets or actual events. V2 coverage can retain a delayed action while its deadline remains valid. The absence condition requires the shared scope to cover the full window. [Advanced automations](RELEASE_0.5.3-beta.1.en.md) · [Trigger and condition guide](ADVANCED_AUTOMATIONS.en.md)
- Local diagnostics and alarm selectors were improved. The 0.6 series removed the experimental Companion control probes and clarified native triggers, including the trigger for normal or progressive ringing. [Diagnostics](RELEASE_0.5.4-beta.1.en.md) · [Selectors](RELEASE_0.5.4-beta.2.en.md) · [Consolidation](RELEASE_0.6.0-beta.1.en.md) · [Native triggers](RELEASE_0.6.0-beta.2.en.md)
- Beta.3 added the Lovelace cards and fixed absence conditions with incompatible filters. [Beta.3 release notes](RELEASE_0.6.0-beta.3.en.md)

## Fixes since beta.2

- When an absence condition specifies both an alarm and a mode, the two filters must share a compatible category. Incompatible filters can no longer confirm absence.
- Cards follow the target date even when the first sound falls on the previous day. Editor choices refresh at validity boundaries and when the page returns to the foreground.
- Catalogue data remains isolated per installation. Withdrawing sharing removes the affected data from the projection. Recorder excludes the new private `alarms` attribute on the projection sensor.

## Known network limitations

- **Core 2026.10.0.** After a full browser network interruption, Home Assistant may try to remove a notification subscription from the previous connection. Core may respond with `not_found / Subscription not found`. The rejection also occurred with a native Markdown card alone. Some trials briefly showed **Configuration error** on an immediate reload. The controlled WebSocket suspend and resume test passes.
- **Core 2026.12.0.** Interrupting the connection during a native device registry refresh produced `Connection lost` (code 3). The final test passes when the refresh completes before the interruption. This result covers that test sequence.

[Notes en français](RELEASE_0.6.0.md) · [Qualification report in French](MACRO_LOT_05.md) · [Trigger and condition guide](ADVANCED_AUTOMATIONS.en.md)
