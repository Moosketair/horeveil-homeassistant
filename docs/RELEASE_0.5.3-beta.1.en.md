# Horéveil for Home Assistant 0.5.3-beta.1

This prerelease adds eight triggers and two conditions in the native automation editor. It requires Home Assistant Core 2026.10.0 or later.

- The four forecast triggers use the scheduled target or first sound. The four confirmed event triggers respond to ringing, deliberate dismissal, snoozing or the end of the nap countdown.
- With signed v2 forecasts, a previously armed action can survive removal of a past target from the forecast. Cancellation, rescheduling and removal of sharing invalidate the old deadline. Catch-up for a known deadline is optional and can be set for up to 24 hours.
- A complete empty v2 forecast can prove absence when every requested phone and source covers the whole window. Uncategorized alarms are included when that source is explicitly shared.
- Older Android apps continue to send v1 forecasts. A v1 delayed action needs the occurrence to remain in the latest valid forecast. The v1 absence condition requires an explicitly shared category and waits until 24 hours after forecast generation.

In the native editor, choose the phone or category device, then filter by alarm and mode. Select the alarm by name. Offsets range from 0 to 24 hours with one-second precision. A blank or zero tolerance skips missed deadlines. A positive tolerance allows catch-up when Home Assistant already knew the deadline and it remains valid.

Home Assistant schedules forecast actions while the phone sleeps as long as the signed projection is valid. The positive condition requires a matching occurrence. The negative condition requires coverage for the entire window. A missing, expired, or incomplete forecast cannot prove absence.

The original global calendar and the category calendars coexist. Select just the calendars you want to display in Home Assistant’s Calendar view to avoid visual duplicates.

The new Android APK passed physical backward-compatibility testing with the previous beta. Galaxy S25+ testing of the new triggers and conditions with 0.5.3-beta.1 is still pending.

[Advanced automation guide](ADVANCED_AUTOMATIONS.en.md) · [v2 qualification report in French](MACRO_LOT_02_QUALIFICATION_V2.md) · [Notes de version en français](RELEASE_0.5.3-beta.1.md)
