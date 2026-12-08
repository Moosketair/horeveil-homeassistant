# Horéveil Home Assistant 0.5.4-beta.1

Horéveil adds a local diagnostic journal and diagnostic sensors for forecast validity and advanced triggers. Administrators can download a report from the standard Home Assistant integration entry menu and clear the journal in **Developer tools → Actions**.

The report distinguishes requests observed by the receiver, confirmed projections and triggers handed off to Home Assistant. The journal retains up to seven rolling days and 5 MB. Existing calendar, webhook, pairing, event and automation contracts and identifiers are preserved. The minimum Core version remains **2026.10.0**.

New diagnostic sensors are `calendar_forecast_until`, `advanced_pending`, `state_forecast_validity`, and `state_forecast_until`. Existing sensors `calendar_received_at`, `calendar_freshness`, and `state_received_at` join the Diagnostic category. The redacted local journal records receipts, rejections, acknowledgements, event publications, and scheduling decisions. A trigger handoff indicates that Home Assistant received the trigger. The automation trace shows the outcome of its actions.

The qualified Android APK, 2.7.4 build 2, revision `1abdf301500e`, retries transient errors automatically. Six HTTP 403 responses to signed status requests suspend automatic status requests while preserving the pairing and any pending withdrawal. Once the HTTP path is restored, use **Test connection** or **Retry synchronization**. A valid active status re-enables the necessary work.

Older clients retain their existing contracts, including v1 projections. The signed calendar was confirmed with the previous Android APK. Its catalogue and event testing remained partial because of a test harness incompatibility. Suspension after six refusals requires the corrected Android APK.

Galaxy S25+ testing and more than 48 hours of battery observation were favorable for Android. Battery use varies with operating conditions. Physical testing with this Home Assistant prerelease is still pending.

[Diagnostics and privacy guide](DIAGNOSTICS.en.md) · [Notes en français](RELEASE_0.5.4-beta.1.md)
