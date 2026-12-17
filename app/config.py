from dotenv import load_dotenv
import os

load_dotenv()

# ===============================
# NETPOLIZAS
# ===============================

NETPOLIZAS_URL = os.getenv("NETPOLIZAS_URL")
NETPOLIZAS_USER = os.getenv("NETPOLIZAS_USER")
NETPOLIZAS_PASSWORD = os.getenv("NETPOLIZAS_PASSWORD")

# ===============================
# PLAYWRIGHT
# ===============================

HEADLESS = False
TIMEOUT = 30000  # ms

# ===============================
# PROYECTO
# ===============================

PROJECT_NAME = "AutomatizacionNetpolizas"
VERSION = "1.0.0"


# ===============================
# GMAIL
# ===============================

GMAIL_EMAIL = os.getenv("GMAIL_EMAIL")
GMAIL_PASSWORD = os.getenv("GMAIL_PASSWORD")
IMAP_SERVER = os.getenv("IMAP_SERVER")
IMAP_PORT = int(os.getenv("IMAP_PORT"))