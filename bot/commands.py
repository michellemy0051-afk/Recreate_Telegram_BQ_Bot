import logging
import pandas as pd

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from collections import defaultdict
from telegram.constants import ParseMode
from bot.helpers import Helpers

# from bot.helpers import _save_registered_users


from telegram import Update
from telegram.ext import ApplicationBuilder, CommandHandler, MessageHandler, filters, ContextTypes


# Set up logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    force=True
)
logger = logging.getLogger(__name__)


class RealTimeBotCommands:
    """Handles bot commands."""
    def __init__(self, bot_instance):
        self.bot = bot_instance
        # self.helpers = Helpers(bot_instance=self)

    async def start_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        if not await self.bot.helpers._ensure_allowed(update, "start"):
            return
        
        user = update.effective_user
        if not user:
            return await update.effective_chat.send_message("⚠️ Could not identify user.")

        uid = int(user.id)
        logger.info("/start args=%r user_id=%s", context.args, uid)

        # If there is a token, validate it FIRST (even if user exists)
        token = context.args[0] if (context.args and len(context.args) > 0) else None
        if token:
            is_valid, message, token_data = self.bot.helpers.validate_invite_token(token)
            if not is_valid:
                return await update.effective_chat.send_message(f"⚠️ Registration failed: {message}")

            allowed = token_data.get("allowed_commands", None)

            # upsert user and update allowed_commands
            rec = self.bot.registered_users.get(uid, {})
            existing_allowed = rec.get("allowed_commands", None)
            
            if existing_allowed == []:
                keep_allowed = existing_allowed   # preserve []
            else:
                keep_allowed = allowed # may be None or a list

            rec.update({
                "username":   getattr(user, "username", None),
                "first_name": getattr(user, "first_name", None),
                "last_name":  getattr(user, "last_name", None),
                "ts":         rec.get("ts") or datetime.now(ZoneInfo("Asia/Bangkok")).isoformat(),
                "registered_via": rec.get("registered_via") or "invite_token",
                "invite_note": token_data.get("note"),
                "allowed_commands": keep_allowed,   # <-- preserve exactly (None/list/[])
            })
            self.bot.registered_users[uid] = rec
            self.bot.helpers._save_registered_users()
            logger.info("User %s saved with allowed=%r", uid, allowed)

            return await update.effective_chat.send_message(
                "✅ Invite accepted.\n"
                f"🛂 Allowed commands: "
                f"{'all' if allowed is None else (', '.join(allowed) if allowed else 'All')}\n"
                "Type /help to see available commands."
            )

        # No token supplied
        if uid in self.bot.registered_users:
            return await self.bot.commands.help_command(update, context)

        # New manual registration flow (no token)
        self.bot.registered_users[uid] = {
            "username":   getattr(user, "username", None),
            "first_name": getattr(user, "first_name", None),
            "last_name":  getattr(user, "last_name", None),
            "ts":         datetime.now(ZoneInfo("Asia/Bangkok")).isoformat(),
            "registered_via": "manual",
            # no allowed_commands field -> full access
        }
        self.bot.helpers._save_registered_users()
        return await update.effective_chat.send_message("🎉 Registered. Type /help to begin.")
    
    async def register_now(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Manual registration command (kept for backward compatibility)"""
        user = update.effective_user
        if not user:
            return await update.effective_chat.send_message("⚠️ Could not identify user.")

        uid = int(user.id)
        if uid in self.bot.registered_users:
            # Optional: refresh profile fields in case user changed username/name
            self.bot.registered_users[uid].update({
                "username":   getattr(user, "username", None),
                "first_name": getattr(user, "first_name", None),
                "last_name":  getattr(user, "last_name", None),
                "ts":         self.bot.registered_users[uid].get("ts") or datetime.now(ZoneInfo("Asia/Bangkok")).isoformat(),
            })
            self.bot.helpers._save_registered_users()
            return await update.effective_chat.send_message("✅ You are already registered!")

        # New registration
        self.bot.registered_users[uid] = {
            "username":   getattr(user, "username", None),
            "first_name": getattr(user, "first_name", None),
            "last_name":  getattr(user, "last_name", None),
            "ts":         datetime.now(ZoneInfo("Asia/Bangkok")).isoformat(),
            "registered_via": "manual",
        }
        self.bot.helpers._save_registered_users()

        await update.effective_chat.send_message(
            f"🎉 Welcome, {user.first_name or 'User'}! You are now registered.\n"
            "Please get started by typing in `/help`."
        )


    async def help_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        if not await self.bot.helpers._ensure_allowed(update, "start"):
            return
        
        user = update.effective_user

        # Command catalog (titles + usage)
        catalog = {
            "dist": {
                "title": "Deposit Channel Distribution (Specific date)",
                "lines": [
                    "`/dist a <YYYYMMDD>`: all countries",
                    "`/dist <COUNTRY> <YYYYMMDD>`: e.g., `/dist TH 20250901`",
                ],
            },
            "apf": {
                "title": "Acquisition Performance (Rolling 3 days)",
                "lines": [
                    "`/apf a`: all countries",
                    "`/apf <COUNTRY>`: e.g., `/apf TH`",
                ],
            },
            "dpf": {
                "title": "Deposit Performance (Rolling 3 days)",
                "lines": [
                    "`/dpf a`: all countries",
                    "`/dpf <COUNTRY>`: e.g., `/dpf PH`",
                ],
            },
            # ✅ Add these two
            "pmh_total": {
                "title": "Payment Health — Total (Specific date)",
                "lines": [
                    "`/pmh_total A <YYYYMMDD>`",
                    "`/pmh_total <COUNTRY> <YYYYMMDD>`",
                ],
            },
            "pmh_provider": {
                "title": "Payment Health — Providers (Specific date)",
                "lines": [
                    "`/pmh_provider A <YYYYMMDD>`",
                    "`/pmh_provider <COUNTRY> <YYYYMMDD>`",
                ],
            },
             "pmh_method": {
                "title": "Payment Health — Methods (Specific date)",
                "lines": [
                    "`/pmh_method A <YYYYMMDD>`",
                    "`/pmh_method <COUNTRY> <YYYYMMDD>`",
                ],
            },
        }

        # 🔑 Determine visibility by chat context
        visible_cmds = self.bot.helpers._visible_commands_for_chat(update)

        if not visible_cmds:
            return await update.effective_chat.send_message(
                "🔒 No commands are enabled in this chat. Please contact an admin."
            )

        # Build help text
        parts = [self.bot.table_renderer.stylize("🤖 *REALTIME REPORT BOT*\n", style="sans_bold")]


        # 1) Normal sections (skip pmh_* to avoid duplicates)
        for cmd in visible_cmds:
            # ✅ FIX 1: Correctly skip only pmh_ commands
            if cmd.startswith("pmh_"):
                continue
            
            # Make sure the command exists in the catalog before trying to access it
            if cmd in catalog:
                section = catalog[cmd]
                parts.append(f"*{section['title']}*")
                for line in section["lines"]:
                    parts.append(f"• {line}")
                parts.append("") # blank line

        # 2) Combined Payment Health block (only if at least one is visible)
        show_pmh_total = "pmh_total" in visible_cmds
        show_pmh_provider = "pmh_provider" in visible_cmds
        show_pmh_method = "pmh_method" in visible_cmds

        # ✅ FIX 2: Include pmh_method in the check
        if show_pmh_total or show_pmh_provider or show_pmh_method:
            parts.append("*Payment Health Report (Specific date)*")
            if show_pmh_total:
                parts.append(" • *Total*")
                parts.append("   `/pmh_total a <YYYYMMDD>`")
                parts.append("   `/pmh_total <COUNTRY> <YYYYMMDD>`")

            if show_pmh_provider:
                parts.append(" • *Providers*")
                parts.append("   `/pmh_provider a <YYYYMMDD>`")
                parts.append("   `/pmh_provider <COUNTRY> <YYYYMMDD>`")

            if show_pmh_method:
                parts.append(" • *Method*")
                parts.append("   `/pmh_method a <YYYYMMDD>`")
                parts.append("   `/pmh_method <COUNTRY> <YYYYMMDD>`")
            parts.append("") # blank line

        # Common footer
        parts.append(f"*📍 Supported Countries:* {self.bot.config.APF_ALLOWED}")
        parts.append("*🕒 Timezone:* GMT+7\n")
        parts.append("_Please reduce your font size if the table appears misaligned_")

        text = "\n".join(parts)
        await update.effective_chat.send_message(text, parse_mode=ParseMode.MARKDOWN, disable_web_page_preview=True)


    async def apf_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE):

        if not await self.bot.helpers._ensure_allowed(update, "apf"):
            return

        try:
            if not context.args:
                return await update.effective_chat.send_message(
                    "Please type the correct function: `/apf a` or `/apf <COUNTRY>` (TH, PH, BD, PK)",
                    parse_mode=ParseMode.MARKDOWN,
                )

            sel = context.args[0].upper().strip()
            if sel == "A":
                selected_country = None
                scope_label = "all countries"
            else:
                if sel not in self.bot.config.APF_ALLOWED:
                    return await update.effective_chat.send_message(
                        f"❌ Unsupported country `{sel}`. Allowed: {', '.join(sorted(self.bot.config.APF_ALLOWED))}"
                    )
                selected_country = sel
                scope_label = sel

            rows = await self.bot.bq_client.execute_apf_query(selected_country)
            if not rows:
                return await update.effective_chat.send_message(f"No data for {scope_label}.")

            country_groups = {}
            for row in rows:
                row["group"] = str(row["group"]).replace("PH96G1", "96G1")\
                        .replace("PHBLG", "BLG")\
                        .replace("1", "").replace("2", "")\
                        .replace("KZG", "KZO").replace("PHK", "KZO").replace("IDK", "KZO").replace("PKK", "KZO")
                
                row["group"] = self.bot.helpers.normalize_brand(row["group"])
                country = row.get("country", "Unknown")
                if country not in country_groups:
                    country_groups[country] = []
                country_groups[country].append(row)

            current_time, date_range = self.bot.helpers.get_date_range_header()
            header_text = (
                f"📊 *Acquisition Summary* \n"
                f"⏰ Data up to {current_time} (GMT+7) for each day \n"
                f"📅 Date range: {date_range[2]} → {date_range[0]}"
            )
            # await update.effective_chat.send_message(header_text, parse_mode=ParseMode.MARKDOWN, disable_web_page_preview=True)
            await self.bot.table_renderer.send_apf_tables(update, country_groups, max_width=52, max_length=2400)

        except Exception as e:
            logger.exception("Error in /apf")
            await update.effective_chat.send_message(
                f"Error: `{e}`\nLocation: {self.bot.config.BQ_LOCATION}", 
                parse_mode=ParseMode.MARKDOWN
            )

    async def dist_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """
        /dist: exact-date distribution in NATIVE currency.
        Usage:
          /dist a 20250901
          /dist TH 20250901
        """
        if not await self.bot.helpers._ensure_allowed(update, "dist"):
            return
        try:
            if len(context.args) < 2:
                return await update.effective_chat.send_message(
                    "Usage: `/dist a <YYYYMMDD>` or `/dist <COUNTRY> <YYYYMMDD>`",
                    parse_mode=ParseMode.MARKDOWN
                )

            selector = context.args[0].upper().strip()
            date_str = context.args[1].strip()

            # Parse target date
            try:
                target_date = self.bot.helpers._parse_target_date(date_str)  # 'YYYY-MM-DD'
            except ValueError:
                return await update.effective_chat.send_message(
                    "❌ Invalid date format. Use `YYYYMMDD` (e.g., `20250901`).",
                    parse_mode=ParseMode.MARKDOWN
                )

            # Country filter
            if selector == "A":
                selected_country_value = None
                target_label = "all countries"
            else:
                if selector not in self.bot.config.APF_ALLOWED:
                    return await update.effective_chat.send_message(
                        f"❌ Unsupported country `{selector}`. "
                        f"Allowed: {', '.join(sorted(self.bot.config.APF_ALLOWED))}",
                        parse_mode=ParseMode.MARKDOWN
                    )
                selected_country_value = selector
                target_label = selector

            # Query BQ: exact date + native currency
            rows = await self.bot.bq_client.execute_dist_query(target_date, selected_country_value)

            if not rows:
                return await update.effective_chat.send_message(
                    f"No results for {target_label} on {target_date}.",
                    parse_mode=ParseMode.MARKDOWN
                )

            # Group rows by country
            country_groups: dict[str, list[dict]] = {}
            for r in rows:
                c = (r.get("country") or "") or "Unknown"
                country_groups.setdefault(c, []).append(r)

            # Header
            header_text = (
                f"📊 *Deposit Channel Distribution* \n"
                f"⏰ Date: {target_date}\n"

            )
            await update.effective_chat.send_message(header_text, parse_mode=ParseMode.MARKDOWN, disable_web_page_preview=True)

            # Render (table_renderer handles native currency keys)
            await self.bot.table_renderer.send_channel_distribution(update, country_groups, max_width=72)

        except Exception as e:
            logging.exception("Error in /dist")
            await update.effective_chat.send_message(
                f"Error: `{e}`\nLocation: {self.bot.config.BQ_LOCATION}",
                parse_mode=ParseMode.MARKDOWN
            )

    async def dpf_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        if not await self.bot.helpers._ensure_allowed(update, "dpf"):
            return
        
        try:
            if not context.args:
                return await update.effective_chat.send_message(
                    f"Usage: `/dpf a` or `/dpf <COUNTRY>` ({self.bot.config.APF_ALLOWED})",
                    parse_mode=ParseMode.MARKDOWN,
                )

            sel = context.args[0].upper().strip()
            if sel == "A":
                selected_country = None
                scope_label = "all countries"
            else:
                if sel not in self.bot.config.APF_ALLOWED:
                    return await update.effective_chat.send_message(
                        f"❌ Unsupported country `{sel}`. Allowed: {', '.join(sorted(self.bot.config.APF_ALLOWED))}",
                        parse_mode=ParseMode.MARKDOWN,
                    )
                selected_country = sel
                scope_label = sel

            rows = await self.bot.bq_client.execute_dpf_query(selected_country)
            if not rows:
                return await update.effective_chat.send_message(f"No deposit data for {scope_label}.")

            country_groups: dict[str, list[dict]] = {}
            for r in rows:
                r["group"] = str(r["group"]).replace("PH96G1", "96G1")\
                        .replace("PHBLG", "BLG")\
                        .replace("1", "").replace("2", "")\
                        .replace("KZG", "KZO").replace("PHK", "KZO").replace("IDK", "KZO").replace("PKK", "KZO")
                
                r["group"] = self.bot.helpers.normalize_brand(r["group"])
                c = (r.get("country") or "") or "Unknown"
                country_groups.setdefault(c, []).append(r)

            current_time, date_range = self.bot.helpers.get_date_range_header()
            header_text = (
                f"💸 *Deposit Performance* \n"
                f"⏰ Data up to {current_time} (GMT+7) for each day \n"
                f"📅 Date range: {date_range[2]} → {date_range[0]}\n"
                "`%` ~ Percent vs. latest day’s total"
            )
            # await update.effective_chat.send_message(header_text, parse_mode=ParseMode.MARKDOWN, disable_web_page_preview=True)

            await self.bot.table_renderer.send_dpf_tables(update, country_groups, max_width=52)

        except Exception as e:
            logger.exception("Error in /dpf")
            await update.effective_chat.send_message(
                f"Error: `{e}`\nLocation: {self.bot.config.BQ_LOCATION}",
                parse_mode=ParseMode.MARKDOWN
            )


    # --- Shared Core Function ---
    async def _pmh_command_core(self, update: Update, context: ContextTypes.DEFAULT_TYPE, mode: str):
        """
        Core logic for PMH commands (total/provider/method).
        mode: 'total', 'provider', or 'method'
        """
        if not await self.bot.helpers._ensure_allowed(update, f"pmh_{mode}"):
            return

        try:
            if len(context.args) < 2:
                return await update.effective_chat.send_message(
                    f"Usage:\n`/pmh_{mode} <COUNTRY/A> <YYYYMMDD>`",
                    parse_mode=ParseMode.MARKDOWN
                )

            selector = context.args[0].upper().strip()
            date_str = context.args[1].strip()

            try:
                target_date = self.bot.helpers._parse_target_date(date_str)
            except ValueError:
                return await update.effective_chat.send_message("❌ Invalid date format. Use `YYYYMMDD`.")

            if selector == "A":
                countries_to_process = self.bot.config.APF_ALLOWED
            else:
                if selector not in self.bot.config.APF_ALLOWED:
                    return await update.effective_chat.send_message(f"❌ Unsupported country: `{selector}`.")
                countries_to_process = [selector]

            for country_code in countries_to_process:
                # --- SIMPLIFIED: Always call the same query function ---
                rows = await self.bot.bq_client.execute_pmh_query(target_date, country_code)
                
                if not rows:
                    await update.effective_chat.send_message(f"ℹ️ No data found for {country_code} on {target_date}.")
                    continue

                df = pd.DataFrame(rows)
                if mode == "total":
                    await self.bot.table_renderer.send_pmh_total(update, df, target_date)
                elif mode == "provider":
                    await self.bot.table_renderer.send_provider_summaries(update, df, target_date)
                elif mode == "method":
                    await self.bot.table_renderer.send_method_summaries(update, df, target_date)

        except Exception as e:
            logger.exception(f"Error in /pmh_{mode}")
            await update.effective_chat.send_message(
                f"An error occurred in /pmh_{mode}: `{e}`", parse_mode=ParseMode.MARKDOWN
            )
    
    # --- Individual Commands ---
    async def pmh_total_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Handles /pmh_total command."""
        await self._pmh_command_core(update, context, mode="total")

    async def pmh_provider_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Handles /pmh_provider command."""
        await self._pmh_command_core(update, context, mode="provider")

    async def pmh_method_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Handles /pmh_provider command."""
        await self._pmh_command_core(update, context, mode="method")


    async def pmh_week_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """
        /pmh_week <COUNTRY/A> <YYYYMMDD>
        Aggregates Mon -> as-of day (GMT+7). Also shows +/- % vs last week same span.
        """
        if not await self.bot.helpers._ensure_allowed(update, "pmh_total"):  # reuse same permission bucket
            return
        try:
            if len(context.args) < 2:
                return await update.effective_chat.send_message(
                    "Usage:\n`/pmh_week <COUNTRY/A> <YYYYMMDD>`",
                    parse_mode=ParseMode.MARKDOWN
                )

            selector = context.args[0].upper().strip()
            date_str = context.args[1].strip()
            try:
                as_of_date = self.bot.helpers._parse_target_date(date_str)  # 'YYYY-MM-DD'
            except ValueError:
                return await update.effective_chat.send_message("❌ Invalid date format. Use `YYYYMMDD`.")

            if selector == "A":
                countries_to_process = self.bot.config.APF_ALLOWED
            else:
                if selector not in self.bot.config.APF_ALLOWED:
                    return await update.effective_chat.send_message(f"❌ Unsupported country: `{selector}`.")
                countries_to_process = [selector]

            for country_code in countries_to_process:
                rows = await self.bot.bq_client.execute_pmh_week_query(as_of_date, country_code)
                if not rows:
                    await update.effective_chat.send_message(
                        f"ℹ️ No weekly data for {country_code} up to {as_of_date}."
                    )
                    continue

                df = pd.DataFrame(rows)
                await self.bot.table_renderer.send_pmh_week(update, df, as_of_date)

        except Exception as e:
            logger.exception("Error in /pmh_week")
            await update.effective_chat.send_message(
                f"An error occurred in /pmh_week: `{e}`",
                parse_mode=ParseMode.MARKDOWN
            )

    
    async def permission_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        # Admin guard
        if not self.bot.helpers._is_admin(update):
            msg = update.effective_message
            return await (msg.reply_text("⚠️ You are not authorized to set permissions.") if msg
                        else context.bot.send_message(update.effective_chat.id, "⚠️ You are not authorized to set permissions."))

        args = list(context.args or [])
        chat_id_override = None
        cmds_param = None

        for a in args:
            if a.startswith("-chat="):
                chat_id_override = a.split("=", 1)[1].strip()
            elif a.startswith("-cmds=") or a.startswith("-cds="):
                cmds_param = a.split("=", 1)[1].strip().lower()

        chat = update.effective_chat
        msg  = update.effective_message
        # forum/topic support
        thread_id = getattr(msg, "message_thread_id", None)

        # Resolve target chat
        if chat_id_override:
            target_chat_id = int(chat_id_override)
            target_thread_id = None  # when overriding chat id, we don't have topic info
        else:
            if not chat:
                return await context.bot.send_message(
                    update.effective_user.id,
                    "⚠️ Cannot identify chat. Use -chat=<chat_id> from DM."
                )
            target_chat_id = chat.id
            # If the group has topics, reply in the same thread
            target_thread_id = thread_id if getattr(chat, "is_forum", False) else None

        # Validate commands
        valid = self.bot.config.VALID_COMMANDS
        if not cmds_param:
            text = ("Usage: /permission -cmds=<apf,dpf,dist,pmh_total,pmh_provider|all|none>\n"
                    "Optional (from DM): -chat=<chat_id>")
            return await (msg.reply_text(text) if msg else
                        context.bot.send_message(target_chat_id, text, message_thread_id=target_thread_id))

        if cmds_param == "all":
            allowed = sorted(valid)
        elif cmds_param == "none":
            allowed = []
        else:
            parsed_in = [c.strip().lower() for c in cmds_param.split(",") if c.strip()]

            # Expand aliases (pmh -> pmh_total, pmh_provider, pmh_method)
            parsed = self.bot.helpers._expand_aliases(parsed_in)

            bad = [c for c in parsed if c not in valid]
            if bad:
                text = (
                    "⚠️ Unknown command(s): " + ", ".join(bad) + ". "
                    "Allowed: " + ", ".join(sorted(valid)) + ", or 'pmh' (shortcut), or 'all'/'none'."
                )
                return await (msg.reply_text(text) if msg else
                            context.bot.send_message(target_chat_id, text, message_thread_id=target_thread_id))

            allowed = sorted(set(parsed))

        # Save policy
        self.bot.group_policies[str(target_chat_id)] = {
            "allowed_commands": allowed,
            "set_by": int(update.effective_user.id) if update.effective_user else None,
            "ts": datetime.now(ZoneInfo("Asia/Bangkok")).isoformat(),
        }
        self.bot.helpers._save_group_policies()

        # Build confirmation text (HTML-safe)
        return await update.effective_chat.send_message(
                "✅ Group policy updated.\n"
                f"🛂 Allowed commands: "
                f"{'all' if allowed is None else (', '.join(allowed) if allowed else 'All')}\n"
                "Type /help to see available commands."
            )


    async def echo(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        logger.warning("🚀 echo() triggered!")   # WARNING always shows up
        if update.effective_message:
            logger.warning("Text received: %s", update.effective_message.text)
        else:
            logger.warning("No text in message")
        msg = update.effective_message
        user = update.effective_user
        chat = update.effective_chat

        # Only process if it's text (this handler is already text-only, but be safe)
        text = msg.text if msg else None
        if text is None:
            return

        payload = {
            "user_id": user.id if user else None,
            "chat_id": chat.id if chat else None,
            "chat_type": chat.type if chat else None,
            "text": text,
        }
        logger.info("MSG %s", payload)
        self.bot.helpers._log_event(payload)


    async def admin_create_link(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        # Admin guard
        logger.info("Admin create link requested by user_id=%s", update.effective_user.id if update.effective_user else "unknown")
        if not self.bot.helpers._is_admin(update):
            return await update.effective_chat.send_message("⚠️ You are not authorized to create invite links.")

        def _parse_ttl(s: str) -> int:
            s = s.lower().strip()
            if s.endswith("m"): return int(s[:-1]) * 60
            if s.endswith("h"): return int(s[:-1]) * 60 * 60
            if s.endswith("d"): return int(s[:-1]) * 24 * 60 * 60
            if s.endswith("mo"): return int(s[:-2]) * 30 * 24 * 60 * 60
            return int(s)  # seconds

        # Defaults
        ttl_seconds = 30 * 24 * 60 * 60
        max_uses = -1
        note: str | None = None
        allowed_commands: list[str] | None = None   # None => FULL access

        # --- Parse args robustly ---
        args = list(context.args or [])

        # 1) Pull out flags first (so they don't end up in note)
        remaining: list[str] = []
        
        for a in args:
            if a.startswith("-cmds="):
                cmds_raw = a.split("=", 1)[1]
                cmds_in = [x.strip().lower() for x in cmds_raw.split(",") if x.strip()]

                # Expand aliases (pmh -> pmh_total, pmh_provider, pmh_method)
                cmds_expanded = self.bot.helpers._expand_aliases(cmds_in)

                # Validate against known commands after expansion
                valid = self.bot.config.VALID_COMMANDS  # only the concrete commands
                bad = [c for c in cmds_expanded if c not in valid]
                if bad:
                    return await update.effective_chat.send_message(
                        "⚠️ Unknown command(s): " + ", ".join(bad) +
                        "\nAllowed: /apf, /dpf, /dist, /pmh_total, /pmh_provider, /pmh_method, or use 'pmh' shortcut"
                    )

                allowed_commands = cmds_expanded if cmds_expanded else []  # [] means block all
            else:
                remaining.append(a)

        # 2) Parse positionals: [TTL] [max_uses] [note...]
        try:
            if remaining:
                ttl_seconds = _parse_ttl(remaining[0])
            if len(remaining) >= 2 and remaining[1].lstrip("-").isdigit():
                max_uses = int(remaining[1])
                if max_uses == 0:
                    max_uses = -1
            if len(remaining) >= 3:
                note = " ".join(remaining[2:])
            elif len(remaining) == 2 and not remaining[1].lstrip("-").isdigit():
                # If 2nd arg isn't an int, treat it as part of note
                note = remaining[1]
        except Exception:
            # fall back: treat all remaining as note
            note = " ".join(remaining) if remaining else None

        bot_username = context.bot.username

        # Create link
        link = self.bot.helpers.create_invite_link(
            bot_username=bot_username,
            ttl_seconds=ttl_seconds,
            max_uses=max_uses,
            note=note,
            allowed_commands=allowed_commands,
        )

        cmds_txt = (
            "all"
            if allowed_commands is None
            else (", ".join(sorted(set(allowed_commands))) if allowed_commands else "(no commands)")
        )

        # Log what we parsed (helps debug)
        logger.info("invite_link args parsed: ttl=%s, max_uses=%s, cmds=%s, note=%r",
                    ttl_seconds, max_uses, allowed_commands, note)

        return await update.effective_chat.send_message(
            "🔗 Invite link created:\n"
            f"{link}\n\n"
            f"⏳ Expires in ~{ttl_seconds//3600}h\n"
            f"👥 Uses: {'unlimited' if max_uses == -1 else max_uses}\n"
            f"🛂 Allowed commands: {cmds_txt}\n"
            f"📝 {note or '(no note)'}"
        )
