# Horéveil Home Assistant 0.5.4-beta.2

Prerelease for milestone 03.S. Requires Home Assistant Core 2026.10.0 or later.

## Fixes

- Advanced time-based triggers and conditions list shared alarms even when disabled or when the forecast contains no occurrence for them. A valid, empty forecast also lets you configure these rules.
- Existing IDs and saved references are preserved. A withdrawn reference is shown as “Unavailable”. A negative condition requires the explicitly selected references to remain available and the forecast to cover the full window.
- Choices respect phone consent and sharing scopes. An alarm without a forecast occurrence must be present in the authorized catalog and within the forecast scope. Catalog entries for uncategorized alarms require an explicit uncategorized source in the v2 forecast.

Selecting a disabled alarm creates no occurrence or trigger firing. The scheduler is unchanged. No new APK or Android migration is required.

## Journal and verification

The `handed_off` counter groups identical observations within five minutes. Testing found no unexpected duplicate handoffs. The two handoffs observed during physical testing could not be attributed individually. Check the automation trace for the outcome of actions after handoff to Home Assistant.

For a focused check, select a disabled alarm in a rule with a 60-second lead and in both forecast conditions. Enable the alarm and verify one handoff and the action in the trace using the same rule. Withdraw the applicable sharing permissions, then check that the alarm disappears from new choices and that the saved rule keeps its “Unavailable” reference.
