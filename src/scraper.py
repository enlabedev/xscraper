import asyncio
import json
import logging
import re
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any, Optional
from urllib.parse import quote

import yaml
from playwright.async_api import Browser, BrowserContext, Page, async_playwright

if TYPE_CHECKING:
    from playwright.async_api import ElementHandle

logger = logging.getLogger(__name__)

# Configuration constants
DEFAULT_CONFIG_PATH = "config/hashtags.yaml"
COOKIES_FILE = "cookies.json"
OUTPUT_DIR = Path("output")

# Timing constants
SCROLL_DELAY = 3
MAX_SCROLLS = 50
MAX_NO_PROGRESS = 3
MIN_TWEETS_IN_DOM = 5
LOGIN_CHECK_DELAY = 3
PAGE_NAVIGATION_TIMEOUT = 60000
PAGE_LOAD_TIMEOUT = 10000
TWEET_SELECTOR_TIMEOUT = 30000

# Browser constants
VALID_SAMESITE = {"Strict", "Lax", "None"}
DEFAULT_SAMESITE = "Lax"

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36"
)

BROWSER_ARGS = [
    "--disable-blink-features=AutomationControlled",
    "--disable-dev-shm-usage",
    "--disable-setuid-sandbox",
    "--no-sandbox",
    "--disable-web-security",
    "--disable-features=IsolateOrigins,site-per-process",
]

# Domain constant for maintainability
X_BASE_DOMAIN = "x.com"


# AUDIT: Dataclass for type safety and better documentation
@dataclass(frozen=True)
class ScraperConfig:
    """Configuration for the X scraper."""

    min_tweets: int = 100
    min_interactions: int = 50
    wait_between_requests_ms: int = 3000


# AUDIT: TypedDict-like structure for better type checking
TweetDict = dict[str, Any]
GroupResults = dict[str, list[TweetDict]]


try:
    from playwright_stealth import stealth_async

    STEALTH_AVAILABLE = True
except ImportError:
    STEALTH_AVAILABLE = False
    logger.warning("playwright-stealth not available, using standard configuration")


class XScraper:
    """
    Async scraper for X (Twitter) based on hashtag searches.

    Provides functionality to extract tweets filtered by minimum
    interaction counts from multiple hashtag groups.

    Attributes:
        config: Loaded configuration from YAML file.
        min_tweets: Minimum tweets to extract per group.
        min_interactions: Minimum interactions (likes + retweets + views) to filter.
        wait_between_requests: Seconds to wait between group requests.
    """

    def __init__(self, config_path: str = DEFAULT_CONFIG_PATH):
        self.config = self._load_config(config_path)
        scraper_config = self.config.get("scraper", {})
        self.min_tweets: int = scraper_config.get("min_tweets", 100)
        self.min_interactions: int = scraper_config.get("min_interactions", 50)
        self.wait_between_requests: float = (
            scraper_config.get("wait_between_requests_ms", 3000) / 1000
        )

        self.browser: Optional[Browser] = None
        self.context: Optional[BrowserContext] = None
        self.playwright: Optional[Any] = None

    @staticmethod
    def _load_config(config_path: str) -> dict[str, Any]:
        """Load configuration from YAML file."""
        with open(config_path, "r", encoding="utf-8") as f:
            result = yaml.safe_load(f)
            return result if isinstance(result, dict) else {}

    async def _save_cookies(self) -> None:
        """Save browser cookies to file for session persistence."""
        if self.context:
            cookies = await self.context.cookies()
            with open(COOKIES_FILE, "w") as f:
                json.dump(cookies, f)
            logger.info("Cookies saved to %s", COOKIES_FILE)

    @staticmethod
    def _load_cookies() -> Optional[list[dict[str, Any]]]:
        """Load cookies from file if available."""
        cookies_path = Path(COOKIES_FILE)
        if not cookies_path.exists():
            return None
        with open(cookies_path, "r") as f:
            cookies = json.load(f)
        return XScraper._normalize_cookies(cookies)

    @staticmethod
    def _normalize_cookies(cookies: list[dict]) -> list[dict]:
        """Normalize sameSite attribute for Playwright compatibility."""
        for cookie in cookies:
            same_site = cookie.get("sameSite")
            if same_site is None:
                cookie["sameSite"] = DEFAULT_SAMESITE
            elif same_site not in VALID_SAMESITE:
                cookie["sameSite"] = DEFAULT_SAMESITE
        return cookies

    async def init_browser(self, headless: bool = True) -> None:
        """Initialize Playwright browser with stealth configuration."""
        self.playwright = await async_playwright().start()

        self.browser = await self.playwright.chromium.launch(headless=headless, args=BROWSER_ARGS)
        self.context = await self.browser.new_context(
            user_agent=USER_AGENT,
            viewport={"width": 1920, "height": 1080},
            locale="es-ES",
            timezone_id="America/New_York",
            permissions=["geolocation"],
            extra_http_headers={"Accept-Language": "es-ES,es;q=0.9,en;q=0.8"},
        )

        if STEALTH_AVAILABLE:
            page = await self.context.new_page()
            await stealth_async(page)
            await page.close()
            logger.info("Stealth mode applied")

        saved_cookies = self._load_cookies()
        if saved_cookies:
            await self.context.add_cookies(saved_cookies)  # type: ignore[arg-type]
            logger.info("Cookies loaded from file")
        else:
            logger.warning("No cookies found in %s", COOKIES_FILE)
            logger.info("Please export your X.com cookies and save to %s", COOKIES_FILE)

        logger.info("Browser initialized")

    async def close(self) -> None:
        """Clean up browser resources."""
        if self.context:
            await self.context.close()
        if self.browser:
            await self.browser.close()
        if self.playwright:
            await self.playwright.stop()
        logger.info("Browser closed")

    @staticmethod
    def _build_search_url(hashtags: list[str]) -> str:
        """Build X search URL with OR-separated hashtags."""
        query = " OR ".join(hashtags)
        return f"https://{X_BASE_DOMAIN}/search?q=({quote(query)})&f=live&src=typed_query"

    async def _scroll_and_extract(self, page: Page, target: int = 100) -> list[TweetDict]:
        """Scroll page and extract tweets meeting interaction threshold."""
        tweets: list[TweetDict] = []
        seen_urls: set = set()
        scroll_attempts = 0
        last_filtered_count = 0
        no_progress_count = 0

        logger.info(
            "Starting scroll to get %d tweets (filter: >= %d interactions)",
            target,
            self.min_interactions,
        )

        while len(tweets) < target and scroll_attempts < MAX_SCROLLS:
            await page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
            await asyncio.sleep(SCROLL_DELAY)

            new_tweets = await self._extract_tweets(page, max_tweets=target * 3)

            tweets_in_dom = len(await page.query_selector_all('article[data-testid="tweet"]'))

            for tweet in new_tweets:
                url = tweet.get("url", "")
                if url and url not in seen_urls:
                    seen_urls.add(url)
                    tweets.append(tweet)

            logger.info(
                "Scroll %d: %d tweets in DOM, %d new, %d total (target: %d)",
                scroll_attempts + 1,
                tweets_in_dom,
                len(new_tweets),
                len(tweets),
                target,
            )

            if len(tweets) >= target:
                logger.info("Target reached: %d tweets", len(tweets))
                break

            if tweets_in_dom < MIN_TWEETS_IN_DOM:
                logger.info("End of content: only %d tweets in DOM", tweets_in_dom)
                break

            if len(tweets) <= last_filtered_count:
                no_progress_count += 1
                logger.info("No progress (%d/%d)", no_progress_count, MAX_NO_PROGRESS)
                if no_progress_count >= MAX_NO_PROGRESS:
                    logger.info("No progress in %d scrolls, stopping", MAX_NO_PROGRESS)
                    break
            else:
                no_progress_count = 0

            last_filtered_count = len(tweets)
            scroll_attempts += 1

        logger.info(
            "Scroll completed: %d tweets extracted in %d scrolls",
            len(tweets),
            scroll_attempts,
        )
        return tweets

    async def _extract_tweets(
        self, page: Page, max_tweets: Optional[int] = None
    ) -> list[TweetDict]:
        """Extract tweet data from page DOM elements."""
        tweets: list[TweetDict] = []
        limit = max_tweets if max_tweets is not None else self.min_tweets

        try:
            articles = await page.query_selector_all('article[data-testid="tweet"]')
        except Exception:
            return tweets

        for article in articles[:limit]:
            try:
                tweet_data = await self._extract_tweet_data(article)
                if tweet_data is None:
                    continue

                total_interactions = self._parse_interactions(
                    tweet_data["metrics"].get("likes", "0"),
                    tweet_data["metrics"].get("retweets", "0"),
                    tweet_data["metrics"].get("views", "0"),
                )

                if total_interactions >= self.min_interactions:
                    tweet_data["interactions"] = total_interactions
                    tweets.append(tweet_data)

            except Exception as e:
                logger.warning("Error extracting tweet: %s", e)
                continue

        logger.info(
            "Extracted %d tweets with >= %d interactions",
            len(tweets),
            self.min_interactions,
        )
        return tweets

    @staticmethod
    async def _extract_tweet_data(article: "ElementHandle") -> Optional[TweetDict]:
        """Extract structured data from a single tweet article element."""
        tweet_data: TweetDict = {}

        text_element = await article.query_selector('div[data-testid="tweetText"]')
        if text_element:
            tweet_data["text"] = await text_element.inner_text()

        time_element = await article.query_selector("time")
        if time_element:
            tweet_data["timestamp"] = await time_element.get_attribute("datetime")

        link_element = await article.query_selector('a[href*="/status/"]')
        if link_element:
            href = await link_element.get_attribute("href")
            tweet_data["url"] = f"https://{X_BASE_DOMAIN}{href}"

        metrics: dict[str, str] = {}
        like_elem = await article.query_selector('button[data-testid="like"]')
        if like_elem:
            metrics["likes"] = await like_elem.inner_text()

        retweet_elem = await article.query_selector('button[data-testid="retweet"]')
        if retweet_elem:
            metrics["retweets"] = await retweet_elem.inner_text()

        view_elem = await article.query_selector('a[href*="/analytics"]')
        if view_elem:
            aria_label = await view_elem.get_attribute("aria-label")
            if aria_label:
                match = re.search(r"([\d.,]+)", aria_label)
                if match:
                    metrics["views"] = match.group(1)

        tweet_data["metrics"] = metrics

        if not tweet_data.get("text") or not tweet_data.get("url"):
            return None

        return tweet_data

    @staticmethod
    def _parse_interactions(likes_str: str, retweets_str: str, views_str: str = "0") -> int:
        """Calculate total interactions from metric strings."""
        return (
            XScraper._parse_number(likes_str)
            + XScraper._parse_number(retweets_str)
            + XScraper._parse_number(views_str)
        )

    @staticmethod
    def _parse_number(s: str) -> int:
        """Parse metric string (e.g., '1.5K', '2M') to integer."""
        s = s.strip()
        if not s:
            return 0

        s_upper = s.upper()
        for unit, multiplier in {"K": 1000, "M": 1000000, "B": 1000000000}.items():
            if unit in s_upper:
                try:
                    return int(float(s_upper.replace(unit, "")) * multiplier)
                except ValueError:
                    return 0

        try:
            return int(s.replace(",", ""))
        except ValueError:
            return 0

    async def fetch_tweets_by_hashtags(
        self, group_name: str, hashtags: list[str]
    ) -> list[TweetDict]:
        """Fetch tweets for a specific hashtag group."""
        if not self.browser:
            await self.init_browser()

        assert self.context is not None
        page = await self.context.new_page()

        try:
            search_url = self._build_search_url(hashtags)
            logger.info("Fetching group: %s", group_name)
            logger.info("URL: %s", search_url)

            await page.goto(search_url, timeout=PAGE_NAVIGATION_TIMEOUT)

            try:
                await page.wait_for_load_state("domcontentloaded", timeout=PAGE_LOAD_TIMEOUT)
            except Exception:
                pass

            await page.wait_for_selector(
                'article[data-testid="tweet"]', timeout=TWEET_SELECTOR_TIMEOUT
            )
            await asyncio.sleep(LOGIN_CHECK_DELAY)

            login_wall = await page.query_selector('[data-testid="login"]')
            if login_wall:
                logger.warning("Login wall detected, cannot fetch tweets")
                return []

            tweets = await self._scroll_and_extract(page, target=self.min_tweets)
            logger.info("Total extracted for group %s: %d tweets", group_name, len(tweets))
            return tweets

        except Exception as e:
            logger.error("Error fetching tweets for %s: %s", group_name, e)
            return []
        finally:
            await page.close()

    async def fetch_all_groups(self) -> GroupResults:
        """Fetch tweets for all configured groups."""
        results: GroupResults = {}
        groups = self.config.get("groups", [])

        for group in groups:
            group_name = group.get("name")
            hashtags = group.get("hashtags", [])

            logger.info("Fetching group: %s", group_name)
            tweets = await self.fetch_tweets_by_hashtags(group_name, hashtags)
            results[group_name] = tweets

            self._save_raw_tweets(group_name, tweets)
            await asyncio.sleep(self.wait_between_requests)

        return results

    def _save_raw_tweets(self, group_name: str, tweets: list[TweetDict]) -> None:
        """Save raw tweets to JSON for debugging."""
        OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

        safe_name = re.sub(r"[()]", "", group_name.replace(" ", "_"))
        filename = OUTPUT_DIR / f"raw_tweets_{safe_name}.json"

        with open(filename, "w", encoding="utf-8") as f:
            json.dump(
                {"group": group_name, "count": len(tweets), "tweets": tweets},
                f,
                ensure_ascii=False,
                indent=2,
            )

        logger.info("Saved %d raw tweets to %s", len(tweets), filename)
