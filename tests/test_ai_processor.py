import json
import sys
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))

from src.ai_processor import (
    AIProcessingError,
    AIProcessor,
    AIProcessorConfig,
    APIKeyError,
)


class TestAPIKeyError:
    """Tests for APIKeyError exception."""

    def test_is_exception(self):
        """Should be an Exception."""
        assert issubclass(APIKeyError, Exception)

    def test_has_message(self):
        """Should have a message."""
        error = APIKeyError("test message")
        assert str(error) == "test message"


class TestAIProcessorConfig:
    """Tests for AIProcessorConfig dataclass."""

    def test_default_values(self):
        """Should have correct default values."""
        config = AIProcessorConfig()
        assert config.model == "google/gemma-3-27b-it"
        assert config.temperature == 0.3
        assert config.max_tokens == 4000

    def test_custom_values(self):
        """Should accept custom values."""
        config = AIProcessorConfig(
            model="custom-model",
            temperature=0.5,
            max_tokens=2000,
        )
        assert config.model == "custom-model"
        assert config.temperature == 0.5
        assert config.max_tokens == 2000

    def test_immutable(self):
        """Should be immutable."""
        config = AIProcessorConfig()
        with pytest.raises(AttributeError):
            config.model = "new-model"


class TestAIProcessorValidation:
    """Tests for API key validation."""

    def test_raises_when_no_api_key(self):
        """Should raise APIKeyError when API key is missing."""
        with patch.dict("os.environ", {}, clear=True):
            with pytest.raises(APIKeyError) as exc_info:
                AIProcessor()

            assert "OPENROUTER_API_KEY" in str(exc_info.value)

    def test_raises_when_api_key_too_short(self):
        """Should raise APIKeyError when API key is too short."""
        with patch.dict("os.environ", {"OPENROUTER_API_KEY": "short"}):
            with pytest.raises(APIKeyError) as exc_info:
                AIProcessor()

            assert "invalid" in str(exc_info.value).lower()

    def test_succeeds_with_valid_api_key(self):
        """Should initialize with valid API key."""
        with patch.dict("os.environ", {"OPENROUTER_API_KEY": "valid-api-key-123"}):
            processor = AIProcessor()
            assert processor is not None


class TestBuildSystemPrompt:
    """Tests for system prompt generation."""

    def test_returns_non_empty_string(self):
        """Should return non-empty string."""
        with patch.dict("os.environ", {"OPENROUTER_API_KEY": "valid-key-123"}):
            processor = AIProcessor()
            prompt = processor._build_system_prompt()

            assert isinstance(prompt, str)
            assert len(prompt) > 0
            assert "JSON" in prompt

    def test_contains_filtering_instructions(self):
        """Should contain filtering instructions."""
        with patch.dict("os.environ", {"OPENROUTER_API_KEY": "valid-key-123"}):
            processor = AIProcessor()
            prompt = processor._build_system_prompt()

            assert "filter" in prompt.lower()
            assert "technical" in prompt.lower()


class TestBuildUserPrompt:
    """Tests for user prompt generation."""

    def test_includes_group_name(self):
        """Should include group name in prompt."""
        with patch.dict("os.environ", {"OPENROUTER_API_KEY": "valid-key-123"}):
            processor = AIProcessor()
            tweets = [{"text": "test", "url": "http://x.com/1", "metrics": {"likes": "10"}}]

            prompt = processor._build_user_prompt(tweets, "Test Group")

            assert "Test Group" in prompt

    def test_includes_tweet_data(self):
        """Should include tweet data in prompt."""
        with patch.dict("os.environ", {"OPENROUTER_API_KEY": "valid-key-123"}):
            processor = AIProcessor()
            tweets = [
                {
                    "text": "test tweet",
                    "url": "http://x.com/1",
                    "metrics": {"likes": "150"},
                }
            ]

            prompt = processor._build_user_prompt(tweets, "Test Group")

            assert "test tweet" in prompt
            assert "150" in prompt

    def test_limits_tweets(self):
        """Should limit number of tweets in prompt."""
        with patch.dict("os.environ", {"OPENROUTER_API_KEY": "valid-key-123"}):
            processor = AIProcessor()
            tweets = [
                {
                    "text": f"tweet{i}",
                    "url": f"http://x.com/{i}",
                    "metrics": {"likes": "10"},
                }
                for i in range(100)
            ]

            prompt = processor._build_user_prompt(tweets, "Test Group")
            assert "tweet0" in prompt
            assert "tweet99" in prompt


class TestParseResponse:
    """Tests for response parsing."""

    def test_parses_valid_json(self):
        """Should parse valid JSON response."""
        with patch.dict("os.environ", {"OPENROUTER_API_KEY": "valid-key-123"}):
            processor = AIProcessor()

            content = '[{"title": "Test", "summary": "Summary", "url": "http://x.com/1"}]'
            result = processor._parse_response(content, "Test Group")

            assert len(result) == 1
            assert result[0]["title"] == "Test"

    def test_handles_invalid_json(self):
        """Should return empty list for invalid JSON."""
        with patch.dict("os.environ", {"OPENROUTER_API_KEY": "valid-key-123"}):
            processor = AIProcessor()

            result = processor._parse_response("not json [", "Test Group")

            assert result == []

    def test_filters_incomplete_items(self):
        """Should filter out items missing required fields."""
        with patch.dict("os.environ", {"OPENROUTER_API_KEY": "valid-key-123"}):
            processor = AIProcessor()

            content = (
                '[{"title": "Test"}, {"title": "Test2", "summary": "Sum", "url": "http://x.com/1"}]'
            )
            result = processor._parse_response(content, "Test Group")

            assert len(result) == 1
            assert result[0]["title"] == "Test2"

    def test_converts_values_to_strings(self):
        """Should convert all values to strings."""
        with patch.dict("os.environ", {"OPENROUTER_API_KEY": "valid-key-123"}):
            processor = AIProcessor()

            content = '[{"title": "123", "summary": "None", "url": "http://x.com/1"}]'
        result = processor._parse_response(content, "Test Group")

        assert result[0]["title"] == "123"

    def test_handles_json_decode_error(self):
        """Should return empty list on JSON decode error."""
        with patch.dict("os.environ", {"OPENROUTER_API_KEY": "valid-key-123"}):
            processor = AIProcessor()

            with patch("re.search") as mock_search:
                mock_search.return_value = MagicMock(
                    group=MagicMock(side_effect=json.JSONDecodeError("msg", "", 0))
                )

                result = processor._parse_response("[invalid]", "Test Group")

                assert result == []

    def test_handles_malformed_json_response(self):
        """Should return empty list for malformed JSON response."""
        with patch.dict("os.environ", {"OPENROUTER_API_KEY": "valid-key-123"}):
            processor = AIProcessor()

            result = processor._parse_response("{invalid: json}", "Test Group")

            assert result == []


class TestProcessTweets:
    """Tests for tweet processing."""

    @pytest.mark.asyncio
    async def test_returns_empty_for_empty_tweets(self):
        """Should return empty list for empty tweets."""
        with patch.dict("os.environ", {"OPENROUTER_API_KEY": "valid-key-123"}):
            processor = AIProcessor()

            result = await processor.process_tweets([], "Test Group")

            assert result == []

    @pytest.mark.asyncio
    async def test_processes_tweets_successfully(self):
        """Should process tweets with valid response."""
        with patch.dict("os.environ", {"OPENROUTER_API_KEY": "valid-key-123"}):
            processor = AIProcessor()
            processor.client = MagicMock()

            mock_response = MagicMock()
            mock_response.content = (
                '[{"title": "Test", "summary": "Summary", "url": "http://x.com/1"}]'
            )
            processor.client.ainvoke = AsyncMock(return_value=mock_response)

            tweets = [{"text": "test", "url": "http://x.com/1", "metrics": {"likes": "10"}}]
            result = await processor.process_tweets(tweets, "Test Group")

            assert len(result) == 1

    @pytest.mark.asyncio
    async def test_raises_on_api_error(self):
        """Should raise AIProcessingError on API failure."""
        with patch.dict("os.environ", {"OPENROUTER_API_KEY": "valid-key-123"}):
            processor = AIProcessor()
            processor.client = MagicMock()
            processor.client.ainvoke = AsyncMock(side_effect=Exception("API Error"))

            tweets = [{"text": "test", "url": "http://x.com/1", "metrics": {"likes": "10"}}]

            with pytest.raises(AIProcessingError):
                await processor.process_tweets(tweets, "Test Group")


class TestProcessAllGroups:
    """Tests for processing all groups."""

    @pytest.mark.asyncio
    async def test_processes_all_groups(self):
        """Should process all groups."""
        with patch.dict("os.environ", {"OPENROUTER_API_KEY": "valid-key-123"}):
            processor = AIProcessor()
            processor.process_tweets = AsyncMock(return_value=[{"title": "Test"}])

            tweets_by_group = {
                "Group 1": [{"text": "test1"}],
                "Group 2": [{"text": "test2"}],
            }

            result = await processor.process_all_groups(tweets_by_group)

            assert "Group 1" in result
            assert "Group 2" in result
            assert processor.process_tweets.call_count == 2

    @pytest.mark.asyncio
    async def test_continues_on_group_failure(self):
        """Should continue processing other groups if one fails."""
        with patch.dict("os.environ", {"OPENROUTER_API_KEY": "valid-key-123"}):
            processor = AIProcessor()

            async def mock_process(tweets, group_name):
                if group_name == "Group 1":
                    raise AIProcessingError("fail")
                return [{"title": "Test"}]

            processor.process_tweets = mock_process

            tweets_by_group = {
                "Group 1": [{"text": "test1"}],
                "Group 2": [{"text": "test2"}],
            }

            result = await processor.process_all_groups(tweets_by_group)

            assert result["Group 1"] == []
            assert result["Group 2"] == [{"title": "Test"}]
