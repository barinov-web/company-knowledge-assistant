"""Company Knowledge Assistant: answers employees' questions from internal documents."""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = ROOT / "data"
DOCS_DIR = DATA_DIR / "docs"
INDEX_DIR = DATA_DIR / "index"
QUESTIONS_DIR = DATA_DIR / "questions"
CONFIG_DIR = ROOT / "config"
RESULTS_DIR = ROOT / "results"
WORK_DIR = ROOT / "work"

ROLES = ("robotnik", "mistrz", "hr", "kierownik")

__version__ = "0.1.0"
