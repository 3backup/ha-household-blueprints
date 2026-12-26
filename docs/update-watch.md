# Last successful update monitor

[Import the blueprint](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fgithub.com%2F3backup%2Fha-household-blueprints%2Fblob%2Fv0.3.0%2Fblueprints%2Fautomation%2Fhousehold%2Fupdate_watch.yaml) · [Read the YAML](../blueprints/automation/household/update_watch.yaml)

Use this when a slideshow, feed or background job can stall while its device remains online. Home Assistant Core 2026.11 or later is required.

1. Select a timestamp sensor that changes on successful updates. A poll time cannot prove the feed worked.
2. Create a dedicated Text helper with minimum 0, maximum 40 or more, no pattern and no initial value. It stores a timer or the last alert time across restarts.
3. Choose a Toggle helper and turn it on to start monitoring. Pick a gap longer than the normal interval, including jitter.
4. Save the automation. By default a persistent notification shows the warning and is replaced on recovery. Custom actions can use `{{ watch_message }}` and `{{ watch_event }}`.

A sensor last updated at 09:00 with a ten-minute gap is overdue at 09:10. The next check sends one alert. A fresh success after the alert sends one recovery. An unknown, missing or future timestamp starts a grace period equal to the gap. A known stale timestamp can trigger an alert immediately. Checks run on changes and every minute.

Turning off the toggle suppresses actions. Elapsed time still counts. Turning it back on evaluates the current state. An unsuccessful notification action can be retried on the next check. Use idempotent actions. The blueprint never reads images, opens sessions or restarts services.

Run the integration tests from the repository root with Docker:

```sh
docker run --rm --network none -v "$PWD:/suite:ro" --entrypoint python \
  ghcr.io/home-assistant/home-assistant:2026.12.0 /suite/tests/update_watch/test_update_watch.py
```
