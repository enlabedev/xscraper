import sys
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))

from main import _validate_config_path, run_pipeline


class TestValidateConfigPath:
    """Tests for config path validation."""

    def test_valid_config_path_returns_path(self, tmp_path):
        """Valid config file should return Path object."""
        config_file = tmp_path / "test_config.yaml"
        config_file.write_text("groups: []")

        result = _validate_config_path(str(config_file))

        assert isinstance(result, Path)
        assert result == config_file

    def test_nonexistent_path_raises_file_not_found(self):
        """Nonexistent config file should raise FileNotFoundError."""
        with pytest.raises(FileNotFoundError):
            _validate_config_path("/nonexistent/path/config.yaml")

    def test_directory_raises_value_error(self, tmp_path):
        """Directory path should raise ValueError."""
        with pytest.raises(ValueError):
            _validate_config_path(str(tmp_path))


class TestRunPipeline:
    """Tests for pipeline execution."""

    @pytest.fixture
    def mock_components(self):
        """Mock all pipeline components."""
        with (
            patch("main.XScraper") as mock_scraper,
            patch("main.AIProcessor") as mock_processor,
            patch("main.EmailSender") as mock_sender,
        ):
            scraper_instance = AsyncMock()
            scraper_instance.init_browser = AsyncMock()
            scraper_instance.close = AsyncMock()
            scraper_instance.fetch_all_groups = AsyncMock(
                return_value={"Test Group": [{"text": "test tweet", "url": "http://x.com/1"}]}
            )
            mock_scraper.return_value = scraper_instance

            processor_instance = MagicMock()
            processor_instance.process_all_groups = AsyncMock(
                return_value={
                    "Test Group": [{"title": "Test", "summary": "Summary", "url": "http://x.com/1"}]
                }
            )
            mock_processor.return_value = processor_instance

            sender_instance = MagicMock()
            sender_instance.send_all_newsletters = MagicMock(return_value={"Test Group": True})
            mock_sender.return_value = sender_instance

            yield {
                "scraper": scraper_instance,
                "processor": processor_instance,
                "sender": sender_instance,
            }

    @pytest.mark.asyncio
    async def test_run_pipeline_success(self, mock_components):
        """Pipeline should complete successfully with valid data."""
        result = await run_pipeline(headless=True)

        assert result == {"Test Group": True}
        mock_components["scraper"].init_browser.assert_called_once_with(headless=True)
        mock_components["scraper"].close.assert_called_once()

    @pytest.mark.asyncio
    async def test_run_pipeline_closes_browser_on_error(self, mock_components):
        """Browser should close even if pipeline fails."""
        mock_components["scraper"].fetch_all_groups = AsyncMock(
            side_effect=Exception("Network error")
        )

        with pytest.raises(Exception, match="Network error"):
            await run_pipeline(headless=True)

        mock_components["scraper"].close.assert_called_once()

    @pytest.mark.asyncio
    async def test_run_pipeline_logs_correctly(self, mock_components, caplog):
        """Pipeline should log expected messages."""
        import logging

        caplog.set_level(logging.INFO)

        await run_pipeline(headless=True)

        assert "Starting XScrapper pipeline" in caplog.text
        assert "Pipeline completed" in caplog.text


class TestMainCLI:
    """Tests for CLI argument parsing."""

    def test_headless_default_true(self):
        """Default headless should be True."""
        import main as main_module

        with patch.object(main_module, "run_pipeline") as mock_pipeline:
            with patch("sys.argv", ["main.py", "--run-now"]):
                main_module.main()
                mock_pipeline.assert_called_once_with(headless=True)

    def test_no_headless_flag_sets_false(self):
        """--no-headless should set headless to False."""
        import main as main_module

        with patch.object(main_module, "run_pipeline") as mock_pipeline:
            with patch("sys.argv", ["main.py", "--run-now", "--no-headless"]):
                main_module.main()
                mock_pipeline.assert_called_once_with(headless=False)

    def test_invalid_config_exits_with_error(self):
        """Invalid config path should exit with code 1."""
        import main as main_module

        with patch("sys.argv", ["main.py", "--run-now", "--config", "/nonexistent.yaml"]):
            with patch.object(main_module, "asyncio"):
                with pytest.raises(SystemExit) as exc_info:
                    main_module.main()

                assert exc_info.value.code == 1
