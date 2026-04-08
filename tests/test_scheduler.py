import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))

from src.scheduler import (
    JobExecutionError,
    NewsScheduler,
    SchedulerConfig,
    run_manually,
)


class TestSchedulerConfig:
    """Tests for SchedulerConfig dataclass."""

    def test_default_values(self):
        """Should have correct default values."""
        config = SchedulerConfig()
        assert config.hours == [8, 13, 17]
        assert config.timezone == "America/New_York"

    def test_custom_values(self):
        """Should accept custom values."""
        config = SchedulerConfig(hours=[9, 18], timezone="UTC")
        assert config.hours == [9, 18]
        assert config.timezone == "UTC"

    def test_immutable(self):
        """Should be immutable (frozen dataclass)."""
        config = SchedulerConfig()
        with pytest.raises(AttributeError):
            config.hours = [10]


class TestLoadConfig:
    """Tests for configuration loading."""

    def test_loads_from_yaml(self, tmp_path):
        """Should load config from YAML file."""
        config_file = tmp_path / "config.yaml"
        config_file.write_text("""
scheduler:
  hours: [10, 20]
  timezone: UTC
groups: []
""")

        config = NewsScheduler._load_config(str(config_file))

        assert config.hours == [10, 20]
        assert config.timezone == "UTC"

    def test_defaults_when_file_missing(self):
        """Should use defaults when file doesn't exist."""
        config = NewsScheduler._load_config("/nonexistent/config.yaml")

        assert config.hours == [8, 13, 17]
        assert config.timezone == "America/New_York"

    def test_defaults_when_no_scheduler_section(self, tmp_path):
        """Should use defaults when scheduler section missing."""
        config_file = tmp_path / "config.yaml"
        config_file.write_text("groups: []")

        config = NewsScheduler._load_config(str(config_file))

        assert config.hours == [8, 13, 17]


class TestScheduleJobs:
    """Tests for job scheduling."""

    @pytest.fixture
    def scheduler_with_config(self, tmp_path):
        """Create scheduler with test config."""
        config_file = tmp_path / "config.yaml"
        config_file.write_text("""
scheduler:
  hours: [8]
  timezone: UTC
groups: []
""")
        return NewsScheduler(str(config_file))

    def test_adds_jobs_for_each_hour(self, scheduler_with_config):
        """Should add a job for each configured hour."""
        scheduler_with_config.schedule_jobs()

        job = scheduler_with_config.scheduler.get_job("newsletter_8")
        assert job is not None

    def test_skips_duplicate_hours(self, scheduler_with_config):
        """Should not add duplicate jobs (replace_existing=True)."""
        scheduler_with_config.schedule_jobs()
        scheduler_with_config.schedule_jobs()

        jobs = scheduler_with_config.scheduler.get_jobs()
        assert len(jobs) == 1


class TestRunJob:
    """Tests for job execution."""

    def test_runs_callback_when_set(self):
        """Should execute callback when set."""
        scheduler = NewsScheduler()
        mock_callback = MagicMock(return_value="result")
        scheduler.set_callback(mock_callback)

        scheduler._run_job()

        mock_callback.assert_called_once()

    def test_runs_async_callback(self):
        """Should handle async callback."""
        scheduler = NewsScheduler()

        async def async_callback():
            return "async result"

        scheduler.set_callback(async_callback)
        scheduler._run_job()

    def test_logs_warning_when_no_callback(self):
        """Should log warning when no callback set."""
        scheduler = NewsScheduler()

        with patch("src.scheduler.logger") as mock_logger:
            scheduler._run_job()

            mock_logger.warning.assert_called_once()

    def test_raises_on_callback_error(self):
        """Should raise JobExecutionError on callback failure."""
        scheduler = NewsScheduler()

        def failing_callback():
            raise ValueError("Test error")

        scheduler.set_callback(failing_callback)

        with pytest.raises(JobExecutionError):
            scheduler._run_job()

    def test_handles_coroutine(self):
        """Should handle coroutine returned by callback."""
        scheduler = NewsScheduler()

        async def coroutine_callback():
            return "coroutine result"

        scheduler.set_callback(coroutine_callback)

        # Should not raise - handles coroutine internally
        scheduler._run_job()


class TestShutdown:
    """Tests for scheduler shutdown."""

    def test_calls_shutdown_with_wait_true(self):
        """Should call shutdown with wait=True."""
        scheduler = NewsScheduler()

        with patch.object(scheduler.scheduler, "shutdown") as mock_shutdown:
            scheduler.shutdown(wait=True)

            mock_shutdown.assert_called_once_with(wait=True)

    def test_calls_shutdown_with_wait_false(self):
        """Should call shutdown with wait=False."""
        scheduler = NewsScheduler()

        with patch.object(scheduler.scheduler, "shutdown") as mock_shutdown:
            scheduler.shutdown(wait=False)

            mock_shutdown.assert_called_once_with(wait=False)


class TestSetCallback:
    """Tests for callback setting."""

    def test_set_callback_stores_function(self):
        """Should store callback function."""
        scheduler = NewsScheduler()

        def my_callback():
            pass

        scheduler.set_callback(my_callback)

        assert scheduler.run_callback == my_callback

    def test_set_callback_accepts_async_function(self):
        """Should accept async function as callback."""
        scheduler = NewsScheduler()

        async def async_callback():
            pass

        scheduler.set_callback(async_callback)

        assert scheduler.run_callback == async_callback


class TestStart:
    """Tests for scheduler start."""

    def test_start_schedules_and_starts(self):
        """Should schedule jobs and start scheduler."""
        scheduler = NewsScheduler()

        with (
            patch.object(scheduler, "schedule_jobs") as mock_schedule,
            patch.object(scheduler.scheduler, "start") as mock_start,
            patch.object(scheduler, "shutdown"),
        ):
            scheduler.start()

            mock_schedule.assert_called_once()
            mock_start.assert_called_once()


class TestRunOnce:
    """Tests for run_once method."""

    def test_runs_job_immediately(self):
        """Should run job immediately without scheduling."""
        scheduler = NewsScheduler()
        scheduler.set_callback = MagicMock()

        with patch.object(scheduler, "_run_job") as mock_run:
            scheduler.run_once()

            mock_run.assert_called_once()


class TestRunManually:
    """Tests for run_manually function."""

    def test_run_manually_is_callable(self):
        """Should be a callable function."""
        assert callable(run_manually)
