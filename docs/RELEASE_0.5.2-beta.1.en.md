# Horéveil Home Assistant 0.5.2-beta.1

[Français](RELEASE_0.5.2-beta.1.md)

This prerelease requires **Home Assistant 2026.10.0 or later**. The new state entities require Horéveil for Android **2.7.4 build 2**, embedded revision `2412162f3346`, or a version that supports `horeveil_state` v1. The Android version number alone does not identify a compatible APK. Older Android versions keep the calendar, event and catalogue features they already support.

## What’s new

- **Per category** · enabled state, mode filtering and manually selected mode, next predicted alarm with its target and first sound times, confirmed ringing, and snooze deadlines.
- **Per phone** · next predicted alarm, nap and its phase, current and upcoming planned absences, last state sync and an optional custom phone name. A name entered in the Home Assistant device registry takes precedence.
- **Category calendars** · read-only forecasts for the next 60 calendar days for shared categories. Entries use the first sound time, which can precede the target time for a gradual alarm. The global calendar keeps its own destination.

## Getting started

1. Use a [signed direct HTTPS pairing](../README.md#synchronisation-directe). In the Home Assistant **Horéveil** panel, choose the entry that receives events and states for your phone.
2. On Android, open **Settings → Automations → Home Assistant** and find the card for states and category calendars. Turn on the options you want and select the categories to share. All new sharing options, including the phone name and other labels, start off on both new and upgraded installations.
3. Open the Horéveil devices and the native calendar in Home Assistant. Keep your existing entry and pairing when upgrading.

The new state projection uses the signed direct connection. Legacy webhooks remain available for the features they already support.

## State freshness and recovery

Ringing, snooze and nap states become unavailable within five minutes of generation, or sooner at their own deadlines. Forecasts and absences have separate expiry dates. Configuration entities retain the last received values and their generation time.

Once Android exhausts its retries, restarting Home Assistant alone may leave the sync waiting. Restoring Android network connectivity can restart it automatically. Use the availability refresh button (**Actualiser la disponibilité** in French) in the Android card to restart it manually. Physical-device testing and Android power measurements are still pending.

[Prerelease installation guide in French](GUIDE_EVENEMENTS_TEMPS_REEL.md#installer-la-préversion) · [Projection protocol in French](ETATS_HOME_ASSISTANT_V1.md)
