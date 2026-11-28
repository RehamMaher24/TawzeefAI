import os
from pathlib import Path

from dotenv import dotenv_values


def project_root() -> Path:
    working = Path.cwd()
    if (
        (working / "pyproject.toml").is_file()
        or (working / "DATA/jobs/curated_jobs.csv").is_file()
        or (working / "data/jobs/curated_jobs.csv").is_file()
    ):
        return working
    return Path(__file__).resolve().parents[1]


def data_root() -> Path:
    root = project_root()
    configured = os.getenv("DATA_DIR") or dotenv_values(root / ".env").get("DATA_DIR")
    if configured:
        path = Path(configured)
        return path.resolve() if path.is_absolute() else (root / path).resolve()
    uppercase = root / "DATA"
    if uppercase.is_dir():
        return uppercase
    return root / "data"
