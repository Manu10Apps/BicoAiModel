import sqlite3
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from bicox_models.accounts import (
    AccountError,
    PASSWORD_RESET_TTL_SECONDS,
    PLAN_CREDITS,
    STALE_GENERATION_SECONDS,
    account_for_session,
    authenticate_password,
    assign_plan,
    consume_rate_limit,
    create_account,
    delete_account,
    get_account,
    issue_password_reset,
    issue_session,
    list_audit_events,
    reserve_generation,
    reset_password_with_token,
    revoke_session,
    settle_generation,
)


class AccountStoreTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.database = Path(self.temp_dir.name) / "accounts.sqlite3"

    def tearDown(self):
        self.temp_dir.cleanup()

    def _query(self, sql: str, params: tuple[object, ...] = ()):
        connection = sqlite3.connect(self.database)
        try:
            return connection.execute(sql, params).fetchall()
        finally:
            connection.close()

    def _execute(self, sql: str, params: tuple[object, ...]):
        connection = sqlite3.connect(self.database)
        try:
            connection.execute(sql, params)
            connection.commit()
        finally:
            connection.close()

    def test_password_hash_session_revocation_and_account_roles(self):
        account = create_account(self.database, "User@Example.com", "a-long-password-123", "admin", 20)

        self.assertEqual(account["email"], "user@example.com")
        self.assertEqual(account["role"], "admin")
        self.assertIsNone(authenticate_password(self.database, account["email"], "wrong-password"))
        self.assertEqual(authenticate_password(self.database, account["email"], "a-long-password-123")["id"], account["id"])

        token, _ = issue_session(self.database, account["id"])
        self.assertEqual(account_for_session(self.database, token)["id"], account["id"])
        self.assertNotIn(token, [row[0] for row in self._query("SELECT token_hash FROM sessions")])
        revoke_session(self.database, token)
        self.assertIsNone(account_for_session(self.database, token))

    def test_password_reset_token_is_single_use_and_revokes_existing_sessions(self):
        account = create_account(self.database, "reset@example.com", "original-password-123")
        session, _ = issue_session(self.database, account["id"])
        issued = issue_password_reset(self.database, account["email"])

        if issued is None:
            self.fail("Password reset was not issued for an existing account.")
        token, email = issued
        self.assertEqual(email, account["email"])
        self.assertNotEqual(
            token,
            self._query("SELECT token_hash FROM password_reset_tokens")[0][0],
        )
        self.assertTrue(reset_password_with_token(self.database, token, "replacement-password-456"))
        self.assertIsNone(account_for_session(self.database, session))
        self.assertIsNone(authenticate_password(self.database, account["email"], "original-password-123"))
        self.assertIsNotNone(authenticate_password(self.database, account["email"], "replacement-password-456"))
        self.assertFalse(reset_password_with_token(self.database, token, "another-password-789"))

    def test_password_reset_tokens_expire_and_unknown_emails_do_not_receive_tokens(self):
        account = create_account(self.database, "expired-reset@example.com", "original-password-123")
        self.assertIsNone(issue_password_reset(self.database, "missing@example.com"))
        token, _ = issue_password_reset(self.database, account["email"])
        future = int(time.time()) + PASSWORD_RESET_TTL_SECONDS + 1

        with patch("bicox_models.accounts.time.time", return_value=future):
            self.assertFalse(reset_password_with_token(self.database, token, "replacement-password-456"))

        self.assertIsNotNone(authenticate_password(self.database, account["email"], "original-password-123"))

    def test_generation_reservation_charges_per_rounded_minute_and_refunds_failures(self):
        account = create_account(self.database, "maker@example.com", "another-long-password-123", credits=5)
        generation_id, remaining = reserve_generation(
            self.database, account["id"], "bicox-v4.1", 61, "a" * 64, "2027-01-01", 10,
        )
        self.assertEqual(remaining, 3)
        self.assertEqual(settle_generation(self.database, generation_id, succeeded=False), 5)

        generation_id, remaining = reserve_generation(
            self.database, account["id"], "bicox-v4.1", 60, "b" * 64, "2027-01-01", 10,
        )
        self.assertEqual(remaining, 4)
        self.assertEqual(settle_generation(self.database, generation_id, succeeded=True), 4)

    def test_admin_generation_reservations_do_not_charge_credits(self):
        account = create_account(self.database, "admin-maker@example.com", "another-long-password-987", "admin", 20)

        generation_id, remaining = reserve_generation(
            self.database, account["id"], "bicox-v4.1", 360, "a" * 64, "2027-01-01", 10,
        )

        self.assertEqual(remaining, 20)
        self.assertEqual(settle_generation(self.database, generation_id, succeeded=True), 20)
        self.assertEqual(self._query("SELECT credits_charged FROM generation_events WHERE id = ?", (generation_id,))[0][0], 0)

    def test_assigning_a_plan_resets_the_balance_to_its_monthly_quota(self):
        account = create_account(self.database, "plan@example.com", "another-long-password-789", credits=2)

        assigned = assign_plan(self.database, account["id"], "pro")

        self.assertEqual(assigned["plan"], "pro")
        self.assertEqual(assigned["credits"], 100)
        self.assertEqual(assigned["plan_credits"], 100)
        self.assertEqual(
            self._query("SELECT reason FROM credit_ledger WHERE account_id = ? ORDER BY id DESC LIMIT 1", (account["id"],))[0][0],
            "plan_assignment",
        )

    def test_monthly_plan_reset_updates_balance_once_on_account_session_access(self):
        account = create_account(self.database, "monthly@example.com", "another-long-password-654", credits=2, plan="pro")
        token, _ = issue_session(self.database, account["id"])
        self._execute(
            "UPDATE accounts SET plan_grant_period = '0000-01' WHERE id = ?",
            (account["id"],),
        )

        renewed = account_for_session(self.database, token)
        account_for_session(self.database, token)

        self.assertEqual(renewed["credits"], PLAN_CREDITS["pro"])
        self.assertEqual(
            self._query(
                "SELECT COUNT(*) FROM credit_ledger WHERE account_id = ? AND reason = 'monthly_plan_reset'",
                (account["id"],),
            )[0][0],
            1,
        )

    def test_legacy_accounts_migrate_existing_users_to_free_and_keep_admin_balances(self):
        connection = sqlite3.connect(self.database)
        try:
            connection.execute(
                "CREATE TABLE accounts (id TEXT PRIMARY KEY, email TEXT NOT NULL UNIQUE, password_salt TEXT NOT NULL, "
                "password_hash TEXT NOT NULL, role TEXT NOT NULL, credits INTEGER NOT NULL, created_at INTEGER NOT NULL)"
            )
            connection.executemany(
                "INSERT INTO accounts (id, email, password_salt, password_hash, role, credits, created_at) "
                "VALUES (?, ?, 'salt', 'hash', ?, ?, 1)",
                [("legacy-user", "legacy@example.com", "user", 80), ("legacy-admin", "legacy-admin@example.com", "admin", 25)],
            )
            connection.commit()
        finally:
            connection.close()

        migrated_user = get_account(self.database, "legacy-user")
        migrated_admin = get_account(self.database, "legacy-admin")

        self.assertEqual((migrated_user["plan"], migrated_user["credits"]), ("free", 5))
        self.assertEqual((migrated_admin["plan"], migrated_admin["credits"]), ("admin", 25))

    def test_generation_rate_limit_and_account_deletion_clear_owned_records(self):
        account = create_account(self.database, "delete@example.com", "some-long-password-456", credits=2)
        token, _ = issue_session(self.database, account["id"])
        reserve_generation(self.database, account["id"], "bicox-v4.1", 30, "c" * 64, "2027-01-01", 1)
        with self.assertRaises(AccountError):
            delete_account(self.database, account["id"])

        with self.assertRaises(TimeoutError):
            reserve_generation(self.database, account["id"], "bicox-v4.1", 30, "d" * 64, "2027-01-01", 1)

        settle_generation(self.database, self._started_generation_id(), succeeded=True)
        delete_account(self.database, account["id"])
        self.assertIsNone(account_for_session(self.database, token))
        self.assertEqual(self._query("SELECT COUNT(*) FROM accounts")[0][0], 0)
        self.assertEqual(self._query("SELECT COUNT(*) FROM generation_events")[0][0], 0)
        self.assertEqual(self._query("SELECT COUNT(*) FROM credit_ledger")[0][0], 0)
        events = list_audit_events(self.database)
        self.assertEqual([event["action"] for event in events], ["account.deleted"])
        self.assertIsNone(events[0]["actor_ref"])

    def _started_generation_id(self):
        return self._query("SELECT id FROM generation_events WHERE status = 'started'")[0][0]

    def test_login_rate_limit_counts_attempts_and_resets_after_success_clear(self):
        first, _ = consume_rate_limit(self.database, "login", "same@example.com", 2, 900)
        second, _ = consume_rate_limit(self.database, "login", "same@example.com", 2, 900)
        third, retry_after = consume_rate_limit(self.database, "login", "same@example.com", 2, 900)

        self.assertTrue(first)
        self.assertTrue(second)
        self.assertFalse(third)
        self.assertGreater(retry_after, 0)

    def test_abandoned_generation_reservations_are_refunded(self):
        account = create_account(self.database, "stale@example.com", "another-secure-password-1", credits=2)
        stale_id, _ = reserve_generation(
            self.database, account["id"], "bicox-v4.1", 60, "e" * 64, "2027-01-01", 10,
        )
        self._execute(
            "UPDATE generation_events SET created_at = ? WHERE id = ?",
            (int(time.time()) - STALE_GENERATION_SECONDS - 1, stale_id),
        )

        new_id, remaining = reserve_generation(
            self.database, account["id"], "bicox-v4.1", 60, "f" * 64, "2027-01-01", 10,
        )
        self.assertEqual(remaining, 1)
        self.assertEqual(settle_generation(self.database, new_id, succeeded=False), 2)
        self.assertEqual(self._query("SELECT status FROM generation_events WHERE id = ?", (stale_id,))[0][0], "failed")
        self.assertEqual(
            self._query("SELECT reason FROM credit_ledger WHERE generation_id = ? ORDER BY id DESC LIMIT 1", (stale_id,))[0][0],
            "stale_generation_refund",
        )

    def test_stale_refund_persists_when_the_new_request_still_lacks_credits(self):
        account = create_account(self.database, "stale-low-credit@example.com", "another-secure-password-2", credits=1)
        stale_id, _ = reserve_generation(
            self.database, account["id"], "bicox-v4.1", 60, "1" * 64, "2027-01-01", 10,
        )
        self._execute(
            "UPDATE generation_events SET created_at = ? WHERE id = ?",
            (int(time.time()) - STALE_GENERATION_SECONDS - 1, stale_id),
        )

        with self.assertRaises(PermissionError):
            reserve_generation(
                self.database, account["id"], "bicox-v4.1", 120, "2" * 64, "2027-01-01", 10,
            )
        self.assertEqual(get_account(self.database, account["id"])["credits"], 1)
        self.assertEqual(self._query("SELECT status FROM generation_events WHERE id = ?", (stale_id,))[0][0], "failed")


if __name__ == "__main__":
    unittest.main()
