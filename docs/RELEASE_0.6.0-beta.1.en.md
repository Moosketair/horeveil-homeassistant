# Horéveil Home Assistant 0.6.0-beta.1

Prerelease for Home Assistant Core 2026.10.0 or later.

- Existing signed HTTPS pairings, legacy webhooks, calendars, catalogs,
  states, forecasts, and automations continue to work. Sharing and withdrawal
  rules are preserved.
- The experimental Companion control probes introduced in 0.6.0-alpha.1
  have been removed. The `horeveil.companion_probe` YAML option is ignored
  and logs a warning at startup. Remove that option from
  `configuration.yaml` and remove the `horeveil` block if it is empty.
  Disable experimental automations that call `horeveil.companion_probe`
  or `horeveil.companion_probe_result`.
- Android 2.7.4 build 2, revision `43c042debda2`, remains compatible with
  the supported flows. Updating the integration requires no Android
  migration or new pairing.

## Update or roll back

Back up Home Assistant. In **HACS → Horéveil**, choose **Redownload**, then
**Need a different version?** and select **0.6.0-beta.1** from the
prereleases. Restart Home Assistant and keep the existing Horéveil entry and
pairing.

To roll back, use the same menu to redownload your previous version
(`0.5.4-beta.2` or `0.6.0-alpha.1`), then restart. Keep
`companion_probe` out of the YAML when returning to the alpha so that its
probes stay disabled. An in-place rollback preserves the configuration and
pairing. Keep the backup in case the configuration needs to be restored.

## Post-update checks

Use a shared test alarm to check that the calendar, states, and forecasts
update. Exercise an existing event automation and an advanced trigger, then
check their traces. Withdraw the alarm's sharing, verify that Home Assistant
removes the shared data, restore sharing, and check that the same target
returns. If you use a legacy webhook, verify that a delivery still triggers
the expected flow.
