import logging
import os
import re
from dataclasses import dataclass
from datetime import datetime
from typing import Optional

import resend

logger = logging.getLogger(__name__)

# Configuration constants
DEFAULT_FROM_NAME = "XScrapper"

# Type definitions
EmailContent = dict[str, str]  # title, summary, url
GroupEmails = dict[str, list[EmailContent]]
SendResults = dict[str, bool]


class EmailValidationError(Exception):
    """Raised when email validation fails."""

    pass


class EmailSendError(Exception):
    """Raised when email sending fails."""

    pass


@dataclass(frozen=True)
class EmailConfig:
    """Configuration for email sender."""

    api_key: Optional[str] = None
    from_email: Optional[str] = None
    to_email: Optional[str] = None
    from_name: str = DEFAULT_FROM_NAME


def _validate_email(email: str, field_name: str) -> str:
    """
    Validate email address format.

    Args:
        email: Email address to validate.
        field_name: Name of the field for error messages.

    Returns:
        Validated email address.

    Raises:
        EmailValidationError: If email format is invalid.
    """
    if not email:
        raise EmailValidationError(f"{field_name} is required")

    email_pattern = r"^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$"
    if not re.match(email_pattern, email):
        raise EmailValidationError(f"Invalid email format: {email}")

    return email.lower()


def _sanitize_html(text: str) -> str:
    """
    Sanitize text for safe HTML insertion.

    Escapes HTML entities to prevent XSS attacks.

    Args:
        text: Text to sanitize.

    Returns:
        Sanitized text safe for HTML.
    """
    if not text:
        return ""

    html_escape_table = {
        "&": "&amp;",
        "<": "&lt;",
        ">": "&gt;",
        '"': "&quot;",
        "'": "&#x27;",
        "/": "&#x2F;",
    }

    return "".join(html_escape_table.get(c, c) for c in text)


class EmailSender:
    """
    Email newsletter sender using Resend API.

    Handles HTML generation and delivery of processed tweet
    newsletters to subscribers.

    Attributes:
        config: Email configuration.
        is_configured: Whether all required settings are present.
    """

    def __init__(self, config: Optional[EmailConfig] = None):
        self.config = config or EmailConfig(
            api_key=os.getenv("RESEND_API_KEY"),
            from_email=os.getenv("EMAIL_FROM"),
            to_email=os.getenv("EMAIL_TO"),
        )

        self._is_configured = False
        self._validated_from: Optional[str] = None
        self._validated_to: Optional[str] = None

        self._validate_config()
        self._setup_resend()

    def _validate_config(self) -> None:
        """Validate email configuration."""
        try:
            if self.config.api_key:
                self._validated_from = _validate_email(self.config.from_email or "", "from_email")
                self._validated_to = _validate_email(self.config.to_email or "", "to_email")
                self._is_configured = True
            else:
                logger.warning("RESEND_API_KEY not configured")
        except EmailValidationError as e:
            logger.error("Email configuration error: %s", e)
            self._is_configured = False

    def _setup_resend(self) -> None:
        """Initialize Resend client."""
        if self.config.api_key:
            resend.api_key = self.config.api_key

    @property
    def is_configured(self) -> bool:
        """Check if sender is properly configured."""
        return self._is_configured

    def _build_email_html(self, group_name: str, processed_tweets: list[EmailContent]) -> str:
        """Build HTML email content with sanitized tweet data."""
        date_str = datetime.now().strftime("%d/%m/%Y")

        tweets_html = "".join(
            f"""
            <div style="margin-bottom: 20px; padding: 15px; border-left: 3px solid #1da1f2; background: #f7f9fa;">
                <p style="margin: 0 0 10px 0; color: #14171a; font-size: 14px; font-weight: bold;">{_sanitize_html(tweet.get("title", ""))}</p>
                <p style="margin: 0 0 10px 0; color: #14171a; font-size: 14px;">{_sanitize_html(tweet.get("summary", ""))}</p>
                <a href="{_sanitize_html(tweet.get("url", ""))}" style="color: #1da1f2; text-decoration: none; font-size: 12px;">View original tweet</a>
            </div>
            """
            for tweet in processed_tweets
        )

        return f"""<!DOCTYPE html>
<html>
<head>
    <meta charset="utf-8">
    <style>
        body {{ font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif; }}
        .container {{ max-width: 600px; margin: 0 auto; padding: 20px; }}
        .header {{ background: #14171a; color: white; padding: 20px; text-align: center; }}
        .content {{ padding: 20px; }}
        .footer {{ text-align: center; padding: 20px; color: #657786; font-size: 12px; }}
    </style>
</head>
<body>
    <div class="container">
        <div class="header">
            <h2 style="margin: 0;">Newsletter {group_name}</h2>
            <p style="margin: 5px 0 0 0; font-size: 14px; color: #657786;">{date_str}</p>
        </div>
        <div class="content">
            {tweets_html}
        </div>
        <div class="footer">
            <p>Automatically generated by XScrapper</p>
        </div>
    </div>
</body>
</html>"""

    def send_newsletter(self, group_name: str, processed_tweets: list[EmailContent]) -> bool:
        """
        Send newsletter for a specific group.

        Args:
            group_name: Name of the newsletter group.
            processed_tweets: List of processed tweet content.

        Returns:
            True if email was sent successfully, False otherwise.
        """
        if not self._is_configured:
            logger.error("Email sender not configured")
            return False

        if not processed_tweets:
            logger.warning("No tweets to send for group: %s", group_name)
            return False

        try:
            subject = f"Newsletter {group_name} - {datetime.now().strftime('%d/%m/%Y')}"
            html = self._build_email_html(group_name, processed_tweets)

            assert self._validated_to is not None
            email_data: resend.Emails.SendParams = {
                "from": f"{self.config.from_name} <{self._validated_from}>",
                "to": [self._validated_to],
                "subject": subject,
                "html": html,
            }

            resend.Emails.send(email_data)

            logger.info("Email sent successfully for group: %s", group_name)
            return True

        except Exception as e:
            logger.error("Error sending email for %s: %s", group_name, e)
            return False

    def send_all_newsletters(self, processed_data: GroupEmails) -> SendResults:
        """
        Send newsletters for all groups.

        Args:
            processed_data: Dictionary mapping group names to tweet content.

        Returns:
            Dictionary mapping group names to send success status.
        """
        return {
            group_name: self.send_newsletter(group_name, tweets)
            for group_name, tweets in processed_data.items()
        }


__all__ = [
    "EmailSender",
    "EmailConfig",
    "EmailValidationError",
    "EmailSendError",
    "EmailContent",
    "GroupEmails",
    "SendResults",
]


if __name__ == "__main__":
    from dotenv import load_dotenv

    load_dotenv()

    sender = EmailSender()

    sample_data = {
        "Test Group": [
            {
                "title": "Nueva librería de Python",
                "summary": "Summary",
                "url": "https://x.com/test/1",
            },
            {
                "title": "Tutorial de Django",
                "summary": "Summary",
                "url": "https://x.com/test/2",
            },
        ]
    }

    results = sender.send_all_newsletters(sample_data)
    print(results)
