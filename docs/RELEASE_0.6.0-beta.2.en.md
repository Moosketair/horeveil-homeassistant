# Horéveil Home Assistant 0.6.0-beta.2

Prerelease for Home Assistant Core 2026.10.0 or later.

- Choose **When an alarm starts ringing** for normal or progressive ringing.
  At zero offset, the automation runs when the eligible Android signal arrives.
  Both specific triggers keep their existing scope.
- Trigger labels distinguish the scheduled target time, the scheduled first
  sound, and the actual start event. They also clarify dismissal, snooze,
  reminder, skip, nap events, and mode changes. The delayed variants indicate
  that their offset is optional.
- The device editor shows categories when several are available. When it
  knows the selected category, it limits the alarm and mode choices to that
  scope. Saved references that fall outside that category or become
  unavailable remain editable. After changing the category, save and reopen the
  automation to refresh the lists.
- Help text explains which deadlines catch-up can recover and the forecast
  coverage needed to confirm that no alarm is scheduled within the shared scope.

Existing automations keep their IDs, filters, and behavior. Android 2.7.4 build
2, revision `43c042debda2`, continues to work with its existing pairing.

## Update and check

Back up Home Assistant. In **HACS → Horéveil → Redownload**, choose
**0.6.0-beta.2** from the prereleases and restart with the existing Horéveil
entry. After updating, create a test automation with **When an alarm starts
ringing** at zero offset. Check for one run from a normal alarm and one from a
progressive alarm. Confirm that your existing specific rule still responds only
to its ringing type. Try filtering by category and check that withdrawing
sharing makes the reference unavailable.

To roll back, redownload **0.6.0-beta.1** and restart with the existing Horéveil
entry.

[Trigger and condition guide](ADVANCED_AUTOMATIONS.en.md)
