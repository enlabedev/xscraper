import json
import logging
import os
import re
from dataclasses import dataclass
from typing import Any, Optional

from langchain_core.messages import HumanMessage, SystemMessage
from langchain_openrouter import ChatOpenRouter

logger = logging.getLogger(__name__)

# Configuration constants
DEFAULT_MODEL = "google/gemma-3-27b-it"
DEFAULT_TEMPERATURE = 0.3
DEFAULT_MAX_TOKENS = 4000
MAX_SELECTED_TWEETS = 50
DEFAULT_TIMEOUT_SECONDS = 30

# Type definitions
TweetDict = dict[str, Any]
ProcessedResult = dict[str, str]  # title, summary, url
GroupResults = dict[str, list[ProcessedResult]]


class APIKeyError(Exception):
    """Raised when required API key is missing."""

    pass


class AIProcessingError(Exception):
    """Raised when AI processing fails."""

    pass


@dataclass(frozen=True)
class AIProcessorConfig:
    """Configuration for AI processor."""

    model: str = DEFAULT_MODEL
    temperature: float = DEFAULT_TEMPERATURE
    max_tokens: int = DEFAULT_MAX_TOKENS
    timeout_seconds: int = DEFAULT_TIMEOUT_SECONDS
    max_retries: int = 3


class AIProcessor:
    """
    LLM-powered processor for filtering and summarizing tweets.

    Uses OpenRouter API to filter tweets by technical relevance
    and generate Spanish summaries for newsletter content.

    Attributes:
        config: Processor configuration.
        client: LangChain ChatOpenRouter client.
    """

    def __init__(self, config: Optional[AIProcessorConfig] = None):
        self.config = config or AIProcessorConfig()
        self._validate_api_key()
        self.client = ChatOpenRouter(
            model=self.config.model,
            api_key=os.getenv("OPENROUTER_API_KEY"),  # type: ignore[arg-type]
            temperature=self.config.temperature,
            max_tokens=self.config.max_tokens,
        )

    def _validate_api_key(self) -> None:
        """Validate that required API key is present."""
        api_key = os.getenv("OPENROUTER_API_KEY")
        if not api_key:
            logger.error("OPENROUTER_API_KEY environment variable not set")
            raise APIKeyError(
                "OPENROUTER_API_KEY environment variable is required. Please set it in .env file."
            )
        if len(api_key) < 10:
            logger.error("OPENROUTER_API_KEY appears to be invalid")
            raise APIKeyError("OPENROUTER_API_KEY appears to be invalid")

    def _build_system_prompt(self) -> str:
        return """You are an expert technology news curator and senior software developer.

Your task is to filter a list of recent tweets under a specific category.
Select ONLY tweets that provide real value:
- Tool or library releases and announcements
- Actionable technical tutorials or tips
- Market trends backed by concrete data
- Relevant technical experiences with useful context

Discard without exception:
- Spam, memes, or humor with no informational value
- Empty self-promotion without technical content
- Personal complaints or repetitive threads
- Opinions without data or supporting context

Respond ONLY with valid JSON. No extra text, no markdown fences."""

    def _build_user_prompt(self, tweets: list[TweetDict], group_name: str) -> str:
        tweets_text = "\n".join(
            f"Tweet {i}:\nTexto: {t.get('text', '')}\n"
            f"Likes: {t.get('metrics', {}).get('likes', '0')}\n"
            f"URL: {t.get('url', '')}\n---"
            for i, t in enumerate(tweets, 1)
        )

        return f"""Category: "{group_name}"

Tweets to analyze:
{tweets_text}

Filter and select a maximum of {MAX_SELECTED_TWEETS} tweets with real technical value.

Response format (strict JSON, no markdown):
[
{{
    "title": "Short descriptive title of the news (max 8 words in spanish)",
    "summary": "2-3 lines in Spanish explaining what it is and why it is relevant",
    "url": "URL of the original tweet"
}}
]"""

    def _parse_response(self, content: str, group_name: str) -> list[ProcessedResult]:
        """Parse JSON response from LLM."""
        try:
            json_match = re.search(r"\[.*\]", content, re.DOTALL)
            if not json_match:
                logger.warning("No JSON array found in response for %s", group_name)
                return []

            results = json.loads(json_match.group())

            validated = []
            for item in results:
                if isinstance(item, dict) and all(k in item for k in ("title", "summary", "url")):
                    validated.append(
                        {
                            "title": str(item.get("title", "")),
                            "summary": str(item.get("summary", "")),
                            "url": str(item.get("url", "")),
                        }
                    )

            return validated

        except json.JSONDecodeError as e:
            logger.error("JSON parse error for %s: %s", group_name, e)
            return []

    async def process_tweets(
        self, tweets: list[TweetDict], group_name: str
    ) -> list[ProcessedResult]:
        """
        Process tweets for a single group.

        Args:
            tweets: List of tweet dictionaries.
            group_name: Name of the hashtag group.

        Returns:
            List of processed tweet summaries.
        """
        if not tweets:
            logger.debug("No tweets to process for group: %s", group_name)
            return []

        try:
            system_prompt = SystemMessage(content=self._build_system_prompt())
            user_prompt = HumanMessage(content=self._build_user_prompt(tweets, group_name))

            response = await self.client.ainvoke([system_prompt, user_prompt])

            results = self._parse_response(str(response.content), group_name)
            logger.info("Processed %d tweets for group: %s", len(results), group_name)
            return results

        except Exception as e:
            logger.error("Error processing tweets for %s: %s", group_name, e)
            raise AIProcessingError(f"Failed to process group {group_name}: {e}") from e

    async def process_all_groups(self, tweets_by_group: dict[str, list[TweetDict]]) -> GroupResults:
        """Process tweets for all groups sequentially."""
        results: GroupResults = {}

        for group_name, tweets in tweets_by_group.items():
            logger.info("Processing group: %s", group_name)
            try:
                processed = await self.process_tweets(tweets, group_name)
                results[group_name] = processed
            except AIProcessingError:
                logger.exception("Failed to process group %s, skipping", group_name)
                results[group_name] = []

        return results


__all__ = [
    "AIProcessor",
    "AIProcessorConfig",
    "AIProcessingError",
    "APIKeyError",
    "TweetDict",
    "ProcessedResult",
    "GroupResults",
]


if __name__ == "__main__":
    import asyncio

    from dotenv import load_dotenv

    load_dotenv()

    async def main():
        try:
            processor = AIProcessor()

            sample_tweets = [
                {
                    "text": "Just released a new Python library for async HTTP requests",
                    "url": "https://x.com/test/status/1",
                    "metrics": {"likes": "150"},
                },
                {
                    "text": "Check out this amazing Django tutorial!",
                    "url": "https://x.com/test/status/2",
                    "metrics": {"likes": "89"},
                },
            ]

            result = await processor.process_tweets(sample_tweets, "Test Group")
            print(result)
        except APIKeyError as e:
            print(f"Configuration error: {e}")
            raise SystemExit(1) from e

    asyncio.run(main())
