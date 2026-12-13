# Appliance reminders

Both blueprints work independently on Home Assistant 2026.11 or newer. They read sensors and send reminders. They issue no appliance commands.

| Blueprint | Quick import | Source |
| --- | --- | --- |
| Laundry pickup | [Import laundry](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fgithub.com%2F3backup%2Fha-household-blueprints%2Fblob%2Fmain%2Fblueprints%2Fautomation%2Fhousehold%2Flaundry_reminder.yaml) | [YAML](../blueprints/automation/household/laundry_reminder.yaml) |
| Dishwasher supplies | [Import supplies](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fgithub.com%2F3backup%2Fha-household-blueprints%2Fblob%2Fmain%2Fblueprints%2Fautomation%2Fhousehold%2Fdishwasher_supplies.yaml) | [YAML](../blueprints/automation/household/dishwasher_supplies.yaml) |

## First setup

1. Check the raw values for your sensors in **Developer Tools → States**. The state shown on a dashboard may be translated.
2. In **Settings → Devices & services → Helpers**, create a separate **Text** helper per automation. Leave the initial value unset so the [helper restores its previous value](https://www.home-assistant.io/integrations/input_text/). Use minimum length 0, maximum 40 or greater and no pattern. Never share this helper between appliances.
3. Import the file above and select **Create automation**. Choose your sensors, helper and language. The default delivery is a persistent Home Assistant notification. English and Polish are included. Save the automation.

## Laundry pickup

Choose a status sensor that reports both a running state and a distinct successful completion state. Defaults are `run` and `finished`. You can change both. The door contact must report `on` or `open` when open and `off` or `closed` when closed. For an optional dashboard acknowledgement, create a [Button helper](https://www.home-assistant.io/integrations/input_button/) and select it in the blueprint.

A cycle observed running arms the reminder. A pause (`pause` or `paused`) or loss of the status signal preserves that observation. Other intermediate states cancel it. A finish without an observed run is ignored. Avoid sensors that return to the same idle state after success and cancellation.

| Example | What happens |
| --- | --- |
| 14:00, successful finish with door closed | The first reminder is due at 15:00. |
| 15:00, still closed | The reminder appears on the next minute check. |
| 15:20, still closed | The message updates. Repeat every 20 minutes by default. |
| The door opens, a new run starts or the pickup button is pressed | Stop this reminder and dismiss its default notification. Button presses are checked within a minute. |

For a quick trial, use test sensors, set a one-minute delay and simulate a run followed by a finish. Open the test contact and check that reminders stop. A closed door reported after a sensor outage can lead to another reminder. An opening that happened entirely during the outage is invisible. The pickup button can end that reminder.

## Dishwasher supplies

Select two distinct, continuous shortage indicators. One reports low salt, the other low rinse aid. Use a template binary sensor to normalize other state names. Momentary refill events cannot tell you whether supplies remain low.

| Raw state | Result |
| --- | --- |
| `on`, `present`, `low` | Send a reminder for that supply if due. |
| `off`, `absent`, `normal`, `ok` | After ten uninterrupted minutes of normal readings, clear the warning and rearm. |
| Anything else, including unavailable | Preserve the timer without sending or clearing. |

Each warning has its own clock and notification. The first alert is immediate and repeats every 24 hours by default. Dismissing a notification leaves the sensor in control. A brief normal reading during a restart cannot by itself reset the alert.

For a trial, set both test indicators to low. Set only salt back to normal. After ten minutes and the next check, the rinse aid warning should remain.

## Custom delivery

Replace the default action with a short notification action. Use `{{ laundry_message }}` or `{{ supply_message }}` as its body. The dishwasher also provides `{{ supply_kind }}` with value `salt` or `rinse`. To verify delivery, check the trace and the receiving device. The blueprints dismiss only their own Home Assistant notification IDs. External delivery and saving the timestamp are separate operations. A failed action can be retried on the next check. A restart during delivery may cause a duplicate. Avoid long delays, stop actions and changes to the helper in custom actions.

The tests run inside Home Assistant with simulated appliances and a local delivery recorder. Verify your actual sensor states and chosen delivery channel before relying on the reminders.
