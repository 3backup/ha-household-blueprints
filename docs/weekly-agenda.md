# Weekly household agenda

Receive one message with calendar events and open tasks for the next seven local dates. It runs in Home Assistant and uses the calendars, to-do list and delivery action you select.

## Try it in Home Assistant

1. Add **Local Calendar** and **Local to-do** from Settings → Devices & services. Existing calendar and to-do integrations also work if they support reading events or tasks. Add one event and one open task.
2. Import `blueprints/automation/household/weekly_agenda.yaml` in Settings → Automations & scenes → Blueprints using its public file URL, or copy it to the same path under your Home Assistant configuration directory and reload automations.
3. Create an automation from **Weekly household agenda**, select your calendars and list, choose English or Polish, and save. Leave the default delivery action selected for a notification inside Home Assistant.
4. Open the saved automation and choose **Run actions**. Check **Notifications** in the sidebar. This manual preview uses today's date; scheduled delivery starts on your chosen day at the configured local time.

If the clocks skip your selected time, delivery moves forward by the size of the change. For example, a 02:30 delivery runs at 03:30 when the clock jumps from 02:00 to 03:00. If 02:30 occurs twice in autumn, the first occurrence sends the summary. Home Assistant must be running for scheduled delivery.

The first local date is included; the date exactly seven days later belongs to the next summary. All-day events retain their dates. An event spanning multiple dates shows the last included date. Titles appear with their calendar label. Timed entries follow Home Assistant's time zone. Tasks are grouped by due date. Upcoming tasks outside the window and completed tasks are skipped.

A summary shows up to eight events, four overdue tasks, eight tasks this week and four tasks without a due date. Extra rows are counted. The automation skips an empty week. If a calendar or the task list is unavailable, the message identifies the missing source type and includes any available results. A failed delivery is visible in the automation trace.

## Example with fictional data

**English**

```text
Calendar · 04.01–10.01
• 05.01 10:00–11:00 · Workshop (Studio)

This week
• 07.01 · Return library books
```

**Polski**

```text
Kalendarz · 04.01–10.01
• 05.01 10:00–11:00 · Warsztaty (Pracownia)

W tym tygodniu
• 07.01 · Oddać książki
```

## Delivery to Telegram

Configure the official Telegram bot integration in your own Home Assistant and select a recipient you control. Telegram receives the event and task text when this delivery action runs. In **Delivery actions**, replace the default action with the following sequence. Use your own Telegram notification entity instead of the example value.

```yaml
- action: telegram_bot.send_message
  data:
    entity_id: notify.example_group
    parse_mode: plain_text
    disable_web_page_preview: true
    message: "{{ digest_message }}"
```

The same `digest_message` variable is available to other delivery actions. The default `persistent_notification.create` keeps the message inside Home Assistant.

[Home Assistant calendars](https://www.home-assistant.io/integrations/calendar/) · [To-do lists](https://www.home-assistant.io/integrations/todo/) · [Telegram bot](https://www.home-assistant.io/integrations/telegram_bot/)
