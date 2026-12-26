# Household blueprints for Home Assistant

| Automation | What you get | Setup |
| --- | --- | --- |
| Weekly household agenda | One message with the next seven days of events and your open tasks. Use a Home Assistant notification or select another delivery action. | [Guide and example message](docs/weekly-agenda.md) · [YAML](blueprints/automation/household/weekly_agenda.yaml) |
| Night window reminder | Ask the group once about an open window. One authorized Telegram reply mutes that window for the night. | [Guide and illustrated example](docs/night-window.md) · [YAML](blueprints/automation/household/night_window.yaml) |
| Laundry pickup reminder | After a completed cycle, remind until the door opens or someone confirms pickup. | [Guide and import](docs/appliances.md#laundry-pickup) · [YAML](blueprints/automation/household/laundry_reminder.yaml) |
| Dishwasher salt and rinse aid | Repeat each low-supply warning independently until its sensor stays clear. | [Guide and import](docs/appliances.md#dishwasher-supplies) · [YAML](blueprints/automation/household/dishwasher_supplies.yaml) |
| Last successful update | Warn once when a timestamp stops advancing and confirm recovery. | [Guide and import](docs/update-watch.md) · [YAML](blueprints/automation/household/update_watch.yaml) |

## Install

To install directly from a downloaded copy, place the selected YAML file in `config/blueprints/automation/household/` in Home Assistant. Reload automations and open **Settings → Automations & scenes → Blueprints**. Select the blueprint to create an automation and choose your own entities. Each blueprint can be installed independently.

For a copy hosted on GitHub, download [the import page](docs/import.html) (on GitHub, use **Download raw file**), open the downloaded HTML in a browser and enter the repository URL. In a downloaded ZIP, open `docs/import.html` directly. Each button opens Home Assistant's import dialog for one blueprint. You can also paste the link to an individual hosted YAML file directly in the Blueprints tab. [Home Assistant import guide](https://www.home-assistant.io/docs/automation/using_blueprints/)

## Verify

The integration tests run in Home Assistant Core with fictional entities and local state. The night window tests simulate Telegram delivery and button clicks. To try the real chat flow, use a bot and group you control as described in its guide.

On a test machine with Docker, run from the repository root:

```sh
docker run --rm --network none -v "$PWD:/suite:ro" --entrypoint python \
  ghcr.io/home-assistant/home-assistant:2026.12.0 /suite/tests/weekly_agenda/test_weekly_agenda.py
docker run --rm --network none -v "$PWD:/suite:ro" --entrypoint python \
  ghcr.io/home-assistant/home-assistant:2026.12.0 /suite/tests/night_window/test_night_window.py
docker run --rm --network none -v "$PWD:/suite:ro" --entrypoint python \
  ghcr.io/home-assistant/home-assistant:2026.12.0 /suite/tests/appliances/test_appliances.py
```

The CI matrix also exercises Home Assistant 2026.11.1. No credentials are needed for these tests. [MIT license](LICENSE)
