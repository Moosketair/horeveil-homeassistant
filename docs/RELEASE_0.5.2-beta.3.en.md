# Horéveil Home Assistant 0.5.2-beta.3

[Français](RELEASE_0.5.2-beta.3.md)

This prerelease requires **Home Assistant 2026.10.0 or later**. The state entities remain compatible with APKs that support `horeveil_state` v1, including Android revision `4c2087459586` from 01.S.

- **Selected mode** is a new, visible sensor for each category. It shows the shared name, **None** when the category has no selection, or **Name not shared** when a selected mode is reported without a name. The sensor is unavailable when the configuration is unavailable. A mode can remain selected while mode filtering is off.
- **Selected mode ID** is the existing sensor. Its identifiers, UUIDs and the `none` state remain available to existing automations. New registry entries for the ID sensor are hidden and enabled. Existing entries keep their visibility and customizations. To hide an existing ID sensor, turn off **Visible** in its entity settings and leave it enabled.

Shared names may appear in Activity and History according to the instance’s Recorder configuration and retention. When Home Assistant receives a projection that withdraws name sharing, the current sensor stops showing the previous name. Previously recorded names remain subject to the instance’s retention policy.

A mode named “None” can have the same headline as no selection. Home Assistant may also display literal names such as `unknown`, `unavailable`, `no_mode_selected` and `mode_name_not_shared` as special or translated states. The raw name is kept. The `mode_name` attribute gives the literal name, and `selection_status` distinguishes a named selection, a selection without a shared name and no selection.

When upgrading, keep the existing entry and pairing. [Beta 2 release notes](RELEASE_0.5.2-beta.2.en.md)
