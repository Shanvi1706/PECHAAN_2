import logging
from logging.handlers import RotatingFileHandler

logger = logging.getLogger("cyberjoar")
logger.setLevel(logging.INFO)

handler = RotatingFileHandler("logs/app.log", maxBytes=5_000_000, backupCount=3)
formatter = logging.Formatter("%(asctime)s - %(levelname)s - %(message)s")
handler.setFormatter(formatter)
logger.addHandler(handler)
