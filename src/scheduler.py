import asyncio
import logging
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Callable, Optional

import yaml
from apscheduler.schedulers.blocking import BlockingScheduler
from apscheduler.triggers.cron import CronTrigger

from src.ai_processor import AIProcessor
from src.email_sender import EmailSender
from src.scraper import XScraper

logger = logging.getLogger(__name__)

DEFAULT_CONFIG_PATH = "config/hashtags.yaml"
DEFAULT_HOURS = [8, 13, 17]
DEFAULT_TIMEZONE = "America/New_York"


@dataclass(frozen=True)
class SchedulerConfig:
    hours: Optional[list[int]] = None
    timezone: str = DEFAULT_TIMEZONE

    def __post_init__(self):
        if self.hours is None:
            object.__setattr__(self, "hours", DEFAULT_HOURS)


class JobExecutionError(Exception):
    pass


class NewsScheduler:
    def __init__(self, config_path: str = DEFAULT_CONFIG_PATH):
        self.config_path = config_path
        self.config = self._load_config(config_path)
        self.run_callback: Optional[Callable[[], Any]] = None
        self.scheduler = BlockingScheduler()

    @staticmethod
    def _load_config(config_path: str) -> SchedulerConfig:
        from pathlib import Path

        config_file = Path(config_path)
        if not config_file.exists():
            logger.warning("Config file not found: %s, using defaults", config_path)
            return SchedulerConfig()

        with open(config_path, "r", encoding="utf-8") as f:
            raw_config = yaml.safe_load(f) or {}

        scheduler_config = raw_config.get("scheduler", {})

        return SchedulerConfig(
            hours=scheduler_config.get("hours", DEFAULT_HOURS),
            timezone=scheduler_config.get("timezone", DEFAULT_TIMEZONE),
        )

    def set_callback(self, callback: Callable[[], Any]) -> None:
        self.run_callback = callback

    def _run_job(self) -> None:
        if not self.run_callback:
            logger.warning("No callback set for scheduler, skipping job")
            return

        logger.info("Starting scheduled job at %s", datetime.now())

        try:
            result = self.run_callback()
            if asyncio.iscoroutine(result):
                try:
                    asyncio.run(result)
                except RuntimeError:
                    loop = asyncio.get_event_loop()
                    if loop.is_running():
                        asyncio.create_task(result)
                    else:
                        loop.run_until_complete(result)
            logger.info("Scheduled job completed successfully")
        except Exception as e:
            logger.error("Error in scheduled job: %s", e)
            raise JobExecutionError(f"Job failed: {e}") from e

    def schedule_jobs(self) -> None:
        hours = self.config.hours
        timezone = self.config.timezone

        assert hours is not None
        for hour in hours:
            job_id = f"newsletter_{hour}"
            existing_job = self.scheduler.get_job(job_id)
            if existing_job:
                logger.warning("Job with ID %s already exists, skipping", job_id)
                continue

            self.scheduler.add_job(
                self._run_job,
                CronTrigger(hour=hour, minute=0, timezone=timezone),
                id=job_id,
                name=f"Newsletter at {hour}:00",
                replace_existing=True,
            )
            logger.info("Scheduled job for %d:00 (%s)", hour, timezone)

    def start(self) -> None:
        self.schedule_jobs()
        logger.info("Scheduler started. Press Ctrl+C to stop.")
        try:
            self.scheduler.start()
        except (KeyboardInterrupt, SystemExit):
            logger.info("Scheduler stopping...")
            self.shutdown()
            logger.info("Scheduler stopped")

    def shutdown(self, wait: bool = True) -> None:
        logger.info("Shutting down scheduler (wait=%s)", wait)
        self.scheduler.shutdown(wait=wait)

    def run_once(self) -> None:
        logger.info("Running job once immediately")
        self._run_job()


def run_manually():
    async def main():
        scraper = XScraper()
        processor = AIProcessor()
        sender = EmailSender()

        await scraper.init_browser()

        tweets_by_group = await scraper.fetch_all_groups()
        processed_data = await processor.process_all_groups(tweets_by_group)
        results = sender.send_all_newsletters(processed_data)

        await scraper.close()

        return results

    return asyncio.run(main())


__all__ = [
    "NewsScheduler",
    "SchedulerConfig",
    "JobExecutionError",
    "run_manually",
]


if __name__ == "__main__":
    scheduler = NewsScheduler()
    scheduler.set_callback(run_manually)
    scheduler.run_once()
