from __future__ import annotations

import logging
from pathlib import Path

from mcp_db.config import LoggingConfig, load_config
from mcp_db.logging_config import setup_logging


def test_logging_config_defaults() -> None:
    cfg = LoggingConfig()
    assert cfg.file == "./data/mcp_db.log"
    assert cfg.console is False
    assert cfg.rotate_count == 10
    assert cfg.max_bytes == 10 * 1024 * 1024


def test_setup_logging_writes_to_file(tmp_path: Path) -> None:
    log_file = tmp_path / "app.log"
    setup_logging(
        logging_config=LoggingConfig(
            file=str(log_file),
            console=False,
            rotate_count=10,
        )
    )
    logging.getLogger("mcp_db.test").info("hello from test")
    for handler in logging.getLogger().handlers:
        handler.flush()

    assert log_file.exists()
    content = log_file.read_text(encoding="utf-8")
    assert "hello from test" in content


def test_setup_logging_console_and_file(tmp_path: Path) -> None:
    log_file = tmp_path / "both.log"
    setup_logging(
        logging_config=LoggingConfig(file=str(log_file), console=True, rotate_count=3),
    )
    root = logging.getLogger()
    assert len(root.handlers) == 2


def test_load_config_parses_logging_section(tmp_path: Path) -> None:
    cfg_path = tmp_path / "config.yaml"
    cfg_path.write_text(
        """
logging:
  file: ./logs/custom.log
  console: true
  rotate_count: 5
  max_bytes: 2048
  level: warning
""",
        encoding="utf-8",
    )
    config = load_config(cfg_path)
    assert config.logging.file == "./logs/custom.log"
    assert config.logging.console is True
    assert config.logging.rotate_count == 5
    assert config.logging.max_bytes == 2048
    assert config.logging.level == "warning"
