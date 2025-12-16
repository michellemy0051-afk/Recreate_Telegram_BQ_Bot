from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
import logging
import json
import json
import hmac, hashlib, base64, secrets, time 

from telegram import Update
from telegram.ext import ApplicationBuilder, CommandHandler, MessageHandler, filters, ContextTypes

# Set up logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    force=True
)
logger = logging.getLogger(__name__)

# ---- unicode "font" converter ----
STYLES = {
    "mono":          {"A":0x1D670, "a":0x1D68A, "0":0x1D7F6},  # Mathematical Monospace
    "sans":          {"A":0x1D5A0, "a":0x1D5BA, "0":0x1D7E2},  # Sans-serif
    "sans_bold":     {"A":0x1D5D4, "a":0x1D5EE, "0":0x1D7EC},  # Sans-serif Bold
    "serif_bold":    {"A":0x1D400, "a":0x1D41A, "0":0x1D7CE},  # Bold
    "serif_italic":  {"A":0x1D434, "a":0x1D44E, "0":None},     # Italic (no special digits)
    "serif_bi":      {"A":0x1D468, "a":0x1D482, "0":None},     # Bold Italic
    "fullwidth":     {"A":0xFF21,  "a":0xFF41,  "0":0xFF10, "space":0x3000},  # Ｆｕｌｌｗｉｄｔｈ
}

class Helpers:
    def __init__(self, bot_instance):
        # store bot instance inside helper
        self.bot = bot_instance

    def format_number(value, width):
        """Format a number with commas and right-align it."""
        try:
            num = int(value)
            formatted = f"{num:,}"
        except (ValueError, TypeError):
            formatted = str(value)
        
        return formatted.rjust(width)

    def truncate_text(text, max_width):
        """Truncate text to fit in the specified width."""
        text = str(text)
        if len(text) > max_width:
            return text[:max_width-1] + "…"
        return text.ljust(max_width)

    def normalize_brand(self, b):
                KEEP_BRANDS = {"96G", "BLG", "WDB"}
                s = "" if b is None else str(b).strip()
                s = s.rstrip("12").upper()      # optional: drop trailing 1/2, normalize case
                return s if s in KEEP_BRANDS else "KZO"

    def _expand_aliases(self, cmds: list[str]) -> list[str]: #<--------------------New add self
        out = []
        for c in cmds:
            c = c.lower().strip()
            if c in self.bot.config.PMH_ALIAS:
                out.extend(self.bot.config.PMH_ALIAS[c])
            else:
                out.append(c)
        return out

    def _parse_target_date(self, date_str: str):
        """Parse YYYYMMDD -> 'YYYY-MM-DD' string; raise on invalid."""
        dt = datetime.strptime(date_str, "%Y%m%d")  # will raise ValueError if bad
        return dt.strftime("%Y-%m-%d")

    def get_date_range_header(self):
        """Get the current time and date range for the header."""
        now_bkk = datetime.now(ZoneInfo("Asia/Bangkok"))
        current_time = now_bkk.strftime("%H:%M")
        current_date = now_bkk.strftime("%Y-%m-%d")
        
        dates = [
            current_date,
            (now_bkk - timedelta(days=1)).strftime("%Y-%m-%d"),
            (now_bkk - timedelta(days=2)).strftime("%Y-%m-%d")
        ]
        return current_time, dates

    def stylize(text: str, style: str = "mono") -> str:
        spec = STYLES.get(style)
        if not spec:
            raise ValueError(f"Unknown style '{style}'. Try: {', '.join(STYLES)}")

        out = []
        for ch in text:
            o = ch
            if "A" <= ch <= "Z" and spec.get("A") is not None:
                o = chr(spec["A"] + (ord(ch) - ord("A")))
            elif "a" <= ch <= "z" and spec.get("a") is not None:
                o = chr(spec["a"] + (ord(ch) - ord("a")))
            elif "0" <= ch <= "9" and spec.get("0") is not None:
                o = chr(spec["0"] + (ord(ch) - ord("0")))
            elif ch == " " and style == "fullwidth" and "space" in spec:
                o = chr(spec["space"])  # optional fullwidth space
            out.append(o)
        return "".join(out)

    def _visible_commands_for_chat(self, update: Update) -> list[str]:
        """
        Return the list of commands visible in the current context.
        - If chat has a group policy -> use that (applies to everyone in the chat).
        - Else -> fall back to per-user allowed commands (None => all).
        """
        chat = update.effective_chat
        user = update.effective_user
        all_cmds = self.bot.config.LIST_VALID_COMMANDS

        # Group policy?
        if chat and chat.type in ("group", "supergroup"):
            policy = self.bot.group_policies.get(str(chat.id))
            if policy is not None:
                allowed = policy.get("allowed_commands") or []
                # normalize and filter
                allowed_norm = [c for c in all_cmds if c in set(x.lower() for x in allowed)]
                return allowed_norm

        # No group policy -> per-user
        allowed_user = self.bot.helpers._user_allowed_commands(int(user.id) if user else -1)  # None => full
        if allowed_user is None:
            return all_cmds
        return [c for c in all_cmds if c in allowed_user]

    def _load_group_policies(self) -> dict:
        try:
            if self.bot.group_policies_file.exists():
                with self.bot.group_policies_file.open("r", encoding="utf-8") as f:
                    data = json.load(f)
                    if isinstance(data, dict):
                        return data
        except Exception:
            logger.exception("Failed to load group_policies.json; starting empty")
        return {}

    def _save_group_policies(self) -> None:
        try:
            with self.bot.group_policies_file.open("w", encoding="utf-8") as f:
                json.dump(self.bot.group_policies, f, ensure_ascii=False, indent=2)
        except Exception:
            logger.exception("Failed to save group_policies.json")

    async def _ensure_allowed(self, update: Update, cmd: str) -> bool:
        """
        Returns True if user can run `cmd` in this chat.
        
        1. Private Chats: Only ADMINS are allowed.
        2. Groups: Enforce Group Policy first, then User Whitelist.
        """
        user = update.effective_user
        chat = update.effective_chat
        msg = update.effective_message

        # --- NEW: Block non-admins in Private Chats (DM) ---
        if chat.type in ("private", "PRIVATE"):
            print("PRIVATE")
            if not self.bot.helpers._is_admin(update):
                if msg:
                    await msg.reply_text("⛔ Access denied. Please contact an administrator for permission.")
                return False
            # If Admin in DM, allow everything (or you can apply specific logic here)
            return True
        # ---------------------------------------------------

        cmd = cmd.lower()

        # 1) If the chat is a group/supergroup and has a policy, enforce it for everyone.
        if chat.type in ("group", "supergroup"):
            policy = self.bot.group_policies.get(str(chat.id))
            if policy is not None:
                allowed = set(c.lower() for c in (policy.get("allowed_commands") or []))
                if cmd in allowed:
                    return True
                # Group policy denies
                if msg:
                    await msg.reply_text(
                        "⛔ This command is disabled in this group.\n"
                        f"Allowed here: /{', /'.join(sorted(allowed))}" if allowed else "No commands enabled here."
                    )
                return False

        # 2) No group policy → check per-user whitelist (None = full)
        allowed_user = self.bot.helpers._user_allowed_commands(user.id)
        if allowed_user is None or cmd in allowed_user:
            return True

        if msg:
            await msg.reply_text(
                "⛔ This command is not enabled for you.\n"
                f"Allowed: /{', /'.join(sorted(allowed_user)) if allowed_user else 'all'}\n"
                f"Ask an admin for permission."
            )
        return False

    def _load_invite_tokens(self) -> dict:
        """Load invite tokens from logs/invite_tokens.json."""
        try:
            if self.bot.tokens_file.exists():
                with self.bot.tokens_file.open("r", encoding="utf-8") as f:
                    data = json.load(f)
                    return data.get("tokens", {})
        except Exception:
            logger.exception("Failed to load invite_tokens.json; starting fresh")
        return {}

    def _save_invite_tokens(self) -> None:
        """Save invite tokens to logs/invite_tokens.json."""
        try:
            with self.bot.tokens_file.open("w", encoding="utf-8") as f:
                json.dump({"tokens": self.bot.invite_tokens}, f, ensure_ascii=False, indent=2)
        except Exception:
            logger.exception("Failed to save invite_tokens.json")



    def _load_registered_users(self) -> dict[int, dict]:
        """
        Load registered users from logs/registered_users.json.
        Supports old schema: {"user_ids": [int, ...]}
        New schema: {"users": [{"user_id": int, "username": str|None, "first_name": str|None,
                                "last_name": str|None, "ts": iso8601}, ...]}
        Returns in-memory mapping: { user_id: {username, first_name, last_name, ts} }
        """
        try:
            if self.bot.registered_file.exists():
                with self.bot.registered_file.open("r", encoding="utf-8") as f:
                    data = json.load(f)

                # New schema
                if isinstance(data, dict) and "users" in data and isinstance(data["users"], list):
                    users = {}
                    for u in data["users"]:
                        uid = u.get("user_id")
                        if isinstance(uid, int):
                            users[uid] = {
                                "username":   u.get("username"),
                                "first_name": u.get("first_name"),
                                "last_name":  u.get("last_name"),
                                "ts":         u.get("ts"),
                                "allowed_commands": u.get("allowed_commands"),  # <-- KEEP
                            }
                    return users

                # Old schema (backward compatible): {"user_ids": [...]}
                if isinstance(data, dict) and "user_ids" in data and isinstance(data["user_ids"], list):
                    return {int(uid): {"username": None, "first_name": None, "last_name": None, "ts": None}
                            for uid in data["user_ids"]}

        except Exception:
            logger.exception("Failed to load registered_users.json")
        return {}

    def _save_registered_users(bot) -> None:
        """
        Save in new schema: {"users": [ ... ]}, stable, human-readable ordering.
        """
        try:
            out = {
                "users": [
                    {
                        "user_id":   int(uid),
                        "username":  info.get("username"),
                        "first_name": info.get("first_name"),
                        "last_name":  info.get("last_name"),
                        "ts":         info.get("ts"),
                        "allowed_commands": info.get("allowed_commands"),  # <-- SAVE

                    }
                    for uid, info in sorted(bot.registered_users.items(), key=lambda kv: kv[0])
                ]
            }
            with bot.registered_file.open("w", encoding="utf-8") as f:
                json.dump(out, f, ensure_ascii=False, indent=2)
        except Exception:
            logger.exception("Failed to save registered_users.json")

    def validate_invite_token(self, token: str) -> tuple[bool, str, dict | None]:
        """
        Validate an invite token and return (is_valid, message, token_data).
        If valid, increments usage count and saves tokens.
        
        Returns:
            (True, "success", token_data) if valid
            (False, error_message, None) if invalid
        """
        try:
            # Decode the token
            def _b64url_decode(s: str) -> bytes:
                # Add padding if needed
                padding = 4 - (len(s) % 4)
                if padding != 4:
                    s += "=" * padding
                return base64.urlsafe_b64decode(s.encode())

            def _verify_signature(secret: str, msg: bytes, sig: str) -> bool:
                expected = hmac.new(secret.encode(), msg, hashlib.sha256).hexdigest()[:16]
                return hmac.compare_digest(expected, sig)

            # Decode token
            try:
                raw = _b64url_decode(token)
                decoded = raw.decode()
            except Exception:
                return False, "Invalid token format", None

            # Parse token components
            parts = decoded.split(":")
            if len(parts) != 3:
                return False, "Malformed token", None

            invite_id, exp_str, sig = parts

            # Verify signature
            msg = f"{invite_id}:{exp_str}".encode()
            if not _verify_signature(self.bot.register_secret, msg, sig):
                return False, "Invalid token signature", None

            # Check if token exists in our records
            if invite_id not in self.bot.invite_tokens:
                return False, "Token not found", None

            token_data = self.bot.invite_tokens[invite_id]

            # Check if revoked
            if token_data.get("revoked", False):
                return False, "Token has been revoked", None

            # Check expiry
            exp_time = int(exp_str)
            if time.time() > exp_time:
                return False, "Token has expired", None

            # Check usage limits
            max_uses = token_data.get("max_uses", -1)
            current_uses = token_data.get("uses", 0)
            
            if max_uses != -1 and current_uses >= max_uses:
                return False, "Token usage limit reached", None

            # Token is valid - increment usage
            token_data["uses"] = current_uses + 1
            self.bot.helpers._save_invite_tokens()

            return True, "Valid token", token_data

        except Exception as e:
            logger.exception("Error validating invite token")
            return False, f"Token validation error: {str(e)}", None

    def create_invite_link(
        self,
        *,
        bot_username: str,
        ttl_seconds: int = 30 * 24 * 60 * 60,  # 1 month default
        max_uses: int = -1,                     # -1 = unlimited until expiry
        note: str | None = None,
        allowed_commands: list[str] | None = None,   # <--- NEW
    ) -> str:
        """
        Create a signed deep-link invite usable at:
        https://t.me/<bot_username>?start=<token>

        Persists server-side state in logs/invite_tokens.json:
        {
            "tokens": {
            "<invite_id>": {
                "exp": <unix_ts>,
                "max_uses": -1|int,
                "uses": 0,
                "note": "...",
                "revoked": false,
                "created_at": "ISO-8601"
            },
            ...
            }
        }

        Return: the deep-link URL (string).
        """

        # ---- local helpers (no external deps required) ----
        def _b64url(b: bytes) -> str:
            return base64.urlsafe_b64encode(b).decode().rstrip("=")

        def _sign(secret: str, msg: bytes) -> str:
            return hmac.new(secret.encode(), msg, hashlib.sha256).hexdigest()[:16]

        # ---- build signed token ----
        invite_id = secrets.token_hex(8)  # 16-hex id
        exp = int(time.time()) + int(ttl_seconds)
        msg = f"{invite_id}:{exp}".encode()
        sig = _sign(self.bot.register_secret, msg)
        raw = f"{invite_id}:{exp}:{sig}".encode()
        token = _b64url(raw)

        # ---- persist server-side metadata ----
        self.bot.invite_tokens[invite_id] = {
            "exp": int(exp),
            "max_uses": int(max_uses),
            "uses": 0,
            "note": note,
            "revoked": False,
            "created_at": datetime.now(ZoneInfo("Asia/Bangkok")).isoformat(),
            "allowed_commands": sorted(set(allowed_commands or [])),  # <--- persist
        }
        self.bot.helpers._save_invite_tokens()

        # ---- return deep link ----
        return f"https://t.me/{bot_username}?start={token}"

    def _is_admin(self, update: Update) -> bool:
        u = update.effective_user
        return bool(u and int(u.id) in self.bot.admin_user_ids)

    async def admin_create_link(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        # Admin guard
        logger.info("Admin create link requested by user_id=%s", update.effective_user.id if update.effective_user else "unknown")
        if not self.bot._is_admin(update):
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
                cmds_expanded = self.bot.Helpers._expand_aliases(self, cmds_in)

                # Validate against known commands after expansion
                valid = self.bot.VALID_COMMANDS  # only the concrete commands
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
        link = self.bot.create_invite_link(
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

    def _load_registered_users(self) -> dict[int, dict]:
        """
        Load registered users from logs/registered_users.json.
        Supports old schema: {"user_ids": [int, ...]}
        New schema: {"users": [{"user_id": int, "username": str|None, "first_name": str|None,
                                "last_name": str|None, "ts": iso8601}, ...]}
        Returns in-memory mapping: { user_id: {username, first_name, last_name, ts} }
        """
        try:
            if self.bot.registered_file.exists():
                with self.bot.registered_file.open("r", encoding="utf-8") as f:
                    data = json.load(f)

                # New schema
                if isinstance(data, dict) and "users" in data and isinstance(data["users"], list):
                    users = {}
                    for u in data["users"]:
                        uid = u.get("user_id")
                        if isinstance(uid, int):
                            users[uid] = {
                                "username":   u.get("username"),
                                "first_name": u.get("first_name"),
                                "last_name":  u.get("last_name"),
                                "ts":         u.get("ts"),
                                "allowed_commands": u.get("allowed_commands"),  # <-- KEEP
                            }
                    return users

                # Old schema (backward compatible): {"user_ids": [...]}
                if isinstance(data, dict) and "user_ids" in data and isinstance(data["user_ids"], list):
                    return {int(uid): {"username": None, "first_name": None, "last_name": None, "ts": None}
                            for uid in data["user_ids"]}

        except Exception:
            logger.exception("Failed to load registered_users.json")
        return {}

    def _save_registered_users(self) -> None:
        """
        Save in new schema: {"users": [ ... ]}, stable, human-readable ordering.
        """
        try:
            out = {
                "users": [
                    {
                        "user_id":   int(uid),
                        "username":  info.get("username"),
                        "first_name": info.get("first_name"),
                        "last_name":  info.get("last_name"),
                        "ts":         info.get("ts"),
                        "allowed_commands": info.get("allowed_commands"),  # <-- SAVE

                    }
                    for uid, info in sorted(self.bot.registered_users.items(), key=lambda kv: kv[0])
                ]
            }
            with self.bot.registered_file.open("w", encoding="utf-8") as f:
                json.dump(out, f, ensure_ascii=False, indent=2)
        except Exception:
            logger.exception("Failed to save registered_users.json")

    def _user_allowed_commands(self, user_id: int) -> set[str] | None:
        """
        Returns a set of allowed commands (lowercase) or None for full access.
        """
        info = self.bot.registered_users.get(int(user_id))
        if not info:
            return None
        allowed = info.get("allowed_commands")
        if not allowed:
            return None  # None => full access
        return {c.lower() for c in allowed}

    def _is_admin(self, update: Update) -> bool:
        u = update.effective_user
        return bool(u and int(u.id) in self.bot.admin_user_ids)
    
    def _log_event(self, payload: dict):
        try:
            now_bkk = datetime.now(ZoneInfo("Asia/Bangkok"))
            day = now_bkk.strftime("%Y%m%d")
            log_path = self.bot.logs_dir / f"events-{day}.jsonl"

            # ensure timestamp in GMT+7
            payload = dict(payload)  # avoid mutating caller's dict
            payload.setdefault("ts", now_bkk.isoformat())

            # make sure folder exists (defensive)
            self.bot.logs_dir.mkdir(parents=True, exist_ok=True)

            with log_path.open("a", encoding="utf-8") as f:
                json.dump(payload, f, ensure_ascii=False)
                f.write("\n")

            logger.info("Logged event to %s", log_path)
        except Exception:
            logger.exception("Failed to write log event")