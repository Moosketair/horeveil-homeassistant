# Horéveil Home Assistant 0.5.2-beta.2

[Français](RELEASE_0.5.2-beta.2.md)

This prerelease requires **Home Assistant 2026.10.0 or later**. The state entities use a Horéveil APK that supports `horeveil_state` v1, including the 01.S Android Debug build **2.7.4 build 2**, revision `4c2087459586`.

## Fixes

- **Selected mode** displays **None** when the last confirmed category configuration contains no selection. Automations still use `none`. A selected mode keeps its UUID and, when name sharing is enabled, its custom name in `mode_name`. Mode filtering and configuration availability have their own states.
- **Next absence end** shows the earliest end time among currently active absences. When absences overlap, this time may pass while another absence remains active. The timestamp is the exclusive end of the calendar period in the phone’s time zone. The next absence sensor shows the start of a future period.

When upgrading, keep the existing Horéveil entry, pairing and automations. Both sensors retain their identifiers and state values. [Setup and features introduced in beta 1](RELEASE_0.5.2-beta.1.en.md)
