from __future__ import annotations

import hashlib
import hmac
import json
import math
import os
import re
import secrets
import sqlite3
import time
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Generator

SESSION_TTL_SECONDS = 7 * 24 * 60 * 60
PASSWORD_ITERATIONS = 600_000
PASSWORD_RESET_TTL_SECONDS = 30 * 60
EMAIL_PATTERN = re.compile(r"^[^@\s]{1,64}@[^@\s]{1,190}\.[^@\s]{1,63}$")
TERMS_VERSION = "2027-01-01"
STALE_GENERATION_SECONDS = 2 * 60 * 60
USER_PLANS = ("free", "pro", "premium", "platinum")


def _configured_plan_credits(plan: str, default: int) -> int:
    value = int(os.environ.get(f"BICOX_{plan.upper()}_CREDITS", str(default)))
    if not 0 <= value <= 1_000_000_000:
        raise ValueError(f"BICOX_{plan.upper()}_CREDITS must be between 0 and 1,000,000,000.")
    return value


PLAN_CREDITS = {
    "free": _configured_plan_credits("free", 5),
    "pro": _configured_plan_credits("pro", 100),
    "premium": _configured_plan_credits("premium", 180),
    "platinum": _configured_plan_credits("platinum", 450),
}

_SCHEMA = """
CREATE TABLE IF NOT EXISTS accounts (
    id TEXT PRIMARY KEY,
    email TEXT NOT NULL UNIQUE COLLATE NOCASE,
    password_salt TEXT NOT NULL,
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL CHECK (role IN ('user', 'admin')),
    credits INTEGER NOT NULL CHECK (credits >= 0),
    plan TEXT NOT NULL DEFAULT 'free',
    plan_grant_period TEXT NOT NULL DEFAULT '',
    created_at INTEGER NOT NULL,
    terms_version TEXT NOT NULL DEFAULT '',
    terms_accepted_at INTEGER
);
CREATE TABLE IF NOT EXISTS sessions (
    token_hash TEXT PRIMARY KEY,
    account_id TEXT NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
    expires_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS sessions_account_id ON sessions(account_id);
CREATE TABLE IF NOT EXISTS password_reset_tokens (
    token_hash TEXT PRIMARY KEY,
    account_id TEXT NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
    created_at INTEGER NOT NULL,
    expires_at INTEGER NOT NULL,
    used_at INTEGER
);
CREATE INDEX IF NOT EXISTS password_reset_tokens_account_id ON password_reset_tokens(account_id);
CREATE TABLE IF NOT EXISTS rate_limits (
    subject_hash TEXT NOT NULL,
    bucket TEXT NOT NULL,
    window_start INTEGER NOT NULL,
    hits INTEGER NOT NULL,
    PRIMARY KEY (subject_hash, bucket)
);
CREATE TABLE IF NOT EXISTS generation_events (
    id TEXT PRIMARY KEY,
    account_id TEXT NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
    created_at INTEGER NOT NULL,
    completed_at INTEGER,
    model_id TEXT NOT NULL,
    duration_seconds INTEGER NOT NULL,
    prompt_sha256 TEXT NOT NULL,
    rights_acknowledged INTEGER NOT NULL CHECK (rights_acknowledged = 1),
    terms_version TEXT NOT NULL,
    credits_charged INTEGER NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('started', 'succeeded', 'failed'))
);
CREATE INDEX IF NOT EXISTS generation_events_account_id ON generation_events(account_id);
CREATE TABLE IF NOT EXISTS credit_ledger (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    account_id TEXT NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
    generation_id TEXT,
    amount INTEGER NOT NULL,
    reason TEXT NOT NULL,
    created_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS audit_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    actor_ref TEXT,
    action TEXT NOT NULL,
    details_json TEXT NOT NULL,
    created_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS audit_log_created_at ON audit_log(created_at);
CREATE TABLE IF NOT EXISTS schema_migrations (
    version INTEGER PRIMARY KEY,
    applied_at INTEGER NOT NULL
);
"""


class AccountError(ValueError):
    pass


class RateLimitExceeded(TimeoutError):
    def __init__(self, retry_after: int):
        self.retry_after = retry_after
        super().__init__(f"Generation rate limit reached. Retry in {retry_after} seconds.")


@contextmanager
def _database(path: Path) -> Generator[sqlite3.Connection, None, None]:
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path, timeout=15, isolation_level=None)
    connection.row_factory = sqlite3.Row
    try:
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("PRAGMA busy_timeout = 15000")
        connection.execute("PRAGMA journal_mode = WAL")
        connection.executescript(_SCHEMA)
        account_columns = {row["name"] for row in connection.execute("PRAGMA table_info(accounts)")}
        if "terms_version" not in account_columns:
            connection.execute("ALTER TABLE accounts ADD COLUMN terms_version TEXT NOT NULL DEFAULT ''")
        if "terms_accepted_at" not in account_columns:
            connection.execute("ALTER TABLE accounts ADD COLUMN terms_accepted_at INTEGER")
        plan_needs_migration = "plan" not in account_columns
        if plan_needs_migration:
            connection.execute("ALTER TABLE accounts ADD COLUMN plan TEXT NOT NULL DEFAULT 'free'")
        period_needs_migration = "plan_grant_period" not in account_columns
        if period_needs_migration:
            connection.execute("ALTER TABLE accounts ADD COLUMN plan_grant_period TEXT NOT NULL DEFAULT ''")
        plan_migration_applied = connection.execute(
            "SELECT 1 FROM schema_migrations WHERE version = 1"
        ).fetchone()
        if not plan_migration_applied:
            connection.execute("BEGIN IMMEDIATE")
            plan_migration_applied = connection.execute(
                "SELECT 1 FROM schema_migrations WHERE version = 1"
            ).fetchone()
            if not plan_migration_applied:
                current_period = datetime.now(timezone.utc).strftime("%Y-%m")
                rows = connection.execute("SELECT id, role, credits FROM accounts").fetchall()
                for row in rows:
                    plan = "admin" if row["role"] == "admin" else "free"
                    credits = row["credits"] if plan == "admin" else PLAN_CREDITS["free"]
                    connection.execute(
                        "UPDATE accounts SET plan = ?, plan_grant_period = ?, credits = ? WHERE id = ?",
                        (plan, current_period, credits, row["id"]),
                    )
                    if credits != row["credits"]:
                        connection.execute(
                            "INSERT INTO credit_ledger (account_id, amount, reason, created_at) "
                            "VALUES (?, ?, 'free_plan_migration_reset', strftime('%s','now'))",
                            (row["id"], credits - row["credits"]),
                        )
                    _audit(connection, row["id"], "subscription.plan_migrated", {"plan": plan, "credits": credits})
                connection.execute(
                    "INSERT INTO schema_migrations (version, applied_at) VALUES (1, strftime('%s','now'))"
                )
            connection.commit()
        yield connection
    finally:
        connection.close()


def _account_ref(account_id: str | None) -> str | None:
    if account_id is None:
        return None
    return hashlib.sha256(account_id.encode("utf-8")).hexdigest()


def _audit(connection: sqlite3.Connection, account_id: str | None, action: str, details: dict[str, object]) -> None:
    connection.execute(
        "INSERT INTO audit_log (actor_ref, action, details_json, created_at) VALUES (?, ?, ?, strftime('%s','now'))",
        (_account_ref(account_id), action, json.dumps(details, sort_keys=True, separators=(",", ":"))),
    )


def _current_plan_period() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m")


def _apply_monthly_plan_reset(connection: sqlite3.Connection, row: sqlite3.Row, period: str) -> int:
    if row["role"] == "admin" or row["plan"] == "admin" or row["plan_grant_period"] >= period:
        return row["credits"]
    allowance = PLAN_CREDITS[row["plan"]]
    difference = allowance - row["credits"]
    connection.execute(
        "UPDATE accounts SET credits = ?, plan_grant_period = ? WHERE id = ?",
        (allowance, period, row["id"]),
    )
    if difference:
        connection.execute(
            "INSERT INTO credit_ledger (account_id, amount, reason, created_at) "
            "VALUES (?, ?, 'monthly_plan_reset', strftime('%s','now'))",
            (row["id"], difference),
        )
    _audit(connection, row["id"], "subscription.monthly_reset", {"plan": row["plan"], "credits": allowance, "period": period})
    return allowance


def _refund_stale_generations(connection: sqlite3.Connection, now: int) -> None:
    stale_before = now - STALE_GENERATION_SECONDS
    events = connection.execute(
        "SELECT id, account_id, credits_charged FROM generation_events "
        "WHERE status = 'started' AND created_at <= ?",
        (stale_before,),
    ).fetchall()
    for event in events:
        connection.execute(
            "UPDATE accounts SET credits = credits + ? WHERE id = ?",
            (event["credits_charged"], event["account_id"]),
        )
        connection.execute(
            "INSERT INTO credit_ledger (account_id, generation_id, amount, reason, created_at) "
            "VALUES (?, ?, ?, 'stale_generation_refund', ?)",
            (event["account_id"], event["id"], event["credits_charged"], now),
        )
        connection.execute(
            "UPDATE generation_events SET status = 'failed', completed_at = ? WHERE id = ?",
            (now, event["id"]),
        )
        _audit(connection, event["account_id"], "generation.stale_refunded", {"generation_id": event["id"]})


def record_failed_login(path: Path) -> None:
    with _database(path) as connection:
        connection.execute("BEGIN IMMEDIATE")
        connection.execute(
            "INSERT INTO audit_log (actor_ref, action, details_json, created_at) "
            "VALUES (?, 'auth.login_failed', '{}', strftime('%s','now'))",
            (None,),
        )
        connection.commit()


def _password_digest(password: str, salt: bytes) -> bytes:
    return hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, PASSWORD_ITERATIONS, dklen=32)


def _validate_email(email: str) -> str:
    normalized = email.strip().lower()
    if not EMAIL_PATTERN.fullmatch(normalized):
        raise AccountError("Enter a valid email address.")
    return normalized


def _validate_password(password: str) -> None:
    if len(password) < 12 or len(password) > 256:
        raise AccountError("Password must be between 12 and 256 characters.")


def create_account(
    path: Path,
    email: str,
    password: str,
    role: str = "user",
    credits: int | None = None,
    terms_version: str = "",
    plan: str | None = None,
) -> dict[str, object]:
    normalized_email = _validate_email(email)
    _validate_password(password)
    if role not in {"user", "admin"}:
        raise AccountError("Role must be user or admin.")
    if role == "admin":
        if plan not in {None, "admin"}:
            raise AccountError("Platform administrators cannot be assigned a subscription plan.")
        plan = "admin"
    else:
        plan = plan or "free"
        if plan not in PLAN_CREDITS:
            raise AccountError("Choose a supported subscription plan.")
    if credits is None:
        credits = 0 if role == "admin" else PLAN_CREDITS[plan]
    if not isinstance(credits, int) or isinstance(credits, bool) or not 0 <= credits <= 1_000_000_000:
        raise AccountError("Credits must be an integer between 0 and 1,000,000,000.")
    account_id = str(uuid.uuid4())
    salt = secrets.token_bytes(16)
    password_hash = _password_digest(password, salt)
    try:
        with _database(path) as connection:
            connection.execute("BEGIN IMMEDIATE")
            connection.execute(
                "INSERT INTO accounts "
                "(id, email, password_salt, password_hash, role, credits, plan, plan_grant_period, created_at, terms_version, terms_accepted_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, strftime('%s','now'), ?, CASE WHEN ? = '' THEN NULL ELSE strftime('%s','now') END)",
                (account_id, normalized_email, salt.hex(), password_hash.hex(), role, credits, plan, _current_plan_period(), terms_version, terms_version),
            )
            connection.execute(
                "INSERT INTO credit_ledger (account_id, amount, reason, created_at) "
                "VALUES (?, ?, 'account_created', strftime('%s','now'))",
                (account_id, credits),
            )
            _audit(connection, account_id, "account.created", {"role": role, "terms_version": terms_version})
            connection.commit()
    except sqlite3.IntegrityError as error:
        if "UNIQUE constraint failed: accounts.email" in str(error):
            raise AccountError("An account with that email already exists.") from error
        raise
    return get_account(path, account_id)


def _safe_account(row: sqlite3.Row) -> dict[str, object]:
    return {
        "id": row["id"],
        "email": row["email"],
        "role": row["role"],
        "credits": row["credits"],
        "plan": row["plan"],
        "plan_credits": None if row["role"] == "admin" else PLAN_CREDITS[row["plan"]],
        "created_at": row["created_at"],
        "terms_version": row["terms_version"],
        "terms_accepted_at": row["terms_accepted_at"],
    }


def get_account(path: Path, account_id: str) -> dict[str, object]:
    with _database(path) as connection:
        row = connection.execute(
            "SELECT id, email, role, credits, plan, created_at, terms_version, terms_accepted_at FROM accounts WHERE id = ?",
            (account_id,),
        ).fetchone()
    if row is None:
        raise AccountError("Account does not exist.")
    return _safe_account(row)


def consume_rate_limit(path: Path, bucket: str, subject: str, limit: int, window_seconds: int) -> tuple[bool, int]:
    now = int(time.time())
    subject_hash = hashlib.sha256(f"{bucket}:{subject}".encode("utf-8")).hexdigest()
    with _database(path) as connection:
        connection.execute("BEGIN IMMEDIATE")
        row = connection.execute(
            "SELECT window_start, hits FROM rate_limits WHERE subject_hash = ? AND bucket = ?",
            (subject_hash, bucket),
        ).fetchone()
        if row is None or now >= row["window_start"] + window_seconds:
            connection.execute(
                "INSERT INTO rate_limits (subject_hash, bucket, window_start, hits) VALUES (?, ?, ?, 1) "
                "ON CONFLICT(subject_hash, bucket) DO UPDATE SET window_start = excluded.window_start, hits = 1",
                (subject_hash, bucket, now),
            )
            connection.commit()
            return True, 0
        retry_after = max(1, row["window_start"] + window_seconds - now)
        if row["hits"] >= limit:
            connection.commit()
            return False, retry_after
        connection.execute(
            "UPDATE rate_limits SET hits = hits + 1 WHERE subject_hash = ? AND bucket = ?",
            (subject_hash, bucket),
        )
        connection.commit()
        return True, retry_after


def clear_rate_limit(path: Path, bucket: str, subject: str) -> None:
    subject_hash = hashlib.sha256(f"{bucket}:{subject}".encode("utf-8")).hexdigest()
    with _database(path) as connection:
        connection.execute("DELETE FROM rate_limits WHERE subject_hash = ? AND bucket = ?", (subject_hash, bucket))


def authenticate_password(path: Path, email: str, password: str) -> dict[str, object] | None:
    normalized_email = _validate_email(email)
    with _database(path) as connection:
        row = connection.execute(
            "SELECT id, email, password_salt, password_hash, role, credits, plan, created_at, terms_version, terms_accepted_at "
            "FROM accounts WHERE email = ? COLLATE NOCASE",
            (normalized_email,),
        ).fetchone()
    if row is None:
        _password_digest(password, b"bicox-dummy-salt")
        return None
    salt = bytes.fromhex(row["password_salt"])
    candidate = _password_digest(password, salt)
    if not hmac.compare_digest(candidate.hex(), row["password_hash"]):
        return None
    return _safe_account(row)


def issue_password_reset(path: Path, email: str) -> tuple[str, str] | None:
    normalized_email = _validate_email(email)
    token = secrets.token_urlsafe(32)
    token_hash = hashlib.sha256(token.encode("ascii")).hexdigest()
    now = int(time.time())
    with _database(path) as connection:
        connection.execute("BEGIN IMMEDIATE")
        connection.execute(
            "DELETE FROM password_reset_tokens WHERE expires_at <= ? OR used_at IS NOT NULL",
            (now,),
        )
        row = connection.execute(
            "SELECT id, email FROM accounts WHERE email = ? COLLATE NOCASE",
            (normalized_email,),
        ).fetchone()
        if row is None:
            connection.commit()
            return None
        connection.execute(
            "UPDATE password_reset_tokens SET used_at = ? WHERE account_id = ? AND used_at IS NULL",
            (now, row["id"]),
        )
        connection.execute(
            "INSERT INTO password_reset_tokens (token_hash, account_id, created_at, expires_at) VALUES (?, ?, ?, ?)",
            (token_hash, row["id"], now, now + PASSWORD_RESET_TTL_SECONDS),
        )
        _audit(connection, row["id"], "auth.password_reset_requested", {})
        connection.commit()
    return token, str(row["email"])


def reset_password_with_token(path: Path, token: str, password: str) -> bool:
    _validate_password(password)
    if not 32 <= len(token) <= 256:
        return False
    try:
        token_bytes = token.encode("ascii")
    except UnicodeEncodeError:
        return False
    token_hash = hashlib.sha256(token_bytes).hexdigest()
    salt = secrets.token_bytes(16)
    password_hash = _password_digest(password, salt)
    now = int(time.time())
    with _database(path) as connection:
        connection.execute("BEGIN IMMEDIATE")
        row = connection.execute(
            "SELECT account_id FROM password_reset_tokens "
            "WHERE token_hash = ? AND expires_at > ? AND used_at IS NULL",
            (token_hash, now),
        ).fetchone()
        if row is None:
            connection.commit()
            return False
        account_id = str(row["account_id"])
        connection.execute(
            "UPDATE accounts SET password_salt = ?, password_hash = ? WHERE id = ?",
            (salt.hex(), password_hash.hex(), account_id),
        )
        connection.execute(
            "UPDATE password_reset_tokens SET used_at = ? WHERE account_id = ? AND used_at IS NULL",
            (now, account_id),
        )
        connection.execute("DELETE FROM sessions WHERE account_id = ?", (account_id,))
        _audit(connection, account_id, "auth.password_reset_completed", {})
        connection.commit()
    return True


def issue_session(path: Path, account_id: str) -> tuple[str, int]:
    token = secrets.token_urlsafe(48)
    expires_at = int(time.time()) + SESSION_TTL_SECONDS
    token_hash = hashlib.sha256(token.encode("ascii")).hexdigest()
    with _database(path) as connection:
        connection.execute("BEGIN IMMEDIATE")
        connection.execute("DELETE FROM sessions WHERE expires_at <= strftime('%s','now')")
        connection.execute(
            "INSERT INTO sessions (token_hash, account_id, expires_at) VALUES (?, ?, ?)",
            (token_hash, account_id, expires_at),
        )
        _audit(connection, account_id, "auth.session_issued", {})
        connection.commit()
    return token, expires_at


def account_for_session(path: Path, token: str) -> dict[str, object] | None:
    if not token or len(token) > 128:
        return None
    token_hash = hashlib.sha256(token.encode("ascii", errors="ignore")).hexdigest()
    with _database(path) as connection:
        connection.execute("BEGIN IMMEDIATE")
        row = connection.execute(
            "SELECT a.id, a.email, a.role, a.credits, a.plan, a.plan_grant_period, a.created_at, a.terms_version, a.terms_accepted_at "
            "FROM sessions s JOIN accounts a ON a.id = s.account_id "
            "WHERE s.token_hash = ? AND s.expires_at > strftime('%s','now')",
            (token_hash,),
        ).fetchone()
        if row is not None:
            _apply_monthly_plan_reset(connection, row, _current_plan_period())
            row = connection.execute(
                "SELECT id, email, role, credits, plan, created_at, terms_version, terms_accepted_at FROM accounts WHERE id = ?",
                (row["id"],),
            ).fetchone()
        connection.commit()
    return _safe_account(row) if row else None


def revoke_session(path: Path, token: str) -> None:
    token_hash = hashlib.sha256(token.encode("ascii", errors="ignore")).hexdigest()
    with _database(path) as connection:
        connection.execute("DELETE FROM sessions WHERE token_hash = ?", (token_hash,))


def delete_account(path: Path, account_id: str) -> None:
    account = get_account(path, account_id)
    rate_refs = {
        hashlib.sha256(f"login:{account['email']}".encode("utf-8")).hexdigest(),
        hashlib.sha256(f"register:{account['email']}".encode("utf-8")).hexdigest(),
        hashlib.sha256(f"generation:{account_id}".encode("utf-8")).hexdigest(),
    }
    with _database(path) as connection:
        connection.execute("BEGIN IMMEDIATE")
        _refund_stale_generations(connection, int(time.time()))
        active = connection.execute(
            "SELECT 1 FROM generation_events WHERE account_id = ? AND status = 'started' LIMIT 1",
            (account_id,),
        ).fetchone()
        if active:
            connection.rollback()
            raise AccountError("Account deletion is unavailable while a generation is in progress.")
        connection.executemany("DELETE FROM rate_limits WHERE subject_hash = ?", [(item,) for item in rate_refs])
        connection.execute("DELETE FROM audit_log WHERE actor_ref = ?", (_account_ref(account_id),))
        connection.execute("DELETE FROM accounts WHERE id = ?", (account_id,))
        connection.execute(
            "INSERT INTO audit_log (actor_ref, action, details_json, created_at) "
            "VALUES (NULL, 'account.deleted', '{\"personal_data_removed\":true}', strftime('%s','now'))"
        )
        connection.commit()


def reserve_generation(
    path: Path,
    account_id: str,
    model_id: str,
    duration_seconds: int,
    prompt_sha256: str,
    terms_version: str,
    requests_per_hour: int,
) -> tuple[str, int]:
    allowed, retry_after = consume_rate_limit(path, "generation", account_id, requests_per_hour, 3600)
    if not allowed:
        raise RateLimitExceeded(retry_after)
    cost = math.ceil(duration_seconds / 60)
    generation_id = str(uuid.uuid4())
    with _database(path) as connection:
        connection.execute("BEGIN IMMEDIATE")
        _refund_stale_generations(connection, int(time.time()))
        row = connection.execute(
            "SELECT id, role, credits, plan, plan_grant_period FROM accounts WHERE id = ?",
            (account_id,),
        ).fetchone()
        if row is None:
            connection.commit()
            raise AccountError("Account does not exist.")
        _apply_monthly_plan_reset(connection, row, _current_plan_period())
        row = connection.execute("SELECT role, credits FROM accounts WHERE id = ?", (account_id,)).fetchone()
        cost = 0 if row["role"] == "admin" else math.ceil(duration_seconds / 60)
        if row["role"] != "admin" and row["credits"] < cost:
            connection.commit()
            raise PermissionError(f"Not enough generation credits. This request requires {cost} credits.")
        remaining = row["credits"] - cost
        connection.execute("UPDATE accounts SET credits = ? WHERE id = ?", (remaining, account_id))
        connection.execute(
            "INSERT INTO generation_events "
            "(id, account_id, created_at, model_id, duration_seconds, prompt_sha256, rights_acknowledged, "
            "terms_version, credits_charged, status) "
            "VALUES (?, ?, strftime('%s','now'), ?, ?, ?, 1, ?, ?, 'started')",
            (generation_id, account_id, model_id, duration_seconds, prompt_sha256, terms_version, cost),
        )
        connection.execute(
            "INSERT INTO credit_ledger (account_id, generation_id, amount, reason, created_at) "
            "VALUES (?, ?, ?, 'generation_reserved', strftime('%s','now'))",
            (account_id, generation_id, -cost),
        )
        _audit(connection, account_id, "generation.started", {"generation_id": generation_id, "model": model_id, "credits": cost})
        connection.commit()
    return generation_id, remaining


def adjust_credits(path: Path, account_id: str, amount: int, reason: str) -> int:
    if not isinstance(amount, int) or isinstance(amount, bool) or amount == 0 or abs(amount) > 1_000_000:
        raise AccountError("Credit adjustment must be a non-zero integer no greater than 1,000,000 in magnitude.")
    if reason not in {"support_adjustment", "subscription_grant", "refund", "correction"}:
        raise AccountError("Choose a supported credit adjustment reason.")
    with _database(path) as connection:
        connection.execute("BEGIN IMMEDIATE")
        row = connection.execute("SELECT credits FROM accounts WHERE id = ?", (account_id,)).fetchone()
        if row is None:
            connection.rollback()
            raise AccountError("Account does not exist.")
        if row["credits"] + amount < 0:
            connection.rollback()
            raise AccountError("Credit adjustment would make the account balance negative.")
        remaining = row["credits"] + amount
        if remaining > 1_000_000_000:
            connection.rollback()
            raise AccountError("Credit adjustment would exceed the maximum account balance.")
        connection.execute("UPDATE accounts SET credits = ? WHERE id = ?", (remaining, account_id))
        connection.execute(
            "INSERT INTO credit_ledger (account_id, amount, reason, created_at) "
            "VALUES (?, ?, ?, strftime('%s','now'))",
            (account_id, amount, reason),
        )
        _audit(connection, account_id, "credits.adjusted", {"amount": amount, "reason": reason})
        connection.commit()
    return remaining


def assign_plan(path: Path, account_id: str, plan: str) -> dict[str, object]:
    if plan not in PLAN_CREDITS:
        raise AccountError("Choose a supported subscription plan.")
    with _database(path) as connection:
        connection.execute("BEGIN IMMEDIATE")
        row = connection.execute("SELECT id, role, credits, plan FROM accounts WHERE id = ?", (account_id,)).fetchone()
        if row is None:
            connection.rollback()
            raise AccountError("Account does not exist.")
        if row["role"] == "admin":
            connection.rollback()
            raise AccountError("Platform administrators have unlimited credits and cannot be assigned a subscription plan.")
        allowance = PLAN_CREDITS[plan]
        difference = allowance - row["credits"]
        period = _current_plan_period()
        connection.execute(
            "UPDATE accounts SET plan = ?, credits = ?, plan_grant_period = ? WHERE id = ?",
            (plan, allowance, period, account_id),
        )
        if difference:
            connection.execute(
                "INSERT INTO credit_ledger (account_id, amount, reason, created_at) "
                "VALUES (?, ?, 'plan_assignment', strftime('%s','now'))",
                (account_id, difference),
            )
        _audit(connection, account_id, "subscription.plan_assigned", {"previous_plan": row["plan"], "plan": plan, "credits": allowance})
        connection.commit()
    return get_account(path, account_id)


def settle_generation(path: Path, generation_id: str, succeeded: bool) -> int:
    with _database(path) as connection:
        connection.execute("BEGIN IMMEDIATE")
        event = connection.execute(
            "SELECT account_id, credits_charged, status FROM generation_events WHERE id = ?",
            (generation_id,),
        ).fetchone()
        if event is None:
            connection.rollback()
            raise AccountError("Generation reservation does not exist.")
        if event["status"] != "started":
            connection.rollback()
            raise AccountError("Generation reservation has already been settled.")
        if succeeded:
            connection.execute(
                "UPDATE generation_events SET status = 'succeeded', completed_at = strftime('%s','now') WHERE id = ?",
                (generation_id,),
            )
            _audit(connection, event["account_id"], "generation.completed", {"generation_id": generation_id})
        else:
            connection.execute(
                "UPDATE accounts SET credits = credits + ? WHERE id = ?",
                (event["credits_charged"], event["account_id"]),
            )
            connection.execute(
                "INSERT INTO credit_ledger (account_id, generation_id, amount, reason, created_at) "
                "VALUES (?, ?, ?, 'generation_refund', strftime('%s','now'))",
                (event["account_id"], generation_id, event["credits_charged"]),
            )
            connection.execute(
                "UPDATE generation_events SET status = 'failed', completed_at = strftime('%s','now') WHERE id = ?",
                (generation_id,),
            )
            _audit(connection, event["account_id"], "generation.refunded", {"generation_id": generation_id})
        remaining = connection.execute("SELECT credits FROM accounts WHERE id = ?", (event["account_id"],)).fetchone()
        connection.commit()
    return remaining["credits"]


def list_accounts(path: Path, limit: int = 100) -> list[dict[str, object]]:
    if not 1 <= limit <= 200:
        raise AccountError("Account list limit must be between 1 and 200.")
    with _database(path) as connection:
        connection.execute("BEGIN IMMEDIATE")
        rows = connection.execute(
            "SELECT id, email, role, credits, plan, plan_grant_period, created_at, terms_version, terms_accepted_at FROM accounts ORDER BY created_at DESC LIMIT ?",
            (limit,),
        ).fetchall()
        period = _current_plan_period()
        for row in rows:
            _apply_monthly_plan_reset(connection, row, period)
        rows = connection.execute(
            "SELECT id, email, role, credits, plan, created_at, terms_version, terms_accepted_at FROM accounts ORDER BY created_at DESC LIMIT ?",
            (limit,),
        ).fetchall()
        connection.commit()
    return [_safe_account(row) for row in rows]


def list_audit_events(path: Path, limit: int = 100) -> list[dict[str, object]]:
    if not 1 <= limit <= 500:
        raise AccountError("Audit limit must be between 1 and 500.")
    with _database(path) as connection:
        rows = connection.execute(
            "SELECT id, actor_ref, action, details_json, created_at FROM audit_log ORDER BY id DESC LIMIT ?",
            (limit,),
        ).fetchall()
    return [
        {
            "id": row["id"],
            "actor_ref": row["actor_ref"],
            "action": row["action"],
            "details": json.loads(row["details_json"]),
            "created_at": row["created_at"],
        }
        for row in rows
    ]
