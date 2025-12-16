import os

# VALID_COMMANDS= {"apf", "dpf", "dist", "pmh_total", "pmh_provider", "pmh_method", "pmh_week"}
# LIST_VALID_COMMANDS = ["apf", "dpf", "dist", "pmh_total", "pmh_provider", "pmh_method", "pmh_week"]
# # --- Aliases ---
# PMH_ALIAS = {"pmh": ["pmh_total", "pmh_provider", "pmh_method", "pmh_week"]}

class Config:
    def __init__(self):
        self.TELEGRAM_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN")
        self.BQ_PROJECT = os.environ.get("BQ_PROJECT")
        self.BQ_LOCATION = os.environ.get("BQ_LOCATION", "asia-southeast1")
        self.APF_ALLOWED = {"TH", "PH", "BD", "PK", "BR","MX"}
        self.VALID_COMMANDS =  {"apf", "dpf", "dist", "pmh_total", "pmh_provider", "pmh_method", "pmh_week"}
        self.LIST_VALID_COMMANDS =  ["apf", "dpf", "dist", "pmh_total", "pmh_provider", "pmh_method", "pmh_week"]
        self.PMH_ALIAS = {"pmh": ["pmh_total", "pmh_provider", "pmh_method", "pmh_week"]}

        if not self.TELEGRAM_TOKEN:
            raise RuntimeError("Missing TELEGRAM_BOT_TOKEN in environment")
        if not self.BQ_PROJECT:
            raise RuntimeError("Missing BQ_PROJECT in environment")
        