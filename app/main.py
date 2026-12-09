import asyncio
import logging.config
import sys
import tempfile
import time
from argparse import ArgumentParser, Namespace
from logging import Logger, getLogger
from pathlib import Path

from common.constants import APP_NAME
from common.extensions import ExtensionWrapper as GenericExtensionWrapper
from common.logging import config, configure_file_logging
from common.polling import every
from hypervolt.led import (
    THEMES_DIR,
    ExtensionWrapper,
    load_built_in_themes_for_config,
    load_custom_themes_for_config,
    load_extensions,
)
from octopus.client import OctopusClient
from octopus.postcode import is_valid_postcode
from schedule import Scheduler
from schedule.behaviour import load_threshold_extension
from schedule.coordinator import ScheduleCoordinator
from schedule.fuel_threshold_recorder import FuelThresholdRecorder

from config import ConfigLoader

_LIVENESS_FILE = Path(tempfile.gettempdir()) / "healthy"  # nosec B108

logging.config.dictConfig(config)
logger: Logger = getLogger(APP_NAME)

logger.info(f"Starting {APP_NAME}.")


def parse_args() -> Namespace:
    _parser = ArgumentParser()
    _parser.add_argument("--config-file", type=str, required=True)
    _parser.add_argument("--extensions-dir", type=str, default=None)
    _args = _parser.parse_args()
    return _args


async def _require_extensions_dir(
    args: Namespace, octopus_client: OctopusClient, config_key: str
) -> Path:
    # Shared by every extension kind (LED, threshold, ...) that needs
    # --extensions-dir -- each kind is independently optional in config.yml,
    # but any one of them being configured makes the flag required.
    if args.extensions_dir is None:
        logger.critical(
            f"{config_key} is configured in config.yml but --extensions-dir was not provided."
        )
        await octopus_client.close()
        sys.exit(1)
    return Path(args.extensions_dir)


async def main() -> None:
    try:
        args = parse_args()
        config_path = Path(args.config_file)
        config_loader = ConfigLoader(config_path)
        app_config = config_loader.get_config()
    except Exception as e:
        logger.critical(
            f"Unable to load startup configuration: {type(e).__name__}: {e}"
        )
        sys.exit(1)

    if app_config.log_file:
        configure_file_logging(app_config.log_file, app_config.log_level)

    octopus_client = await OctopusClient.create(
        api_key=app_config.octopus.api_key,
        account_number=app_config.octopus.account_number,
    )
    if not await is_valid_postcode(octopus_client.postcode):
        logger.critical(
            f"Invalid GB postcode {octopus_client.postcode}, cannot safely determine timezone."
        )
        await octopus_client.close()
        sys.exit(1)

    custom_themes = load_custom_themes_for_config(app_config.led, THEMES_DIR)
    built_in_themes = load_built_in_themes_for_config(app_config.led)

    extensions: list[ExtensionWrapper] = []
    if app_config.led and app_config.led.enabled and app_config.led.extensions:
        _extensions_dir = await _require_extensions_dir(
            args, octopus_client, "led.extensions"
        )
        extensions = await load_extensions(app_config.led.extensions, _extensions_dir)

    threshold_provider: GenericExtensionWrapper | None = None
    if app_config.extensions and app_config.extensions.threshold:
        _extensions_dir = await _require_extensions_dir(
            args, octopus_client, "extensions.threshold"
        )
        threshold_provider = await load_threshold_extension(
            app_config.extensions.threshold,
            _extensions_dir,
            app_config.schedule.frequency,
        )

    fuel_threshold_recorder: FuelThresholdRecorder | None = None
    if app_config.database is not None:
        fuel_threshold_recorder = FuelThresholdRecorder.from_config(app_config.database)
        await fuel_threshold_recorder.prepare()

    scheduler = Scheduler(
        octopus_client,
        app_config,
        threshold_provider=threshold_provider,
        fuel_threshold_recorder=fuel_threshold_recorder,
    )
    coordinator = ScheduleCoordinator(
        scheduler,
        app_config,
        custom_themes,
        extensions,
        built_in_themes=built_in_themes,
    )
    _poll = app_config.schedule.poll
    _config_mtime = config_path.stat().st_mtime

    async def run() -> None:
        if config_path.stat().st_mtime != _config_mtime:
            logger.info(f"Config change detected: {config_path}. Exiting for restart.")
            try:
                _LIVENESS_FILE.unlink()
            except FileNotFoundError:
                logger.warning(f"Liveness file not found: {_LIVENESS_FILE}.")
            sys.exit(0)
        await coordinator.run()

    try:
        await every(
            _poll,
            run,
            on_tick=lambda: _LIVENESS_FILE.write_text(str(time.time() + _poll * 4)),
        )
    finally:
        try:
            await octopus_client.close()
        except Exception:
            logger.exception("Error closing Octopus client.")
        try:
            await coordinator.close()
        except Exception:
            logger.exception("Error closing schedule coordinator.")
        for extension in extensions:
            await extension.stop()
        if threshold_provider is not None:
            await threshold_provider.stop()
        if fuel_threshold_recorder is not None:
            try:
                fuel_threshold_recorder.dispose()
            except Exception:
                logger.exception("Error closing fuel threshold recorder.")


if __name__ == "__main__":
    asyncio.run(main())
