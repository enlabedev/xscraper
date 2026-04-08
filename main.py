import argparse
import asyncio
import logging
import sys
from pathlib import Path

from dotenv import load_dotenv

from src.ai_processor import AIProcessor
from src.email_sender import EmailSender
from src.scheduler import NewsScheduler, run_manually
from src.scraper import XScraper

load_dotenv()

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    handlers=[
        logging.StreamHandler(sys.stdout),
    ],
)
logger = logging.getLogger(__name__)

DEFAULT_CONFIG_PATH = "config/hashtags.yaml"


def _validate_config_path(config_path: str) -> Path:
    path = Path(config_path)
    if not path.exists():
        raise FileNotFoundError(f"Configuration file not found: {config_path}")
    if not path.is_file():
        raise ValueError(f"Configuration path is not a file: {config_path}")
    return path


async def run_pipeline(headless: bool = True) -> dict:
    logger.info("Starting XScrapper pipeline (headless=%s)", headless)

    scraper = XScraper()
    processor = AIProcessor()
    sender = EmailSender()

    try:
        await scraper.init_browser(headless=headless)

        logger.info("Fetching tweets for all groups...")
        tweets_by_group = await scraper.fetch_all_groups()

        total_tweets = sum(len(tweets) for tweets in tweets_by_group.values())
        logger.info("Fetched %d tweets across %d groups", total_tweets, len(tweets_by_group))

        logger.info("Processing tweets with AI...")
        processed_data = await processor.process_all_groups(tweets_by_group)

        total_processed = sum(len(tweets) for tweets in processed_data.values())
        logger.info("Processed %d tweets", total_processed)

        logger.info("Sending newsletters...")
        results = sender.send_all_newsletters(processed_data)

        success_count = sum(1 for v in results.values() if v)
        logger.info("Sent %d/%d newsletters successfully", success_count, len(results))

        return results

    except Exception:
        logger.exception("Pipeline failed with unhandled exception")
        raise

    finally:
        await scraper.close()
        logger.info("Pipeline completed")


def main():
    parser = argparse.ArgumentParser(
        description="XScrapper - Automated Newsletter Generator",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "--run-now",
        action="store_true",
        help="Run the pipeline immediately",
    )
    parser.add_argument(
        "--schedule",
        action="store_true",
        help="Start the scheduler (runs at configured hours)",
    )
    parser.add_argument(
        "--config",
        type=str,
        default=DEFAULT_CONFIG_PATH,
        help="Path to configuration file",
    )
    parser.add_argument(
        "--headless",
        action="store_true",
        default=True,
        help="Run browser in headless mode (default: True)",
    )
    parser.add_argument(
        "--no-headless",
        action="store_false",
        dest="headless",
        help="Run browser in visible mode (useful for debugging)",
    )

    args = parser.parse_args()

    try:
        config_path = _validate_config_path(args.config)
    except (FileNotFoundError, ValueError) as e:
        logger.error("%s", e)
        sys.exit(1)

    if args.schedule:
        logger.info("Starting scheduler mode with config: %s", config_path)
        scheduler = NewsScheduler(str(config_path))
        scheduler.set_callback(run_manually)
        scheduler.start()
    elif args.run_now:
        logger.info("Running pipeline once (headless=%s)", args.headless)
        results = asyncio.run(run_pipeline(headless=args.headless))
        logger.info("Results: %s", results)
    else:
        parser.print_help()


if __name__ == "__main__":
    main()
