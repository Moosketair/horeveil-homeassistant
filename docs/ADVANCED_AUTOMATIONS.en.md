# Advanced automations

Open the automation editor, add a **Device** trigger or condition, then select a Horéveil phone or category. The category device limits choices when you open the form. Saved automations keep their trigger type. If you change the device, check the trigger type selected by the editor.

Phone-wide filters are combined, and the lists name the category when they offer several. When changing the category on the phone device, save and reopen the automation to refresh its lists. A saved reference remains in the configuration if it becomes incompatible or unavailable.

| Trigger | Time used |
| --- | --- |
| Before the scheduled alarm target time | Projected target time minus the offset. |
| Before the alarm's scheduled first sound | Projected first sound minus the offset. |
| At the scheduled alarm target time | Projected target time. |
| After the scheduled alarm target time | Projected target time plus the offset. A v2 reference can keep a previously armed deadline valid after the occurrence leaves the forecast. |
| When an alarm starts ringing | Confirmed normal or progressive audio start. |
| When an alarm starts ringing (normal only) | Confirmed normal audio start only. |
| When an alarm starts ringing (progressive only) | Confirmed progressive audio start only. |
| After you dismiss a ringing alarm, with an optional delay | Confirmation of the user’s dismissal. |
| After you snooze a ringing alarm, with an optional delay | Confirmation of rescheduling. |
| After the nap countdown ends, with an optional delay | End of the countdown. |

Choose **When an alarm starts ringing** with a zero offset to react as soon as either start signal arrives. Each eligible start also matches one of the specific triggers. Choose the trigger that fits your intent to avoid two runs in the same automation. Dismissal, snooze, and nap completion each offer an immediate trigger and a version with an optional delay. The reminder, skip, nap start, nap cancellation, and mode change each have their own event.

Offsets range from zero to 24 hours with one-second precision. For a 04:00 target and a 03:45 first sound, heating 30 minutes before the target starts at 03:30 and lighting 10 minutes before first sound starts at 03:35. Leave catch-up blank or at zero to disable it. A positive duration up to 24 hours allows recovery when Home Assistant already knew the deadline and the sources and automation are still valid. It does not extend the arrival window for Android events.

The conditions use alarm target time. **An alarm is scheduled within the search window** succeeds when a valid projection contains a matching alarm. **The forecast confirms no alarm is scheduled within the window** requires current and complete coverage for every requested source and the whole interval. With v2, a valid, complete empty forecast can prove absence. A global check needs coverage from every applicable phone. **Uncategorized** requires explicit sharing. With v1, a negative condition remains limited to an explicitly shared category and the conservative boundary 24 hours after generation.

To check for no alarm in a category, choose its Horéveil category device. On the phone device, combining an alarm and a mode from different categories without choosing a category yields no matching occurrences. The negative condition can then succeed with a complete forecast even if that alarm is scheduled in its own category.

Shared alarms in the catalog can be selectable even if they are disabled or have no scheduled occurrence. A saved reference that is no longer shared or visible in the selected scope can appear as **Unavailable** without showing its former name.

Forecasts continue to work while the phone is asleep, within the validity of the last accepted snapshot. With v2, a signed pending or passed reference can preserve a previously armed target. A cancellation, an uncertain result or loss of sharing stops that target. A move can schedule the replacement under the same occurrence identity. With v1, removing the forecast row cancels the projected delay. Confirmed Android events have their own time limits. A late event received after its offset deadline cannot create a catch-up run. The scheduling store contains technical IDs and times and excludes alarm names. A crash after a run is reserved can lose the action. The receiver and scheduler prioritize preventing replay.

The existing triggers, calendars and sensors keep their configuration. The [v2 qualification report in French](MACRO_LOT_02_QUALIFICATION_V2.md) describes the version negotiation and compatibility tests.
