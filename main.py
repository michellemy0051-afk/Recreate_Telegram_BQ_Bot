
import os
from bot.config import Config
from pathlib import Path
import logging
from telegram import Update
from telegram.ext import ApplicationBuilder, CommandHandler, MessageHandler, filters, ContextTypes
from bot.commands import RealTimeBotCommands
from bot.helpers import Helpers
from bot.table_renderer import TableRenderer
from bot.bq_client import BigQueryClient
from functools import partial

from dotenv import load_dotenv
# Load environment variables
load_dotenv()


# Set up logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    force=True
)
logger = logging.getLogger(__name__)


class RealTimeBot:
    def __init__(self):
        self.config = Config()
        self.commands = RealTimeBotCommands(self)
        self.helpers = Helpers(self)
        self.table_renderer = TableRenderer()
        self.bq_client = BigQueryClient(self.config)

        base_dir = Path(__file__).resolve().parent

        self.logs_dir = base_dir / "logs"
        self.logs_dir.mkdir(exist_ok=True)

        self.registered_file = self.logs_dir / "registered_users.json"
        self.registered_users = self.helpers._load_registered_users()
        
        # Initialize invite tokens
        self.tokens_file = self.logs_dir / "invite_tokens.json"
        self.invite_tokens = self.helpers._load_invite_tokens()
        self.register_secret = os.getenv("REGISTER_LINK_SECRET", "change_me_now")

        # Admins (comma-separated user IDs in env)
        raw_admins = os.getenv("ADMIN_USER_IDS", "")
        self.admin_user_ids = {int(x) for x in raw_admins.replace(" ", "").split(",") if x.strip().isdigit()}

        self.group_policies_file = self.logs_dir / "group_policies.json"
        self.group_policies = self.helpers._load_group_policies()  # { chat_id(str): {"allowed_commands":[...], "set_by": int, "ts": iso } }


        logger.info("registered_file path: %s", self.registered_file.resolve())
        logger.info("invite_tokens path:   %s", self.tokens_file.resolve())

    def run(self):
        application = ApplicationBuilder().token(self.config.TELEGRAM_TOKEN).build()
        # application.realtime_bot_instance = self  # Attach bot instance to application for access in handlers

        application.add_handler(CommandHandler("register_now", self.commands.register_now))
        application.add_handler(CommandHandler("start", self.commands.start_command))

        application.add_handler(CommandHandler("help", self.commands.help_command))
        application.add_handler(CommandHandler("apf", self.commands.apf_command))
        application.add_handler(CommandHandler("dist", self.commands.dist_command))
        application.add_handler(CommandHandler("dpf", self.commands.dpf_command))

        # # After building the Application in your startup:
        application.add_handler(CommandHandler("pmh_week", self.commands.pmh_week_command))
        application.add_handler(CommandHandler("pmh_total", self.commands.pmh_total_command))
        application.add_handler(CommandHandler("pmh_provider", self.commands.pmh_provider_command))
        application.add_handler(CommandHandler("pmh_method", self.commands.pmh_method_command))

        application.add_handler(CommandHandler("admin_create_link", self.commands.admin_create_link))
        application.add_handler(CommandHandler("permission", self.commands.permission_command))
    

        # Catch-all for logging all invalid messages
        application.add_handler(MessageHandler(filters.ALL, self.commands.echo), group=1)

        application.run_polling(poll_interval=2.0, timeout=50)

if __name__ == "__main__":
    bot = RealTimeBot()
    bot.run()
