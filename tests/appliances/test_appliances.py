"""Exercise the actual blueprints in a temporary Home Assistant, without devices."""
from datetime import datetime, timedelta, timezone
from pathlib import Path
import logging
import shutil
import tempfile
import unittest
from unittest.mock import patch

from homeassistant import bootstrap, config_entries, loader
from homeassistant.components.automation.const import DATA_COMPONENT
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util

ROOT = Path(__file__).resolve().parents[2]
FILES = Path("blueprints/automation/household")
STATUS = "sensor.test_cycle"
DOOR = "binary_sensor.test_door"
SALT = "binary_sensor.test_salt"
RINSE = "sensor.test_rinse"
BUTTON = "input_button.test_confirm"


class ApplianceTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.home = tempfile.TemporaryDirectory()
        self.addCleanup(self.home.cleanup)
        dest = Path(self.home.name) / FILES
        dest.mkdir(parents=True)
        for name in ("laundry_reminder.yaml", "dishwasher_supplies.yaml"):
            shutil.copyfile(ROOT / FILES / name, dest / name)
        self.now = datetime(2026, 3, 29, 0, 30, 12, tzinfo=timezone.utc)
        self.addCleanup(patch.stopall)
        patch.object(dt_util, "now", side_effect=lambda *args: self.now).start()
        self.sent = []
        self.dismissed = []
        self.custom = []
        self.fail_salt = False
        await self.start_ha()
        self.addAsyncCleanup(self.stop_ha)

    async def start_ha(self):
        hass = self.hass = HomeAssistant(self.home.name)
        loader.async_setup(hass)
        hass.config.skip_pip = True

        def automation(name, file, **inputs):
            return {"id": name, "alias": name, "use_blueprint": {
                "path": "household/" + file + ".yaml",
                "input": dict(inputs, helper="input_text." + name),
            }}

        config = {
            "homeassistant": {"time_zone": "UTC", "latitude": 0.0, "longitude": 0.0,
                              "unit_system": "metric", "elevation": 0, "country": "GB"},
            "input_text": {name: {"name": name, "max": 40}
                           for name in ("laundry", "supplies", "dryer")},
            "automation": [
                automation("laundry", "laundry_reminder", cycle=STATUS, door=DOOR,
                           acknowledge=BUTTON, language="pl"),
                automation("supplies", "dishwasher_supplies", salt=SALT, rinse=RINSE),
                automation("dryer", "laundry_reminder", cycle="sensor.dryer", door="sensor.lid",
                           running="active", finished="done", delay_minutes=1, repeat_minutes=2,
                           delivery=[{"action": "test.deliver", "data": {"text": "{{ laundry_message }}"}}]),
            ],
        }
        hass.config_entries = config_entries.ConfigEntries(hass, config)
        await loader.async_get_custom_components(hass)
        self.assertTrue(await bootstrap.async_load_base_functionality(hass))
        for domain in ("homeassistant", "persistent_notification", "input_text", "automation"):
            self.assertTrue(await async_setup_component(hass, domain, config), domain)

        async def message(call):
            if self.fail_salt and 'salt' in call.data["message"]:
                raise HomeAssistantError("Simulated delivery outage")
            self.sent.append(dict(call.data))

        async def dismiss(call):
            self.dismissed.append(call.data["notification_id"])

        async def deliver(call):
            self.custom.append(call.data["text"])

        hass.services.async_register("persistent_notification", "create", message)
        hass.services.async_register("persistent_notification", "dismiss", dismiss)
        hass.services.async_register("test", "deliver", deliver)
        await hass.async_start()
        await hass.async_block_till_done()
        for name in ("laundry", "supplies", "dryer"):
            self.assertEqual(hass.states.get("automation." + name).state, "on")

    async def stop_ha(self):
        await self.hass.async_stop(force=True)

    async def change(self, key, value):
        self.hass.states.async_set(key, value, timestamp=self.now.timestamp())
        await self.hass.async_block_till_done()

    def advance(self, minutes):
        self.now += timedelta(minutes=minutes)

    def state(self, name):
        return self.hass.states.get("input_text." + name).state

    async def tick(self, name="laundry"):
        entity = self.hass.data[DATA_COMPONENT].get_entity("automation." + name)
        await entity.async_trigger({"trigger": {"platform": "time_pattern", "id": "minute"}})
        await self.hass.async_block_till_done()

    async def finish(self):
        await self.change(DOOR, "off")
        await self.change(STATUS, "run")
        await self.change(STATUS, "finished")

    async def test_laundry_timing_and_door(self):
        await self.finish()
        await self.change(STATUS, "ready")
        self.advance(59)
        await self.tick()
        self.assertFalse(self.sent)
        self.advance(1)
        await self.tick()
        self.assertIn("60 min", self.sent[-1]["message"])
        self.advance(19)
        await self.tick()
        self.assertEqual(len(self.sent), 1)
        self.advance(1)
        await self.tick()
        self.assertEqual(len(self.sent), 2)
        await self.change(DOOR, "on")
        await self.change(DOOR, "off")
        self.advance(35)
        await self.tick()
        self.assertEqual(len(self.sent), 2)
        self.assertIn(self.sent[-1]["notification_id"], self.dismissed)

    async def test_no_phantom_completion(self):
        await self.change(DOOR, "off")
        await self.change(STATUS, "finished")
        for state in ("aborting", "error", "ready"):
            await self.change(STATUS, "run")
            await self.change(STATUS, state)
            await self.change(STATUS, "finished")
            self.advance(65)
            await self.tick()
        self.assertFalse(self.sent)

    async def test_ack_and_new_cycle(self):
        await self.finish()
        self.advance(10)
        await self.change(BUTTON, self.now.isoformat())
        self.advance(55)
        await self.tick()
        self.assertFalse(self.sent)
        await self.finish()
        self.advance(65)
        await self.tick()
        self.assertEqual(len(self.sent), 1)
        await self.change(STATUS, "run")
        self.advance(45)
        await self.tick()
        self.assertEqual(len(self.sent), 1)
        self.assertEqual(self.state("laundry"), "armed")

    async def test_dryer_overrides_and_sensor_outage(self):
        await self.change("sensor.lid", "closed")
        await self.change("sensor.dryer", "active")
        await self.change("sensor.dryer", "pause")
        await self.change("sensor.dryer", "done")
        await self.change("sensor.lid", "unavailable")
        self.advance(2)
        await self.tick("dryer")
        self.assertFalse(self.custom)
        await self.change("sensor.lid", "closed")
        self.assertIn("2 min", self.custom[0])
        self.advance(2)
        await self.tick("dryer")
        self.assertEqual(len(self.custom), 2)
        await self.change("sensor.lid", "open")
        self.assertEqual(self.state("dryer"), "idle")

    async def test_independent_refills(self):
        await self.change(SALT, "on")
        self.advance(20)
        await self.change(RINSE, "present")
        self.assertEqual(len(self.sent), 2)
        self.assertIn("salt", self.sent[0]["message"])
        self.assertIn("rinse", self.sent[1]["message"])
        self.assertNotEqual(self.sent[0]["notification_id"], self.sent[1]["notification_id"])
        self.advance(1420)
        await self.tick("supplies")
        self.assertEqual(len(self.sent), 3)
        self.assertIn("salt", self.sent[-1]["message"])
        await self.change(SALT, "off")
        self.advance(10)
        await self.tick("supplies")
        self.assertIn(self.sent[0]["notification_id"], self.dismissed)
        self.advance(10)
        await self.tick("supplies")
        self.assertEqual(len(self.sent), 4)
        self.assertIn("rinse", self.sent[-1]["message"])
        await self.change(SALT, "on")
        self.assertEqual(len(self.sent), 5)

    async def test_transient_clear_and_reconnect(self):
        await self.change(SALT, "on")
        for state in ("unknown", "unavailable", "off"):
            await self.change(SALT, state)
            self.advance(4)
            await self.change(SALT, "on")
        self.assertEqual(len(self.sent), 1)
        self.assertFalse(self.dismissed)
        await self.change(SALT, "unavailable")
        self.advance(1440)
        await self.tick("supplies")
        self.assertEqual(len(self.sent), 1)
        await self.change(SALT, "on")
        self.assertEqual(len(self.sent), 2)

    async def test_failed_salt_delivery_does_not_block_rinse(self):
        self.fail_salt = True
        with self.assertLogs(level="WARNING"):
            await self.change(SALT, "on")
            await self.change(RINSE, "low")
        self.assertEqual(len(self.sent), 1)
        self.assertIn("rinse", self.sent[0]["message"])
        self.fail_salt = False
        await self.tick("supplies")
        self.assertEqual(len(self.sent), 2)
        self.assertIn("salt", self.sent[1]["message"])

    async def test_open_when_finished_and_button_before_pickup(self):
        await self.change(DOOR, "on")
        await self.change(STATUS, "run")
        await self.change(STATUS, "finished")
        await self.change(DOOR, "off")
        self.advance(65)
        await self.tick()
        self.assertFalse(self.sent)
        await self.change(BUTTON, self.now.isoformat())
        self.advance(1)
        await self.finish()
        self.advance(60)
        await self.tick()
        self.assertEqual(len(self.sent), 1)

    async def test_restart(self):
        await self.finish()
        await self.change(SALT, "on")
        await self.change(RINSE, "low")
        self.assertEqual(len(self.sent), 2)
        self.advance(30)
        await self.stop_ha()
        await self.start_ha()
        await self.change(SALT, "on")
        await self.change(RINSE, "low")
        await self.change(STATUS, "finished")
        await self.change(DOOR, "off")
        self.assertEqual(len(self.sent), 2)
        self.advance(30)
        await self.tick()
        self.assertEqual(len(self.sent), 3)
        self.assertIn("60 min", self.sent[-1]["message"])


if __name__ == "__main__":
    logging.basicConfig(level=logging.ERROR)
    unittest.main(verbosity=2)
