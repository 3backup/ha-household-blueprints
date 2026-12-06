# Leave a window open overnight

If a window is still open at night, Home Assistant sends one quiet question to a Telegram group. A household member can tap **Yes, for tonight**. Everyone sees the confirmation and the reminder is muted until the night ends. The automation reads the contact sensor and never operates the window.

![Simulated conversation. The window has been open an hour. One person confirms and the group's message changes to muted until morning.](night-window-demo.gif)

## Set it up

1. Install the [Telegram bot integration](https://www.home-assistant.io/integrations/telegram_bot/), allow your group chat and enable **Polling** or **Webhooks** for incoming button presses. The Broadcast configuration cannot receive them. Keep the bot token in Home Assistant.
2. In **Settings → Devices & services → Helpers**, create a **Text** helper with a length limit of at least 40 characters. Leave its initial value unset so Home Assistant can restore the last state. Use a separate helper for each automation instance. [How text helpers restore state](https://www.home-assistant.io/integrations/input_text/)
3. Import the [overnight window blueprint](../blueprints/automation/household/night_window.yaml) through **Settings → Automations & scenes → Blueprints → Import blueprint**, using the public GitHub file URL. For offline installation copy the file to `config/blueprints/automation/household/night_window.yaml` and reload automations. Select **Create automation**.
4. Choose the window contact, helper and Telegram bot. The contact must report `on` when open and `off` when closed. Optionally select bridge availability sensors that report `on` when online. Their availability also counts toward the uninterrupted open time.
5. Enter the signed numeric group chat ID, including any leading minus sign, and the comma-separated numeric IDs of people who may confirm. Get the IDs locally from the Update event for a message sent to the group. These inputs live in your own automation configuration.
6. Choose the hours, delay and language, then **Save**. Defaults are 21:00 through 07:00, 60 minutes and English. Choose **pl** for Polish messages. Set different start and end times. The special night schedule uses Home Assistant's local time zone.

To try it quickly, use a test contact or a template binary sensor, choose a period that includes the current time, and set the delay to one minute. After one full minute, allow up to another minute for the next check. Use a dedicated test chat for the trial.

## What happens

| Situation | Result |
| --- | --- |
| The contact and selected availability sensors have continuously been on long enough | The bot sends one silent prompt. Time before the start of the night also counts. |
| A listed person taps the button while the contact is open | Home Assistant records the choice, then replaces the group's prompt with a confirmation. Further taps have no effect. |
| Someone closes the window before answering | A reported close makes the old button inactive even while the bridge is offline. Opening it again starts a fresh delay. |
| Someone closes and reopens it after confirming | It stays muted for that night. It may prompt again the next night. |
| The clock passes midnight or daylight saving time changes | Both sides of the time change use the date on which the night began. At the end time, last night's button can no longer confirm. |
| A contact or selected bridge becomes unavailable | The automation waits for a new uninterrupted interval of known states. No offline interval counts toward a new reminder. |
| Home Assistant restarts | A sent or acknowledged prompt is remembered by the text helper. Leave the helper's initial value unset. |
| Telegram is still setting up, or the sending action has not registered yet | The text helper stays available. A later check can send the prompt after the bot is ready. |
| A dispatched send fails or returns no unique receipt for this chat | The automation leaves a local HA notification and stops resending for that opening and night. Check the automation trace. A close and reopen or the next night permits a fresh attempt. |

The allowed chat, sender, bot, original message and current night must match a pending request. Only a new callback from the bot can confirm a prompt. Restoring a recent Telegram event entity after reloading the integration does not count as a click. This lets several windows share the same bot and group. If Telegram cannot edit a confirmed message, the local mute still applies. Delivery to Telegram and saving the receipt in Home Assistant are separate operations. If Home Assistant stops between them, the next check may send a duplicate.

An existing automation from the first revision can keep its old Update event selection when re-importing the blueprint. This revision consumes the bot's incoming callback on the Home Assistant event bus. [Callback handling in Home Assistant 2026.12.0](https://github.com/home-assistant/core/blob/2026.12.0/homeassistant/components/telegram_bot/bot.py#L167-L176)

## Verification

The included integration tests use the real Home Assistant automation engine, restored text helpers and simulated Telegram actions and events. They cover both languages, two windows on one bot, double clicks, unavailable sensors, delivery uncertainty and clock changes. The GIF illustrates a fictional exchange. A real Telegram receipt and click require a separate test bot and group.

From the repository root, run inside an official Home Assistant image:

```sh
docker run --rm --network none -v "$PWD:/suite:ro" --entrypoint /usr/local/bin/python \
  ghcr.io/home-assistant/home-assistant:2026.12.0 /suite/tests/night_window/test_night_window.py
```

The same command works with the minimum tested tag, `2026.11.1`. No bot token, device or database connection is needed for these tests.
