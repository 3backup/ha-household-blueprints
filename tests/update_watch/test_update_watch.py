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
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util

ROOT = Path(__file__).resolve().parents[2]
FILES = Path("blueprints/automation/household")
SOURCE = "sensor.last_frame"
ENABLED = "input_boolean.watching"


class WatchTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.home = tempfile.TemporaryDirectory()
        self.addCleanup(self.home.cleanup)
        dest = Path(self.home.name) / FILES
        dest.mkdir(parents=True)
        shutil.copyfile(ROOT / FILES / "update_watch.yaml", dest / "update_watch.yaml")
        self.now = datetime(2026, 3, 29, 0, 30, 12, tzinfo=timezone.utc)
        self.addCleanup(patch.stopall)
        patch.object(dt_util, "now", side_effect=lambda *args: self.now).start()
        self.sent = []
        await self.start_ha()
        self.addAsyncCleanup(self.stop_ha)

    async def start_ha(self):
        hass = self.hass = HomeAssistant(self.home.name)
        loader.async_setup(hass)
        hass.config.skip_pip = True
        config = {
            "homeassistant": {"time_zone": "UTC", "latitude": 0.0, "longitude": 0.0,
                              "unit_system": "metric", "elevation": 0, "country": "GB"},
            "input_boolean": {"watching": {"name": "Watch"}},
            "input_text": {"watch": {"name": "Memory", "max": 40}},
            "automation": [{"id": "watch", "alias": "watch", "use_blueprint": {
                "path": "household/update_watch.yaml",
                "input": dict(source=SOURCE, enabled=ENABLED, helper="input_text.watch"),
            }}],
        }
        hass.config_entries = config_entries.ConfigEntries(hass, config)
        await loader.async_get_custom_components(hass)
        self.assertTrue(await bootstrap.async_load_base_functionality(hass))
        for domain in ("homeassistant", "persistent_notification", "input_boolean", "input_text", "automation"):
            self.assertTrue(await async_setup_component(hass, domain, config), domain)

        async def message(call):
            self.sent.append(call.data["message"])

        hass.services.async_register("persistent_notification", "create", message)
        await hass.async_start()
        await hass.async_block_till_done()
        self.assertEqual(hass.states.get("automation.watch").state, "on")

    async def stop_ha(self):
        await self.hass.async_stop(force=True)

    async def change(self, key, value):
        self.hass.states.async_set(key, value, timestamp=self.now.timestamp())
        await self.hass.async_block_till_done()

    def advance(self, minutes):
        self.now += timedelta(minutes=minutes)

    async def tick(self, name="watch"):
        entity = self.hass.data[DATA_COMPONENT].get_entity("automation." + name)
        await entity.async_trigger({"trigger": {"platform": "time_pattern", "id": "minute"}})
        await self.hass.async_block_till_done()

    async def test_threshold_pause_and_recovery(self):
        await self.change(SOURCE, self.now.isoformat())
        await self.change(ENABLED, "on")
        self.advance(9)
        await self.tick()
        self.assertFalse(self.sent)
        self.advance(1)
        await self.tick()
        await self.tick()
        self.assertEqual(len(self.sent), 1)
        await self.change(ENABLED, "off")
        self.advance(1)
        await self.change(SOURCE, self.now.isoformat())
        self.assertEqual(len(self.sent), 1)
        await self.change(ENABLED, "on")
        self.assertEqual(len(self.sent), 2)
        self.assertIn("resumed", self.sent[-1])

    async def test_missing_and_future(self):
        await self.change(ENABLED, "on")
        await self.change(SOURCE, "unavailable")
        self.advance(9)
        await self.tick()
        self.assertFalse(self.sent)
        self.advance(1)
        await self.change(SOURCE, (self.now + timedelta(hours=1)).isoformat())
        self.assertEqual(len(self.sent), 1)
        await self.change(SOURCE, (self.now - timedelta(minutes=2)).isoformat())
        self.assertEqual(len(self.sent), 1)
        self.advance(1)
        await self.change(SOURCE, self.now.isoformat())
        self.assertEqual(len(self.sent), 2)

    async def test_clock_catchup_is_not_recovery(self):
        await self.change(ENABLED, "on")
        await self.change(SOURCE, (self.now + timedelta(minutes=20)).isoformat())
        self.advance(10)
        await self.tick()
        self.advance(10)
        await self.tick()
        self.assertEqual(len(self.sent), 1)
        await self.change(SOURCE, (self.now + timedelta(minutes=5)).isoformat())
        self.advance(5)
        await self.tick()
        self.assertEqual(len(self.sent), 1)
        self.advance(1)
        await self.change(SOURCE, self.now.isoformat())
        self.assertEqual(len(self.sent), 2)

    async def test_restart(self):
        await self.change(ENABLED, "on")
        await self.change(SOURCE, (self.now - timedelta(hours=1)).isoformat())
        self.assertEqual(len(self.sent), 1)
        await self.stop_ha()
        await self.start_ha()
        self.advance(15)
        await self.change(ENABLED, "on")
        await self.tick()
        self.assertEqual(len(self.sent), 1)
        await self.change(SOURCE, self.now.isoformat())
        self.assertEqual(len(self.sent), 2)


if __name__ == "__main__":
    logging.basicConfig(level=logging.ERROR)
    unittest.main(verbosity=2)
