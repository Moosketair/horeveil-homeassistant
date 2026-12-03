# Advanced automations

The local candidate adds eight native device triggers and two device conditions. Open the automation editor, add a **Device** element, then select a Horéveil phone or category. Choose the alarm by name or by its display alias. The category device limits the alarm and mode choices to that category. Phone-wide selectors are independent and their filters are combined.

| Trigger | Time used |
| --- | --- |
| Before the scheduled alarm target time | Projected target time minus the offset. |
| Before the scheduled first sound | Projected first sound minus the offset. |
| At the scheduled alarm target time | Projected target time. |
| After the scheduled alarm target time | Projected target time plus the offset. A v2 reference can keep a previously armed deadline valid after the occurrence leaves the forecast. |
| After ringing actually starts | Confirmed normal or progressive audio start. |
| After an alarm is deliberately dismissed | Confirmation of the user’s dismissal. |
| After a confirmed snooze | Confirmation of rescheduling. |
| After the nap countdown ends | End of the countdown. |

Offsets range from zero to 24 hours with one-second precision. For a 04:00 target and a 03:45 first sound, heating 30 minutes before the target starts at 03:30 and lighting 10 minutes before first sound starts at 03:35. Use a zero offset for an immediate reaction to an accepted event. Leave **Catch-up tolerance** blank or at zero to skip missed deadlines. A positive duration up to 24 hours allows recovery when Home Assistant already knew the deadline and the sources and automation are still valid.

The conditions use alarm target time. **An alarm is scheduled within the specified time** succeeds when a valid projection contains a matching alarm. **No alarm is scheduled within the specified time** requires complete coverage for every requested source and the whole interval. With v2, a valid, complete empty forecast can prove absence. A global check needs coverage from every applicable phone. **Uncategorized** requires explicit sharing. With v1, a negative condition remains limited to an explicitly shared category and the conservative boundary 24 hours after generation.

Forecasts continue to work while the phone is asleep, within the validity of the last accepted snapshot. With v2, a signed pending or passed reference can preserve a previously armed target. A cancellation, an uncertain result or loss of sharing stops that target. A move can schedule the replacement under the same occurrence identity. With v1, removing the forecast row cancels the projected delay. Confirmed Android events have their own time limits. A late event received after its offset deadline cannot create a catch-up run. The scheduling store contains technical IDs and times and excludes alarm names. A crash after a run is reserved can lose the action. The receiver and scheduler prioritize preventing replay.

The existing triggers, calendars and sensors keep their configuration. The [v2 qualification report in French](MACRO_LOT_02_QUALIFICATION_V2.md) describes the version negotiation and compatibility tests.
