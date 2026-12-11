# Horéveil Home Assistant 0.6.0-alpha.1

Experimental prerelease for milestone 04.1, intended solely to evaluate Companion transport. Requires Home Assistant Core 2026.10.0 or later.

## Enable the test

Open Horéveil in HACS, choose **Redownload**, and select **0.6.0-alpha.1**. The test is disabled by default. Add the key to the existing block in `configuration.yaml`, then restart Home Assistant.

```yaml
horeveil:
  companion_probe: true
```

Keep the existing signed HTTPS pairing and sharing settings. The daily Horéveil 2.7.4 build 2 APK is expected to keep working with this integration. To receive a test ping, use the Horéveil 2.7.4 build 2 `companionDebug` candidate (revision `e416513281b2`) and the official Home Assistant Companion app on the same phone.

In **Developer Tools → Actions**, choose **Test Companion transport** (`horeveil.companion_probe`). Set `pairing_id` to the identifier shown in the Horéveil panel and `notify_service` to that phone’s `notify.mobile_app_…` action.

The ping performs no alarm control and does not change alarms, categories, or modes. Companion handoff, HTTPS fetch, and signed confirmation are separate stages. Signed confirmation is required to establish end-to-end success.

## Qualification limits

In verified deep Doze on an API 37 emulator, Companion Local Push delivered all three signals in each condition. The signed HTTPS exchange completed in 0 of 3 trials without a battery optimization exemption and 1 of 3 with an exemption. This is insufficient to guarantee reliability, even with the battery setting set to **Unrestricted**. Physical testing on the Galaxy S25+ and remote push qualification remain pending.

## Roll back to 0.5.4-beta.2

Remove `companion_probe: true` from `configuration.yaml` and retain the other settings. In HACS, choose **Redownload**, select **0.5.4-beta.2**, and restart Home Assistant. Keep existing pairing, sharing settings, and persistent data. Verify a normal signed exchange and the next scheduled alarm.
