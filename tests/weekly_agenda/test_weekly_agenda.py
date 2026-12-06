"""Run inside an official Home Assistant image: python tests/weekly_agenda/test_weekly_agenda.py."""

import asyncio
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
import shutil
import tempfile
import unittest

import yaml
from unittest.mock import PropertyMock, patch
from zoneinfo import ZoneInfo

from homeassistant import bootstrap, loader
from homeassistant.components.local_calendar.calendar import LocalCalendarEntity
from homeassistant.components.local_todo.todo import LocalTodoListEntity
from homeassistant.components.todo import TodoItem, TodoItemStatus
from homeassistant.components.persistent_notification import async_register_callback
from homeassistant.components.telegram_bot.services import SERVICE_SCHEMA_SEND_MESSAGE
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.template import Template
from homeassistant.util import dt as dt_util
from homeassistant.util.yaml import load_yaml

BLUEPRINT_PATH = Path("blueprints/automation/household/weekly_agenda.yaml")
SOURCE = Path(__file__).resolve().parents[2] / BLUEPRINT_PATH
ZONE = ZoneInfo("Europe/Warsaw")
CALENDARS = ["calendar.studio", "calendar.workshop"]
TASKS = "todo.fixture_tasks"


class WeeklyAgendaTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        config_dir = tempfile.TemporaryDirectory()
        self.addCleanup(config_dir.cleanup)
        destination = Path(config_dir.name) / BLUEPRINT_PATH
        destination.parent.mkdir(parents=True)
        shutil.copyfile(SOURCE, destination)
        self.hass = HomeAssistant(config_dir.name)
        loader.async_setup(self.hass)
        self.hass.config.skip_pip = True
        config = {
            "homeassistant": {
                "time_zone": ZONE.key, "latitude": 0, "longitude": 0,
                "elevation": 0, "unit_system": "metric", "country": "PL",
            },
            "persistent_notification": {},
        }
        self.assertIsNotNone(await bootstrap.async_from_config_dict(config, self.hass))
        self.addAsyncCleanup(self.hass.async_stop)
        await self.hass.async_start()

    async def create_list_or_calendar(self, domain, name):
        key = "calendar_name" if domain == "local_calendar" else "todo_list_name"
        result = await self.hass.config_entries.flow.async_init(
            domain, context={"source": "user"}, data={key: name},
        )
        self.assertEqual(result["type"], "create_entry")
        await self.hass.async_block_till_done()

    async def call(self, domain, action, entity_id, **kwargs):
        await self.hass.services.async_call(
            domain, action, kwargs, target={"entity_id": entity_id}, blocking=True,
        )

    def automation(self, name, **inputs):
        return {
            "alias": name,
            "id": name,
            "use_blueprint": {
                "path": "household/weekly_agenda.yaml",
                "input": {"calendars": CALENDARS, "todo_list": TASKS, **inputs},
            },
        }

    async def test_integrations_and_scheduled_delivery(self):
        for name in ("Studio", "Workshop", "Empty calendar"):
            await self.create_list_or_calendar("local_calendar", name)
        for name in ("Fixture tasks", "Empty tasks"):
            await self.create_list_or_calendar("local_todo", name)
        for entity in [*CALENDARS, TASKS, "calendar.empty_calendar", "todo.empty_tasks"]:
            self.assertIsNotNone(self.hass.states.get(entity), entity)
        received = asyncio.Queue()

        @callback
        def on_notification(update, notifications):
            if update == "added":
                for value in notifications.values():
                    received.put_nowait(value["message"])

        self.addCleanup(async_register_callback(self.hass, on_notification))
        now = dt_util.now()
        day = now.date()
        await self.call("calendar", "create_event", CALENDARS[0], summary="Paper models",
                        start_date=day.isoformat(), end_date=(day + timedelta(days=2)).isoformat())
        await self.call("calendar", "create_event", CALENDARS[1], summary="Drawing",
                        start_date_time=f"{day} 12:00:00", end_date_time=f"{day} 13:15:00")
        await self.call("calendar", "create_event", CALENDARS[0], summary="Excluded event",
                        start_date=(day + timedelta(days=7)).isoformat(),
                        end_date=(day + timedelta(days=8)).isoformat())
        for title, offset in [("Expired", -1), ("Last day", 6), ("Outside", 7), ("No date", None)]:
            data = {} if offset is None else {"due_date": (day + timedelta(days=offset)).isoformat()}
            await self.call("todo", "add_item", TASKS, item=title, **data)
        await self.call("todo", "add_item", TASKS, item="Completed")
        await self.call("todo", "update_item", TASKS, item="Completed", status="completed")

        # Exercise the documented Telegram action against its real schema, with a local capture sink.
        docs = SOURCE.parents[3] / "docs" / "weekly-agenda.md"
        example_doc = await self.hass.async_add_executor_job(docs.read_text)
        telegram_sequence = yaml.safe_load(example_doc.split("```yaml\n")[1].split("```")[0])
        telegram_calls = []

        @callback
        def capture_telegram(call):
            telegram_calls.append(dict(call.data))

        self.hass.services.async_register("telegram_bot", "send_message", capture_telegram,
                                          schema=SERVICE_SCHEMA_SEND_MESSAGE)
        # Use the real clock only for this trigger. All other runs explicitly preview the actions.
        trigger_at = dt_util.now() + timedelta(seconds=12)
        automations = [
            self.automation("scheduled_agenda", send_day=trigger_at.strftime("%a").lower(),
                            send_time=trigger_at.strftime("%H:%M:%S")),
            self.automation("polish_agenda", language="pl"),
            self.automation("telegram_agenda", delivery=telegram_sequence),
            self.automation("partial_agenda", calendars=[CALENDARS[0], "calendar.missing"]),
            self.automation("missing_agenda", calendars=["calendar.missing"], todo_list="todo.unavailable"),
            self.automation("empty_agenda", calendars=["calendar.empty_calendar"], todo_list="todo.empty_tasks"),
            self.automation("custom_delivery", delivery=[{
                "action": "persistent_notification.create", "data": {"message": "Custom: {{ digest_message }}"},
            }]),
        ]
        # Exercise the YAML loader and blueprint substitution used by Settings → Reload automations.
        config_path = Path(self.hass.config.path("configuration.yaml"))
        await self.hass.async_add_executor_job(config_path.write_text, json.dumps({"automation": automations}))
        await self.hass.services.async_call("automation", "reload", blocking=True)
        await self.hass.async_block_till_done()
        for item in automations:
            self.assertIn(f"automation.{item['id']}", self.hass.states.async_entity_ids("automation"))
            self.assertEqual(self.hass.states.get(f"automation.{item['id']}").state, "on")
        message = await asyncio.wait_for(received.get(), 25)
        for expected in ["Calendar · ", "Paper models (Studio)", "12:00–13:15 · Drawing (Workshop)",
                         "Overdue", "Expired", "This week", "Last day", "No due date", "No date"]:
            self.assertIn(expected, message)
        for excluded in ["Outside", "Completed", "Excluded event", "unavailable"]:
            self.assertNotIn(excluded, message)
        self.assertEqual(message.count("•"), 5)
        self.assertLess(message.index("Paper models"), message.index("Drawing"))

        for name, expected, excluded in [
            ("polish_agenda", ["Kalendarz · ", "Zaległe", "W tym tygodniu", "Bez terminu"], ["This week"]),
            ("partial_agenda", ["Unavailable calendars: 1", "Paper models", "Last day"], ["Drawing"]),
            ("missing_agenda", ["Unavailable calendars: 1", "To-do list unavailable."], ["Calendar · "]),
            ("custom_delivery", ["Custom: Calendar · ", "Paper models"], []),
        ]:
            with self.subTest(name=name):
                await self.call("automation", "trigger", f"automation.{name}")
                message = await asyncio.wait_for(received.get(), 5)
                for text in expected:
                    self.assertIn(text, message)
                for text in excluded:
                    self.assertNotIn(text, message)

        await self.call("automation", "trigger", "automation.telegram_agenda")
        self.assertEqual(len(telegram_calls), 1)
        self.assertEqual(telegram_calls[0]["parse_mode"], "plain_text")
        self.assertIn("Paper models", telegram_calls[0]["message"])

        # Follow the full recovery action path, including the configured time variable
        # and notification service, without changing the system clock of the container.
        with patch.object(dt_util, "now", return_value=now.replace(hour=10, minute=0)):
            await self.call("automation", "trigger", "automation.polish_agenda",
                            variables={"trigger": {"id": "skipped_time"}})
            message = await asyncio.wait_for(received.get(), 5)
            self.assertIn("Kalendarz · ", message)
            self.assertIn("Paper models", message)

        original_get_events = LocalCalendarEntity.async_get_events
        async def fail_one_calendar(entity, *args, **kwargs):
            if entity.entity_id == CALENDARS[1]:
                raise HomeAssistantError("Fixture calendar is offline")
            return await original_get_events(entity, *args, **kwargs)

        with patch.object(LocalCalendarEntity, "async_get_events", fail_one_calendar):
            await self.call("automation", "trigger", "automation.polish_agenda")
            message = await asyncio.wait_for(received.get(), 5)
            self.assertIn("Niedostępne kalendarze: 1", message)
            self.assertIn("Paper models", message)
            self.assertIn("Last day", message)
            self.assertNotIn("Drawing", message)

        # Some integrations supply tasks with no summary. Feed the HA entity model
        # through todo.get_items, including its omission of fields with a None value.
        with patch.object(LocalTodoListEntity, "todo_items", new_callable=PropertyMock) as todo_items:
            todo_items.return_value = [
                TodoItem(uid=str(i), status=TodoItemStatus.NEEDS_ACTION, summary=summary)
                for i, summary in enumerate([None, "", "   ", "Named task"])
            ]
            for name, untitled in [("scheduled_agenda", "Untitled task"), ("polish_agenda", "Zadanie bez tytułu")]:
                await self.call("automation", "trigger", f"automation.{name}")
                message = await asyncio.wait_for(received.get(), 5)
                self.assertEqual(message.count(untitled), 3)
                for text in ["Named task", "Paper models", "Drawing"]:
                    self.assertIn(text, message)

        await self.call("automation", "trigger", "automation.empty_agenda")
        await self.hass.async_block_till_done()
        self.assertTrue(received.empty(), "A successfully read empty week must be silent")

    async def test_sunday_delivery_clock_changes(self):
        source = await self.hass.async_add_executor_job(load_yaml, SOURCE)
        gap_trigger = next(trigger for trigger in source["triggers"] if trigger.get("id") == "skipped_time")
        gap = Template(gap_trigger["value_template"], self.hass)
        gate = Template(source["conditions"][1]["value_template"], self.hass)
        delay_step = next(action for action in source["actions"] if "if" in action and
                          any("delay" in step for step in action.get("then", [])))
        seconds = Template(delay_step["then"][0]["delay"]["seconds"], self.hass)

        # The same expression matcher drives HA's native time trigger. Feed actual
        # UTC minutes through both branches so folded local hours stay distinct.
        for month, day, expected_hour, native_count in [(3, 29, 1, 0), (10, 25, 0, 2)]:
            with self.subTest(month=month):
                utc_start = datetime(2026, month, day, tzinfo=UTC) - timedelta(hours=1)
                utc_end = utc_start + timedelta(hours=5)
                native = []
                cursor = utc_start
                while cursor < utc_end:
                    candidate = dt_util.find_next_time_expression_time(
                        cursor.astimezone(ZONE), [20], [30], [2],
                    ).astimezone(UTC)
                    if candidate >= utc_end:
                        break
                    native.append(candidate)
                    cursor = candidate + timedelta(seconds=1)
                self.assertEqual(len(native), native_count)
                deliveries = []
                for candidate in native:
                    trigger = {"id": "wall_clock", "now": candidate.astimezone(ZONE)}
                    if gate.async_render({"trigger": trigger}):
                        deliveries.append(candidate)
                cursor = utc_start
                while cursor < utc_end:
                    with patch.object(dt_util, "now", return_value=cursor.astimezone(ZONE)):
                        if gap.async_render({"selected_time": "02:30:20"}):
                            self.assertTrue(gate.async_render({"trigger": {"id": "skipped_time"}}))
                            delay = seconds.async_render({"selected_time": "02:30:20"})
                            deliveries.append(cursor + timedelta(seconds=delay))
                    cursor += timedelta(minutes=1)
                self.assertEqual(deliveries, [datetime(2026, month, day, expected_hour, 30, 20, tzinfo=UTC)])

    async def test_clock_changes_and_message_bounds(self):
        source = await self.hass.async_add_executor_job(load_yaml, SOURCE)
        time_templates = source["actions"][0]["variables"]
        message_text = next(step["variables"]["digest_message"] for step in source["actions"]
                            if "digest_message" in step.get("variables", {}))
        # Europe/Warsaw changes offset inside both of these seven-date windows.
        for month, day, elapsed in [(3, 26, 167), (10, 22, 169)]:
            with self.subTest(month=month):
                anchor = datetime(2026, month, day, 9, tzinfo=ZONE)
                with patch.object(dt_util, "now", return_value=anchor):
                    start, end = [Template(time_templates[key], self.hass).async_render(parse_result=False)
                                  for key in ("start_time", "end_time")]
                    begin = datetime.fromisoformat(start)
                    finish = datetime.fromisoformat(end)
                    self.assertEqual((finish.timestamp() - begin.timestamp()) / 3600, elapsed)
                    self.assertEqual((begin.hour, finish.hour), (0, 0))

                    long_title = "🎨" * 150
                    events = [{"summary": long_title, "start": begin.date().isoformat(),
                               "end": (begin.date() + timedelta(days=1)).isoformat()}] * 11
                    items = [
                        {"summary": long_title, **({"due": due} if due else {})}
                        for due, count in [((begin.date() - timedelta(days=1)).isoformat(), 6),
                                           ((finish.date() - timedelta(days=1)).isoformat(), 10),
                                           (None, 7)]
                        for _ in range(count)
                    ]
                    text = Template(message_text, self.hass).async_render(
                        {"language": "en", "start_time": start, "end_time": end, "todo_list": TASKS,
                         "calendars_read": [{"label": long_title, "events": events}],
                         "task_reply": {TASKS: {"items": items}}}, parse_result=False,
                    )
                    self.assertIn("all day", text)
                    self.assertEqual(text.count("•"), 24)
                    self.assertIn("Other events: 3", text)
                    self.assertEqual(text.count("Other tasks: 2"), 2)
                    self.assertIn("Other tasks: 3", text)
                    self.assertLessEqual(len(text.encode("utf-16-le")) // 2, 4096)


if __name__ == "__main__":
    unittest.main(verbosity=2)
