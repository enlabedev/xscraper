import sys
from pathlib import Path
from unittest.mock import patch

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))

from src.email_sender import (
    EmailConfig,
    EmailSender,
    EmailValidationError,
    _sanitize_html,
    _validate_email,
)


class TestValidateEmail:
    """Tests for email validation."""

    def test_valid_email_returns_lowercase(self):
        """Should return lowercase email for valid input."""
        result = _validate_email("USER@EXAMPLE.COM", "test_email")
        assert result == "user@example.com"

    def test_valid_email_simple(self):
        """Should accept simple valid email."""
        result = _validate_email("test@example.com", "test_email")
        assert result == "test@example.com"

    def test_raises_on_empty_email(self):
        """Should raise EmailValidationError for empty email."""
        with pytest.raises(EmailValidationError) as exc_info:
            _validate_email("", "test_email")

        assert "test_email" in str(exc_info.value)

    def test_raises_on_none_email(self):
        """Should raise EmailValidationError for None email."""
        with pytest.raises(EmailValidationError):
            _validate_email(None, "test_email")

    def test_raises_on_invalid_format(self):
        """Should raise EmailValidationError for invalid format."""
        with pytest.raises(EmailValidationError) as exc_info:
            _validate_email("not-an-email", "test_email")

        assert "Invalid" in str(exc_info.value)

    def test_raises_on_missing_at_symbol(self):
        """Should raise for email without @."""
        with pytest.raises(EmailValidationError):
            _validate_email("userexample.com", "test_email")

    def test_raises_on_missing_domain(self):
        """Should raise for email without domain."""
        with pytest.raises(EmailValidationError):
            _validate_email("user@", "test_email")


class TestSanitizeHtml:
    """Tests for HTML sanitization."""

    def test_returns_empty_for_empty_string(self):
        """Should return empty string for empty input."""
        result = _sanitize_html("")
        assert result == ""

    def test_returns_empty_for_none(self):
        """Should return empty string for None."""
        result = _sanitize_html(None)
        assert result == ""

    def test_escapes_ampersand(self):
        """Should escape & character."""
        result = _sanitize_html("A & B")
        assert result == "A &amp; B"

    def test_escapes_less_than(self):
        """Should escape < character."""
        result = _sanitize_html("<script>")
        assert result == "&lt;script&gt;"

    def test_escapes_greater_than(self):
        """Should escape > character."""
        result = _sanitize_html("a > b")
        assert result == "a &gt; b"

    def test_escapes_double_quote(self):
        """Should escape " character."""
        result = _sanitize_html('say "hello"')
        assert result == "say &quot;hello&quot;"

    def test_escapes_single_quote(self):
        """Should escape ' character."""
        result = _sanitize_html("it's")
        assert result == "it&#x27;s"

    def test_escapes_forward_slash(self):
        """Should escape / character."""
        result = _sanitize_html("a/b")
        assert result == "a&#x2F;b"

    def test_preserves_safe_characters(self):
        """Should preserve safe characters."""
        result = _sanitize_html("Hello World! 123")
        assert result == "Hello World! 123"

    def test_prevents_xss_attack(self):
        """Should prevent basic XSS attack."""
        malicious = '<script>alert("xss")</script><img src=x onerror=alert(1)>'
        result = _sanitize_html(malicious)

        assert "<script>" not in result
        assert "&lt;script&gt;" in result


class TestEmailConfig:
    """Tests for EmailConfig dataclass."""

    def test_default_values(self):
        """Should have correct default values."""
        config = EmailConfig()
        assert config.api_key is None
        assert config.from_email is None
        assert config.to_email is None
        assert config.from_name == "XScrapper"

    def test_custom_values(self):
        """Should accept custom values."""
        config = EmailConfig(
            api_key="test-key",
            from_email="from@test.com",
            to_email="to@test.com",
            from_name="Custom",
        )
        assert config.api_key == "test-key"
        assert config.from_name == "Custom"

    def test_immutable(self):
        """Should be immutable."""
        config = EmailConfig()
        with pytest.raises(AttributeError):
            config.api_key = "new-key"


class TestEmailSender:
    """Tests for EmailSender class."""

    def test_not_configured_when_no_api_key(self):
        """Should not be configured without API key."""
        with patch.dict("os.environ", {}, clear=True):
            sender = EmailSender()
            assert sender.is_configured is False

    def test_not_configured_with_missing_env_vars(self):
        """Should not be configured with missing env vars."""
        env = {"RESEND_API_KEY": "test-key"}
        with patch.dict("os.environ", env, clear=True):
            sender = EmailSender()
            assert sender.is_configured is False

    def test_configured_with_all_env_vars(self):
        """Should be configured with all required env vars."""
        env = {
            "RESEND_API_KEY": "test-key",
            "EMAIL_FROM": "from@test.com",
            "EMAIL_TO": "to@test.com",
        }
        with patch.dict("os.environ", env, clear=True):
            sender = EmailSender()
            assert sender.is_configured is True

    def test_configured_with_valid_email_format(self):
        """Should be configured with valid email format."""
        env = {
            "RESEND_API_KEY": "test-key-1234567890",
            "EMAIL_FROM": "sender@example.com",
            "EMAIL_TO": "recipient@example.com",
        }
        with patch.dict("os.environ", env, clear=True):
            sender = EmailSender()
            assert sender.is_configured is True


class TestBuildEmailHtml:
    """Tests for HTML email building."""

    def test_builds_html_with_tweets(self):
        """Should build HTML with tweet content."""
        with patch.dict(
            "os.environ",
            {
                "RESEND_API_KEY": "test-key",
                "EMAIL_FROM": "from@test.com",
                "EMAIL_TO": "to@test.com",
            },
            clear=True,
        ):
            sender = EmailSender()
            tweets = [
                {
                    "title": "Test Title",
                    "summary": "Test Summary",
                    "url": "http://x.com/1",
                }
            ]

            html = sender._build_email_html("Test Group", tweets)

            assert "Test Group" in html
            assert "Test Title" in html
            assert "Test Summary" in html

    def test_html_sanitizes_content(self):
        """Should sanitize tweet content."""
        with patch.dict(
            "os.environ",
            {
                "RESEND_API_KEY": "test-key",
                "EMAIL_FROM": "from@test.com",
                "EMAIL_TO": "to@test.com",
            },
            clear=True,
        ):
            sender = EmailSender()
            tweets = [
                {
                    "title": '<script>alert("xss")</script>',
                    "summary": "Summary",
                    "url": "http://x.com/1",
                }
            ]

            html = sender._build_email_html("Test Group", tweets)

            assert "<script>" not in html
            assert "&lt;script&gt;" in html


class TestSendNewsletter:
    """Tests for send_newsletter method."""

    def test_returns_false_when_not_configured(self):
        """Should return False when not configured."""
        with patch.dict("os.environ", {}, clear=True):
            sender = EmailSender()
            result = sender.send_newsletter(
                "Test", [{"title": "T", "summary": "S", "url": "http://x.com/1"}]
            )

            assert result is False

    def test_returns_false_when_no_tweets(self):
        """Should return False when no tweets to send."""
        with patch.dict(
            "os.environ",
            {
                "RESEND_API_KEY": "test-key-1234567890",
                "EMAIL_FROM": "from@test.com",
                "EMAIL_TO": "to@test.com",
            },
            clear=True,
        ):
            sender = EmailSender()
            result = sender.send_newsletter("Test", [])

            assert result is False

    @patch("src.email_sender.resend.Emails.send")
    def test_returns_true_on_success(self, mock_send):
        """Should return True when email sent successfully."""
        mock_send.return_value = {"id": "test-id"}

        with patch.dict(
            "os.environ",
            {
                "RESEND_API_KEY": "test-key-1234567890",
                "EMAIL_FROM": "from@test.com",
                "EMAIL_TO": "to@test.com",
            },
            clear=True,
        ):
            sender = EmailSender()
            tweets = [{"title": "Test", "summary": "Summary", "url": "http://x.com/1"}]

            result = sender.send_newsletter("Test", tweets)

            assert result is True
            mock_send.assert_called_once()

    @patch("src.email_sender.resend.Emails.send")
    def test_returns_false_on_error(self, mock_send):
        """Should return False when sending fails."""
        mock_send.side_effect = Exception("API Error")

        with patch.dict(
            "os.environ",
            {
                "RESEND_API_KEY": "test-key-1234567890",
                "EMAIL_FROM": "from@test.com",
                "EMAIL_TO": "to@test.com",
            },
            clear=True,
        ):
            sender = EmailSender()
            tweets = [{"title": "Test", "summary": "Summary", "url": "http://x.com/1"}]

            result = sender.send_newsletter("Test", tweets)

            assert result is False


class TestSendAllNewsletters:
    """Tests for send_all_newsletters method."""

    @patch("src.email_sender.resend.Emails.send")
    def test_sends_all_groups(self, mock_send):
        """Should send newsletters for all groups."""
        mock_send.return_value = {"id": "test-id"}

        with patch.dict(
            "os.environ",
            {
                "RESEND_API_KEY": "test-key-1234567890",
                "EMAIL_FROM": "from@test.com",
                "EMAIL_TO": "to@test.com",
            },
            clear=True,
        ):
            sender = EmailSender()
            data = {
                "Group 1": [{"title": "T1", "summary": "S1", "url": "http://x.com/1"}],
                "Group 2": [{"title": "T2", "summary": "S2", "url": "http://x.com/2"}],
            }

            results = sender.send_all_newsletters(data)

            assert "Group 1" in results
            assert "Group 2" in results
            assert mock_send.call_count == 2
