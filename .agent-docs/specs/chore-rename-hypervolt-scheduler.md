# Rename to hypervolt-scheduler (container) and hypervolt-octopus-scheduler (repo)

## Problem Statement

The service now schedules charging against both the Octopus Agile and Go tariffs, but its names still say "Agile" everywhere: the deployed container is `hypervolt-agile-scheduler`, the repository and Docker image are `hypervolt-agile`, and log lines read "No Agile prices returned" or "Fetching Agile prices" even when the account is on Go. Someone reading the logs of a Go account is told about Agile prices that do not exist.

## Solution

Log lines and error messages talk about **Octopus prices** and the **Octopus client** instead of Agile. The code's `AgileClient` becomes `OctopusClient`. The service's logger and reference compose container are named `hypervolt-scheduler`. The project, README and Docker image are named `hypervolt-octopus-scheduler`. After merge, the GitHub repository is renamed and the Pi deployment is cut over to the new container, image and bind-mount directory.

## User Stories

1. As an owner on the Go tariff, I want log lines to say "Octopus prices" rather than "Agile prices", so that the logs describe what the service is actually doing.
2. As an owner reading a failed price fetch, I want the error message to name Octopus prices, so that it is accurate for whichever tariff is active.
3. As a maintainer, I want the Octopus client class and its variables named `OctopusClient` / `octopus_*`, so that code matches the glossary and both tariffs.
4. As an owner running the container, I want it, its logger and its example log file named `hypervolt-scheduler`, so that `docker ps` and log output no longer imply Agile only.
5. As a maintainer, I want the project, README and Docker image named `hypervolt-octopus-scheduler`, with the README describing Agile and Go support, so that the repository's identity matches its scope.
6. As an owner, I want the GitHub repo renamed and the Pi cut over (compose service, container, image, bind-mount directory, log file) straight after merge, so that the Pi keeps receiving image updates under the new name.

## Implementation Decisions

- **Octopus client module**: `AgileClient` is renamed `OctopusClient`. Its log and exception messages ("Fetching … prices", "Retrieved … price periods", "Failed to fetch upcoming … prices", "Failed to fetch next page of upcoming … prices") say "Octopus" instead of "Agile". The supported-product prefixes (`AGILE-`, `GO-`) and the "Only compatible with Agile and Go tariffs" message stay: they name real tariffs.
- **Scheduler module** (and the coordinator tests that build it): the injected client parameter and attributes (`agile_client`, `_agile_client`, `_agile_prices`) become `octopus_client`, `_octopus_client`, `_octopus_prices`. Warning, debug and info messages ("No … prices returned", "… prices unchanged", "New … prices received") say "Octopus prices".
- **Main entry point**: "Error closing Agile client." becomes "Error closing Octopus client."; local variable renamed.
- **Schedule builder**: the half-hourly comment refers to Octopus prices.
- **Constants**: `APP_NAME` becomes `hypervolt-scheduler`. It is the shared logger name and the name in the startup log line. Shipped extensions import `APP_NAME` by name, so the Pi's bind-mounted extension files need no change.
- **Reference compose file**: service and `container_name` become `hypervolt-scheduler`; image becomes `mholubinka1/hypervolt-octopus-scheduler:latest`.
- **CI image workflow**: `DOCKER_IMAGE` becomes `<dockerhub-user>/hypervolt-octopus-scheduler`. Docker Hub creates the repository on first push.
- **Project metadata**: `pyproject.toml` name becomes `hypervolt-octopus-scheduler`; `uv.lock` is regenerated because it embeds the project name.
- **Docs**: README title, tagline (Agile and Go), image name and `log_file` example (`/logs/hypervolt-scheduler.log`); the config template's `log_file` example; glossary title and the new **Octopus prices** term.
- **Post-merge operations** (not code): `gh repo rename hypervolt-octopus-scheduler`, update the local `origin` URL, then on the Pi: update the `pi-desktop` compose (service, container, image, bind-mount paths), move `/mnt/media/pi-media/containers/hypervolt-agile-scheduler` to `.../hypervolt-scheduler`, rename the Pi config's `log_file`, then pull and recreate.

## Testing Decisions

- Tests check external behaviour: what the service logs and what errors it raises, not identifier names.
- **Scheduler** (existing caplog tests): the "no prices returned" warnings read "No Octopus prices returned…", and those records come from the `hypervolt-scheduler` logger.
- **Octopus client** (existing tests): a failed price fetch raises `APIError` whose message names "Octopus prices".
- Compose, CI, pyproject and README renames are configuration; the CI image build verifies them.
- Prior art: `tests/schedule/test_scheduler.py` per-trigger warning wording tests; `tests/octopus/test_octopus_client.py` `pytest.raises(APIError, match=…)`.

## Out of Scope

- Historical specs, issues and ADRs under `.agent-docs/`.
- The Grafana dashboard's "Agile Prices" panel title.
- The local checkout's folder name.
- The `AGILE-` / `GO-` product-prefix logic and the tariff-compatibility message.

## Further Notes

Between merge and Pi cutover, CI pushes only the new image, so the Pi's Watchtower stops seeing updates for the old one; the cutover follows straight after merge. Check the new Docker Hub repository's visibility after the first push.

Cutover order, so two schedulers never drive the charger at once:

1. Wait for CI to publish `hypervolt-octopus-scheduler:latest`.
2. Confirm `docker pull mholubinka1/hypervolt-octopus-scheduler:latest` works on the Pi (the new Docker Hub repository may be created private), then stop and remove the old `hypervolt-agile-scheduler` container.
3. Move the bind-mount directory to `.../containers/hypervolt-scheduler/` and rename the config's `log_file`.
4. Update the `pi-desktop` compose (service, container, image, bind-mount paths), then `docker compose pull hypervolt-scheduler` and `docker compose up -d --remove-orphans hypervolt-scheduler`.
5. Confirm only `hypervolt-scheduler` runs and its log shows `Starting hypervolt-scheduler.`
