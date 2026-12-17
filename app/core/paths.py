from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent.parent

DATA = BASE_DIR / "data"

DOWNLOADS = DATA / "downloads"
INPUT = DATA / "input"
OUTPUT = DATA / "output"
LOGS = DATA / "logs"
TEMPLATES = DATA / "templates"