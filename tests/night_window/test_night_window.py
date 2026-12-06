"""Run inside an official Home Assistant image. Everything stays in a temporary HA home."""

from contextlib import nullcontext
from datetime import datetime, timedelta
from pathlib import Path
from types import MappingProxyType
import logging
import shutil
import tempfile
import unittest
from unittest.mock import patch
from zoneinfo import ZoneInfo

from homeassistant import bootstrap, config_entries, loader
from homeassistant.components.automation.const import DATA_COMPONENT
from homeassistant.components.telegram_bot.services import (
    SERVICE_SCHEMA_ANSWER_CALLBACK_QUERY,
    SERVICE_SCHEMA_EDIT_MESSAGE,
    SERVICE_SCHEMA_SEND_MESSAGE,
)
from homeassistant.core import HomeAssistant, SupportsResponse
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util

ROOT = Path(__file__).resolve().parents[2]
BLUEPRINT = Path("blueprints/automation/household/night_window.yaml")
ZONE = ZoneInfo("Europe/Warsaw")
CHAT = -1000000000001
BOT = "00000000000000000000000001"
ALICE = 101
BOB = 102
EVENT = "event.test_bot_update"
BRIDGE = "binary_sensor.test_bridge"
CALLBACK = "/household_window_overnight"


def local(timestamp):
    return datetime.fromisoformat(timestamp).astimezone(ZONE)


def inputs(room):
    values = {
        "contact": f"binary_sensor.{room}",
        "availability": [BRIDGE] if room == "west" else [],
        "helper": f"input_text.{room}",
        "bot_entry": BOT,
        "chat_id": str(CHAT),
        "user_ids": f"{ALICE}, {BOB}",
        "language": "en" if room == "west" else "pl",
    }
    if room == "east":
        # A saved automation from the first revision can keep its old selector.
        values["bot_events"] = EVENT
    return values


class WindowTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.home = tempfile.TemporaryDirectory()
        self.addCleanup(self.home.cleanup)
        blueprint = Path(self.home.name) / BLUEPRINT
        blueprint.parent.mkdir(parents=True)
        shutil.copyfile(ROOT / BLUEPRINT, blueprint)
        self.now = local("2026-03-28T22:00:00+01:00")
        self.addCleanup(patch.stopall)
        patch.object(dt_util, "now", side_effect=lambda *args: self.now).start()
        self.messages = []
        self.answers = []
        self.edits = []
        self.response = "normal"
        await self.start_ha()
        self.addAsyncCleanup(self.stop_ha)

    async def start_ha(self):
        hass = self.hass = HomeAssistant(self.home.name)
        loader.async_setup(hass)
        hass.config.skip_pip = True
        config = {
            "homeassistant": {
                "time_zone": ZONE.key, "latitude": 0.0, "longitude": 0.0,
                "unit_system": "metric", "elevation": 0, "country": "PL",
            },
            "input_text": {room: {"name": room, "max": 80} for room in ("west", "east")},
            "automation": [
                {"id": room, "alias": room, "use_blueprint": {
                    "path": "household/night_window.yaml", "input": inputs(room),
                }} for room in ("west", "east")
            ],
        }
        hass.config_entries = config_entries.ConfigEntries(hass, config)
        await loader.async_get_custom_components(hass)
        self.assertTrue(await bootstrap.async_load_base_functionality(hass))
        for domain in ("homeassistant", "persistent_notification", "input_text"):
            self.assertTrue(await async_setup_component(hass, domain, config), domain)
        self.assertTrue(await async_setup_component(hass, "automation", config))
        # Register a synthetic bot config entry without loading a real bot or network client.
        self.bot = config_entries.ConfigEntry(
            entry_id=BOT, domain="telegram_bot", title="Fixture bot", data={}, options={},
            source="user", version=1, minor_version=1, unique_id=None,
            subentries_data=(), discovery_keys=MappingProxyType({}),
            state=config_entries.ConfigEntryState.LOADED,
        )
        hass.config_entries._entries[BOT] = self.bot
        self.register_sender()

        async def answer(call):
            self.answers.append(dict(call.data))

        async def edit(call):
            self.edits.append(dict(call.data))

        hass.services.async_register("telegram_bot", "answer_callback_query", answer, schema=SERVICE_SCHEMA_ANSWER_CALLBACK_QUERY)
        hass.services.async_register("telegram_bot", "edit_message", edit, schema=SERVICE_SCHEMA_EDIT_MESSAGE)
        await hass.async_start()
        await hass.async_block_till_done()
        for room in ("east", "west"):
            self.assertEqual(hass.states.get(f"automation.{room}").state, "on")
        self.set_state(BRIDGE, "on", self.now - timedelta(hours=2))
        self.set_state(EVENT, "unknown")

    async def stop_ha(self):
        await self.hass.async_stop(force=True)

    def set_state(self, entity, state, changed=None, attributes=None):
        self.hass.states.async_set(entity, state, attributes or {},
                                   timestamp=(changed or self.now).timestamp())

    def open(self, room, minutes=65):
        self.set_state(f"binary_sensor.{room}", "on", self.now - timedelta(minutes=minutes),
                       {"friendly_name": room.title()})

    def memory(self, room):
        return self.hass.states.get(f"input_text.{room}").state

    async def tick(self, room="west"):
        # Inject a deterministic firing of the real automation's minute trigger.
        entity = self.hass.data[DATA_COMPONENT].get_entity(f"automation.{room}")
        await entity.async_trigger({"trigger": {"platform": "time_pattern", "id": "check"}})
        await self.hass.async_block_till_done()

    def register_sender(self):
        self.hass.services.async_register(
            "telegram_bot", "send_message", self.send_message,
            schema=SERVICE_SCHEMA_SEND_MESSAGE, supports_response=SupportsResponse.OPTIONAL,
        )

    async def send_message(self, call):
        self.messages.append(dict(call.data))
        if self.response == "missing":
            return {"chats": []}
        if self.response == "multiple":
            return {"chats": [{"chat_id": CHAT, "message_id": 4}] * 2}
        if self.response == "exception":
            from homeassistant.exceptions import HomeAssistantError
            raise HomeAssistantError("Simulated delivery error")
        return {"chats": [{"chat_id": CHAT, "message_id": len(self.messages)}]}

    async def click(self, message=1, user=ALICE, chat=CHAT, bot=BOT, stale=False, wait=True):
        self.now += timedelta(seconds=1)
        stamp = self.now - timedelta(minutes=3) if stale else self.now
        attrs = {
            "event_type": "telegram_callback", "data": CALLBACK, "id": "42",
            "chat_id": chat, "user_id": user, "bot": {"id": 103, "config_entry_id": bot},
            "message": {"chat": {"id": chat}, "from": {"id": 103}, "message_id": message},
        }
        # A real inbound callback fires on the bus AND updates the event entity.
        # Only the latter can be replayed by entity restoration.
        self.hass.bus.async_fire(
            "telegram_callback", {key: value for key, value in attrs.items() if key != "event_type"},
            time_fired=stamp.timestamp(),
        )
        self.set_state(EVENT, stamp.isoformat(), attributes=attrs)
        if wait:
            await self.hass.async_block_till_done()

    async def test_confirmation_across_midnight_and_clocks_changing(self):
        self.open("west")
        await self.tick()
        self.assertEqual(self.memory("west"), "2026-03-28|1")
        self.assertIn("Leave it open tonight", self.messages[0]["message"])
        self.assertTrue(self.messages[0]["disable_notification"])
        self.assertEqual(self.messages[0]["inline_keyboard"], [[["Yes, for tonight", CALLBACK]]])
        self.now = local("2026-03-29T03:30:00+02:00")
        await self.click()
        self.assertEqual(self.memory("west"), "2026-03-28|quiet")
        self.assertEqual(len(self.answers), 1)
        self.assertEqual(self.edits[0]["inline_keyboard"], [])
        self.set_state("binary_sensor.west", "off")
        await self.hass.async_block_till_done()
        self.open("west")
        await self.tick()
        self.assertEqual(len(self.messages), 1)
        self.now = local("2026-03-29T07:00:00+02:00")
        await self.tick()
        self.assertEqual(len(self.messages), 1)
        self.now = local("2026-03-29T21:00:00+02:00")
        await self.tick()
        self.assertEqual(self.memory("west"), "2026-03-29|2")

    async def test_unconfirmed_close_and_reopen_starts_new_timer(self):
        self.open("west")
        await self.tick()
        self.set_state("binary_sensor.west", "off")
        await self.hass.async_block_till_done()
        self.assertEqual(self.memory("west"), "")
        self.now += timedelta(minutes=5)
        self.open("west", 0)
        await self.tick()
        await self.click()
        self.assertEqual(len(self.messages), 1)
        self.assertEqual(self.answers, [])
        self.now += timedelta(minutes=60)
        await self.tick()
        self.assertEqual(self.memory("west"), "2026-03-28|2")

    async def test_two_windows_two_users_and_unrelated_events(self):
        self.open("east")
        self.open("west")
        await self.tick("east")
        await self.tick("west")
        self.assertIn("Zostawić na noc", self.messages[0]["message"])
        for kwargs in ({"user": 999}, {"chat": -1}, {"bot": "other"}, {"stale": True}):
            await self.click(**kwargs)
        self.assertEqual(self.answers, [])
        await self.click(2, BOB, wait=False)
        await self.click(2, ALICE)
        self.assertEqual(len(self.answers), 1)
        self.assertEqual(self.memory("west"), "2026-03-28|quiet")
        self.assertEqual(self.memory("east"), "2026-03-28|1")
        await self.click(1)
        self.assertEqual(len(self.answers), 2)

    async def test_missing_and_recovered_sources_restart_timer(self):
        self.open("west")
        self.set_state(BRIDGE, "unavailable")
        await self.tick()
        self.set_state(BRIDGE, "on")
        await self.tick()
        self.now += timedelta(minutes=59)
        await self.tick()
        self.assertEqual(self.messages, [])
        self.now += timedelta(minutes=1)
        await self.tick()
        self.assertEqual(len(self.messages), 1)
        self.set_state("binary_sensor.west", "unavailable")
        await self.click()
        self.assertEqual(self.answers, [])

    async def test_restoring_recent_event_state_does_not_confirm_a_rejected_click(self):
        self.open("west")
        await self.tick()
        self.set_state("binary_sensor.west", "unavailable")
        await self.click(1)
        old_event = self.hass.states.get(EVENT)
        self.assertEqual(self.memory("west"), "2026-03-28|1")
        self.set_state(EVENT, "unavailable", attributes={"restored": True})
        self.now += timedelta(seconds=30)
        self.open("west", 0)
        self.set_state(EVENT, old_event.state, attributes=old_event.attributes)
        await self.hass.async_block_till_done()
        self.assertEqual(self.memory("west"), "2026-03-28|1")
        self.assertEqual(self.answers, [])
        self.set_state(EVENT, "unknown")
        await self.hass.async_block_till_done()
        await self.click(1)
        self.assertEqual(self.memory("west"), "2026-03-28|quiet")
        self.assertEqual(len(self.answers), 1)

    async def test_closed_while_bridge_offline_invalidates_only_unanswered_card(self):
        self.open("west")
        await self.tick()
        self.set_state(BRIDGE, "unavailable")
        self.set_state("binary_sensor.west", "off")
        self.open("west", 0)
        await self.hass.async_block_till_done()
        self.set_state(BRIDGE, "on")
        await self.click(1)
        self.assertEqual(self.answers, [])
        self.assertEqual(self.memory("west"), "")
        await self.tick()
        self.assertEqual(len(self.messages), 1)
        self.now += timedelta(minutes=60)
        await self.tick()
        await self.click(2)
        self.set_state(BRIDGE, "unavailable")
        self.set_state("binary_sensor.west", "off")
        self.open("west", 0)
        await self.hass.async_block_till_done()
        self.assertEqual(self.memory("west"), "2026-03-28|quiet")

    async def test_unregistered_sender_can_deliver_once_after_setup(self):
        self.open("west")
        self.hass.services.async_remove("telegram_bot", "send_message")
        self.bot._async_set_state(self.hass, config_entries.ConfigEntryState.SETUP_IN_PROGRESS, None)
        await self.tick()
        self.assertNotIn("|", self.memory("west"))
        self.bot._async_set_state(self.hass, config_entries.ConfigEntryState.LOADED, None)
        # Cover the race where the action disappears after the loaded-state check.
        with self.assertLogs("homeassistant.components.automation.west", "ERROR"):
            await self.tick()
        self.assertNotIn("|", self.memory("west"))
        self.register_sender()
        await self.tick()
        await self.tick()
        self.assertEqual(self.memory("west"), "2026-03-28|1")
        self.assertEqual(len(self.messages), 1)

    async def test_delivery_without_a_unique_receipt_is_not_repeated(self):
        for result in ("missing", "multiple", "exception"):
            with self.subTest(result=result):
                self.response = result
                self.open("west")
                before = len(self.messages)
                expected_error = (
                    self.assertLogs("homeassistant.components.automation.west", "ERROR")
                    if result == "exception" else nullcontext()
                )
                with expected_error:
                    await self.tick()
                await self.tick()
                self.assertEqual(len(self.messages), before + 1)
                self.assertEqual(self.memory("west"), "2026-03-28|sending")
                self.set_state("binary_sensor.west", "off")
                await self.hass.async_block_till_done()
                self.now += timedelta(hours=1)

    async def test_repeated_autumn_hour_belongs_to_one_night(self):
        self.now = local("2026-10-25T02:05:00+02:00")
        self.open("east", minutes=90)
        await self.tick("east")
        self.assertEqual(self.memory("east"), "2026-10-24|1")
        self.now = local("2026-10-25T02:05:00+01:00")
        await self.tick("east")
        self.assertEqual(len(self.messages), 1)
        await self.click(1)
        self.assertEqual(self.memory("east"), "2026-10-24|quiet")

    async def test_click_after_morning_does_not_confirm_last_night(self):
        self.open("east")
        await self.tick("east")
        self.now = local("2026-03-29T07:01:00+02:00")
        await self.click()
        self.assertEqual(self.answers, [])
        self.assertEqual(self.memory("east"), "2026-03-28|1")

    async def test_restart_recovers_sent_and_acknowledged_windows(self):
        self.open("west")
        self.open("east")
        await self.tick("west")
        await self.tick("east")
        await self.click(1)
        await self.stop_ha()
        await self.start_ha()
        self.open("west")
        self.open("east")
        await self.tick("east")
        await self.tick("west")
        self.assertEqual(self.memory("west"), "2026-03-28|quiet")
        self.assertEqual(self.memory("east"), "2026-03-28|2")
        self.assertEqual(len(self.messages), 2)
        await self.click(2)
        self.assertEqual(self.memory("east"), "2026-03-28|quiet")


if __name__ == "__main__":
    logging.basicConfig(level=logging.ERROR)
    unittest.main(verbosity=2)
