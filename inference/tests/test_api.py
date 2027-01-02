import json
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from bicox_models.accounts import account_for_session, create_account, issue_session
from bicox_models.human_feedback import SCORE_FIELDS

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import main


class FakeAceResponse:
    def __init__(self, data=None, content=b"", status_code=200):
        self._data = data
        self.content = content
        self.status_code = status_code

    def json(self):
        return self._data


class FakeAceClient:
    submitted_payload = None
    requested_audio_path = None
    task_status = 1

    def __init__(self, *args, **kwargs):
        pass

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc_value, traceback):
        return None

    async def post(self, path, **kwargs):
        body = kwargs["json"]
        if path == "/release_task":
            FakeAceClient.submitted_payload = body
            return FakeAceResponse({"code": 200, "data": {"task_id": "ace-task"}})
        if path == "/query_result":
            result = json.dumps([{
                "file": "/v1/audio?path=output%2Ftest.wav",
                "metas": {"bpm": 84, "keyscale": "D Minor"},
            }])
            return FakeAceResponse({
                "code": 200,
                "data": [{"task_id": "ace-task", "status": FakeAceClient.task_status, "result": result}],
            })
        raise AssertionError(f"Unexpected ACE-Step POST path: {path}")

    async def get(self, path, params, timeout):
        FakeAceClient.requested_audio_path = (path, params, timeout)
        return FakeAceResponse(content=b"RIFF-test-audio")


class ModelIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(main.app)

    def test_lists_the_three_local_model_versions_without_claiming_missing_checkpoints(self):
        response = self.client.get("/v1/models")

        self.assertEqual(response.status_code, 200)
        models = response.json()["models"]
        self.assertEqual([item["id"] for item in models], list(main.MODEL_IDS))
        for item in models:
            checkpoint_exists = main.checkpoint_ready(main.model_directory(item["id"]))
            device_available = main.inference_device()[0] != "unavailable"
            self.assertEqual(item["available"], checkpoint_exists and device_available)

    def test_generation_fails_explicitly_when_selected_checkpoint_is_missing(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            database = Path(temp_dir) / "accounts.sqlite3"
            account = create_account(database, "missing-model@example.com", "secure-password-123")
            token, _ = issue_session(database, account["id"])
            with patch.object(main, "AUTH_DATABASE", database):
                response = self.client.post(
                    "/v1/generate",
                    headers={"Authorization": f"Bearer {token}"},
                    json={
                        "model": "bicox-v4.1",
                        "prompt": "An original Kinyarwanda song",
                        "durationSeconds": 30,
                        "rightsAcknowledged": True,
                        "termsVersion": "2027-01-01",
                    },
                )

        self.assertEqual(response.status_code, 503)
        self.assertIn("checkpoint", response.json()["detail"].lower())

    def test_ace_step_generation_uses_local_task_api_and_preserves_attribution(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            database = Path(temp_dir) / "accounts.sqlite3"
            account = create_account(database, "ace-step@example.com", "secure-password-123", credits=5)
            token, _ = issue_session(database, account["id"])
            FakeAceClient.task_status = 1
            FakeAceClient.submitted_payload = None
            FakeAceClient.requested_audio_path = None
            with (
                patch.object(main, "AUTH_DATABASE", database),
                patch.object(main, "ACE_STEP_API_URL", "http://127.0.0.1:8002"),
                patch.object(main, "model_status", return_value={"available": True}),
                patch("main.httpx.AsyncClient", FakeAceClient),
            ):
                response = self.client.post(
                    "/v1/generate",
                    headers={"Authorization": f"Bearer {token}"},
                    json={
                        "model": "ace-step-1.5",
                        "prompt": "A warm East African gospel song",
                        "styles": ["Gospel", "Afropop"],
                        "durationSeconds": 60,
                        "rightsAcknowledged": True,
                        "termsVersion": "2027-01-01",
                    },
                )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.content, b"RIFF-test-audio")
        self.assertEqual(response.headers["X-BicoX-Credits-Remaining"], "4")
        metadata = json.loads(response.headers["X-BicoX-Metadata"])
        self.assertEqual(metadata["model"], "ACE-Step 1.5")
        self.assertEqual(metadata["modelLicense"], "MIT (upstream model card)")
        self.assertEqual(FakeAceClient.submitted_payload["batch_size"], 1)
        self.assertIn("Gospel, Afropop", FakeAceClient.submitted_payload["prompt"])
        self.assertEqual(FakeAceClient.requested_audio_path[0], "/v1/audio")
        self.assertEqual(FakeAceClient.requested_audio_path[1], {"path": "output/test.wav"})

    def test_ace_step_failure_refunds_reserved_generation_credits(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            database = Path(temp_dir) / "accounts.sqlite3"
            account = create_account(database, "ace-step-failure@example.com", "secure-password-123", credits=5)
            token, _ = issue_session(database, account["id"])
            FakeAceClient.task_status = 2
            with (
                patch.object(main, "AUTH_DATABASE", database),
                patch.object(main, "ACE_STEP_API_URL", "http://127.0.0.1:8002"),
                patch.object(main, "model_status", return_value={"available": True}),
                patch("main.httpx.AsyncClient", FakeAceClient),
            ):
                response = self.client.post(
                    "/v1/generate",
                    headers={"Authorization": f"Bearer {token}"},
                    json={
                        "model": "ace-step-1.5",
                        "prompt": "An original song",
                        "durationSeconds": 60,
                        "rightsAcknowledged": True,
                        "termsVersion": "2027-01-01",
                    },
                )

            self.assertEqual(response.status_code, 502)
            self.assertEqual(account_for_session(database, token)["credits"], 5)

    def test_generation_requires_account_and_rights_acknowledgement(self):
        payload = {
            "model": "bicox-v4.1",
            "prompt": "An original song",
            "durationSeconds": 30,
            "rightsAcknowledged": True,
            "termsVersion": "2027-01-01",
        }
        unauthenticated = self.client.post("/v1/generate", json=payload)
        self.assertEqual(unauthenticated.status_code, 401)

        with tempfile.TemporaryDirectory() as temp_dir:
            database = Path(temp_dir) / "accounts.sqlite3"
            account = create_account(database, "rights@example.com", "secure-password-123")
            token, _ = issue_session(database, account["id"])
            with patch.object(main, "AUTH_DATABASE", database):
                unacknowledged = self.client.post(
                    "/v1/generate",
                    headers={"Authorization": f"Bearer {token}"},
                    json={**payload, "rightsAcknowledged": False},
                )
        self.assertEqual(unacknowledged.status_code, 422)

    def test_registration_is_opt_in_and_admin_role_is_required_for_account_directory(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            database = Path(temp_dir) / "accounts.sqlite3"
            with patch.object(main, "AUTH_DATABASE", database), patch.object(main, "ALLOW_REGISTRATION", False):
                disabled = self.client.post(
                    "/v1/auth/register",
                    json={"email": "new@example.com", "password": "secure-password-123", "termsAccepted": True},
                )
                self.assertEqual(disabled.status_code, 403)

            user = create_account(database, "user@example.com", "secure-password-123")
            admin = create_account(database, "admin@example.com", "secure-password-456", role="admin")
            user_token, _ = issue_session(database, user["id"])
            admin_token, _ = issue_session(database, admin["id"])
            with patch.object(main, "AUTH_DATABASE", database):
                denied = self.client.get("/v1/account/users", headers={"Authorization": f"Bearer {user_token}"})
                allowed = self.client.get("/v1/account/users", headers={"Authorization": f"Bearer {admin_token}"})
            self.assertEqual(denied.status_code, 403)
            self.assertEqual(allowed.status_code, 200)
            self.assertEqual(len(allowed.json()["items"]), 2)

    def test_registration_records_terms_and_account_deletion_requires_password(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            database = Path(temp_dir) / "accounts.sqlite3"
            with patch.object(main, "AUTH_DATABASE", database), patch.object(main, "ALLOW_REGISTRATION", True):
                registered = self.client.post(
                    "/v1/auth/register",
                    json={"email": "new@example.com", "password": "secure-password-123", "termsAccepted": True},
                )
                self.assertEqual(registered.status_code, 200)
                result = registered.json()
                token = result["session_token"]
                self.assertEqual(result["account"]["plan"], "free")
                self.assertEqual(result["account"]["credits"], main.PLAN_CREDITS["free"])
                self.assertEqual(result["account"]["terms_version"], "2027-01-01")
                self.assertEqual(self.client.get("/v1/auth/me", headers={"Authorization": f"Bearer {token}"}).status_code, 200)
                denied = self.client.request(
                    "DELETE",
                    "/v1/auth/account",
                    headers={"Authorization": f"Bearer {token}"},
                    json={"password": "wrong-password"},
                )
                self.assertEqual(denied.status_code, 401)
                removed = self.client.request(
                    "DELETE",
                    "/v1/auth/account",
                    headers={"Authorization": f"Bearer {token}"},
                    json={"password": "secure-password-123"},
                )
                self.assertEqual(removed.status_code, 204)
                self.assertEqual(self.client.get("/v1/auth/me", headers={"Authorization": f"Bearer {token}"}).status_code, 401)

    def test_password_reset_email_flow_is_generic_and_revokes_old_sessions(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            database = Path(temp_dir) / "accounts.sqlite3"
            account = create_account(database, "reset@example.com", "original-password-123")
            session_token, _ = issue_session(database, account["id"])
            sent_messages: list[tuple[str, str]] = []
            with (
                patch.multiple(
                    main,
                    AUTH_DATABASE=database,
                    BICOX_PUBLIC_URL="https://studio.example.com",
                    BICOX_SMTP_HOST="smtp.example.com",
                    BICOX_SMTP_FROM="BicoX <noreply@example.com>",
                    BICOX_SMTP_USERNAME="smtp-user",
                    BICOX_SMTP_PASSWORD="smtp-password",
                ),
                patch.object(main, "_send_password_reset_email", side_effect=lambda email, token: sent_messages.append((email, token))),
            ):
                existing = self.client.post("/v1/auth/password-reset/request", json={"email": account["email"]})
                unknown = self.client.post("/v1/auth/password-reset/request", json={"email": "missing@example.com"})

                self.assertEqual(existing.status_code, 202)
                self.assertEqual(unknown.status_code, 202)
                self.assertEqual(existing.json(), unknown.json())
                self.assertEqual(len(sent_messages), 1)
                self.assertEqual(sent_messages[0][0], account["email"])

                reset = self.client.post(
                    "/v1/auth/password-reset/confirm",
                    json={"token": sent_messages[0][1], "password": "replacement-password-456"},
                )
                old_session = self.client.get("/v1/auth/me", headers={"Authorization": f"Bearer {session_token}"})
                new_login = self.client.post(
                    "/v1/auth/login",
                    json={"email": account["email"], "password": "replacement-password-456"},
                )

        self.assertEqual(reset.status_code, 200)
        self.assertEqual(old_session.status_code, 401)
        self.assertEqual(new_login.status_code, 200)

    def test_password_reset_is_unavailable_without_smtp_configuration(self):
        with patch.multiple(
            main,
            BICOX_PUBLIC_URL="",
            BICOX_SMTP_HOST="",
            BICOX_SMTP_FROM="",
        ):
            response = self.client.post(
                "/v1/auth/password-reset/request",
                json={"email": "anyone@example.com"},
            )

        self.assertEqual(response.status_code, 503)

    def test_login_returns_the_renewed_monthly_credit_balance(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            database = Path(temp_dir) / "accounts.sqlite3"
            create_account(database, "monthly-login@example.com", "secure-password-123", credits=2)
            connection = sqlite3.connect(database)
            try:
                connection.execute(
                    "UPDATE accounts SET plan_grant_period = '0000-01' WHERE email = ?",
                    ("monthly-login@example.com",),
                )
                connection.commit()
            finally:
                connection.close()

            with patch.object(main, "AUTH_DATABASE", database):
                response = self.client.post(
                    "/v1/auth/login",
                    json={"email": "monthly-login@example.com", "password": "secure-password-123"},
                )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["account"]["credits"], main.PLAN_CREDITS["free"])

    def test_admin_credit_adjustments_are_authorized_and_cannot_overdraw(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            database = Path(temp_dir) / "accounts.sqlite3"
            account = create_account(database, "credits@example.com", "secure-password-123", credits=2)
            token = "admin-secret-" + ("x" * 40)
            with patch.object(main, "AUTH_DATABASE", database), patch.object(main, "ADMIN_TOKEN", token):
                path = f"/v1/admin/accounts/{account['id']}/credits"
                denied = self.client.post(path, json={"amount": 5, "reason": "subscription_grant"})
                granted = self.client.post(
                    path,
                    headers={"Authorization": f"Bearer {token}"},
                    json={"amount": 5, "reason": "subscription_grant"},
                )
                over_limit = self.client.post(
                    path,
                    headers={"Authorization": f"Bearer {token}"},
                    json={"amount": 1_000_000_000, "reason": "correction"},
                )
                overdrawn = self.client.post(
                    path,
                    headers={"Authorization": f"Bearer {token}"},
                    json={"amount": -8, "reason": "correction"},
                )
            self.assertEqual(denied.status_code, 401)
            self.assertEqual(granted.status_code, 200)
            self.assertEqual(granted.json()["credits"], 7)
            self.assertEqual(over_limit.status_code, 422)
            self.assertEqual(overdrawn.status_code, 422)

    def test_internal_admin_can_list_accounts_and_assign_user_plans_only(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            database = Path(temp_dir) / "accounts.sqlite3"
            user = create_account(database, "plan-user@example.com", "secure-password-123")
            admin = create_account(database, "plan-admin@example.com", "secure-password-456", role="admin")
            token = "plan-admin-secret-" + ("x" * 40)
            with patch.object(main, "AUTH_DATABASE", database), patch.object(main, "ADMIN_TOKEN", token):
                unauthorized = self.client.get("/v1/admin/accounts")
                listing = self.client.get("/v1/admin/accounts", headers={"Authorization": f"Bearer {token}"})
                assigned = self.client.patch(
                    f"/v1/admin/accounts/{user['id']}/plan",
                    headers={"Authorization": f"Bearer {token}"},
                    json={"plan": "premium"},
                )
                admin_assignment = self.client.patch(
                    f"/v1/admin/accounts/{admin['id']}/plan",
                    headers={"Authorization": f"Bearer {token}"},
                    json={"plan": "pro"},
                )

        self.assertEqual(unauthorized.status_code, 401)
        self.assertEqual(listing.status_code, 200)
        self.assertEqual(listing.json()["plan_credits"], main.PLAN_CREDITS)
        self.assertEqual(assigned.status_code, 200)
        self.assertEqual(assigned.json()["account"]["plan"], "premium")
        self.assertEqual(assigned.json()["account"]["credits"], main.PLAN_CREDITS["premium"])
        self.assertEqual(admin_assignment.status_code, 422)

    def test_generation_reserves_credits_rate_limits_and_refunds_failed_renders(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            database = Path(temp_dir) / "accounts.sqlite3"
            account = create_account(database, "generation@example.com", "secure-password-123", credits=5)
            token, _ = issue_session(database, account["id"])
            payload = {
                "model": "bicox-v4.1",
                "prompt": "An original song",
                "durationSeconds": 61,
                "rightsAcknowledged": True,
                "termsVersion": "2027-01-01",
            }
            with (
                patch.object(main, "AUTH_DATABASE", database),
                patch.object(main, "GENERATIONS_PER_HOUR", 2),
                patch.object(main, "model_status", return_value={"available": True}),
                patch.object(main, "render_track", return_value=(b"wav", {"title": "Draft"})),
            ):
                completed = self.client.post(
                    "/v1/generate",
                    headers={"Authorization": f"Bearer {token}"},
                    json=payload,
                )
                self.assertEqual(completed.status_code, 200)
                self.assertEqual(completed.headers["X-BicoX-Credits-Remaining"], "3")
                self.assertEqual(account_for_session(database, token)["credits"], 3)

                failed_render = patch.object(main, "render_track", side_effect=main.HTTPException(status_code=503, detail="render unavailable"))
                with failed_render:
                    failed = self.client.post(
                        "/v1/generate",
                        headers={"Authorization": f"Bearer {token}"},
                        json={**payload, "seed": 7},
                    )
                self.assertEqual(failed.status_code, 503)
                self.assertEqual(account_for_session(database, token)["credits"], 3)

                rate_limited = self.client.post(
                    "/v1/generate",
                    headers={"Authorization": f"Bearer {token}"},
                    json={**payload, "seed": 8},
                )
                self.assertEqual(rate_limited.status_code, 429)

    def test_rejects_duration_outside_supported_audio_buffer(self):
        maximum_duration = main.GenerationRequest(
            model="bicox-v4.1",
            prompt="An original song",
            durationSeconds=main.MAX_DURATION_SECONDS,
        )
        self.assertEqual(maximum_duration.durationSeconds, main.MAX_DURATION_SECONDS)

        response = self.client.post(
            "/v1/generate",
            json={
                "model": "bicox-v4.1",
                "prompt": "An original song",
                "durationSeconds": main.MAX_DURATION_SECONDS + 1,
            },
        )

        self.assertEqual(response.status_code, 422)

    def test_validates_advanced_generation_controls_and_cultural_catalog_selections(self):
        invalid_tradition = self.client.post(
            "/v1/generate",
            json={
                "model": "bicox-v4.1",
                "prompt": "An original song",
                "durationSeconds": 30,
                "tradition": "Not in the catalog",
            },
        )
        invalid_settings = self.client.post(
            "/v1/generate",
            json={
                "model": "bicox-v4.1",
                "prompt": "An original song",
                "durationSeconds": 30,
                "emotionalIntensity": 11,
            },
        )
        invalid_instrument = self.client.post(
            "/v1/generate",
            json={
                "model": "bicox-v4.1",
                "prompt": "An original song",
                "durationSeconds": 30,
                "instruments": ["Uncatalogued instrument"],
            },
        )
        invalid_mode = self.client.post(
            "/v1/generate",
            json={
                "model": "bicox-v4.1",
                "prompt": "An original song",
                "durationSeconds": 30,
                "mode": "lyrics_only",
            },
        )
        invalid_key = self.client.post(
            "/v1/generate",
            json={
                "model": "bicox-v4.1",
                "prompt": "An original song",
                "durationSeconds": 30,
                "key": "H",
            },
        )

        self.assertEqual(invalid_tradition.status_code, 422)
        self.assertIn("music-knowledge catalog", invalid_tradition.json()["detail"][0]["msg"])
        self.assertEqual(invalid_settings.status_code, 422)
        self.assertEqual(invalid_instrument.status_code, 422)
        self.assertEqual(invalid_mode.status_code, 422)
        self.assertEqual(invalid_key.status_code, 422)

    def test_accepts_every_chromatic_tonic_with_major_or_minor_scale(self):
        for tonic in main.SUPPORTED_KEY_TONICS:
            for scale in ("major", "minor"):
                request = main.GenerationRequest(
                    model="bicox-v4.1",
                    prompt="A short melody",
                    durationSeconds=30,
                    key=tonic,
                    scale=scale,
                )
                self.assertEqual(request.key, tonic)
                self.assertEqual(request.scale, scale)
        legacy_request = main.GenerationRequest(
            model="bicox-v4.1",
            prompt="A short melody",
            durationSeconds=30,
            key="D minor",
        )
        self.assertEqual(legacy_request.key, "D")
        self.assertEqual(legacy_request.scale, "minor")

    def test_only_native_bicox_composer_checkpoints_are_accepted(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            checkpoint = Path(temp_dir)
            (checkpoint / "config.json").write_text("{}", encoding="utf-8")
            (checkpoint / "model.safetensors").touch()
            self.assertFalse(main.checkpoint_ready(checkpoint))
            (checkpoint / "bicox_config.json").write_text("{}", encoding="utf-8")
            (checkpoint / "model.pt").touch()
            (checkpoint / "model_manifest.json").write_text(json.dumps({
                "model_id": "bicox-v4.1",
                "checkpoint_format": "bicox-composer-v1",
                "trained_from_scratch": True,
                "training_completed": True,
            }), encoding="utf-8")
            self.assertTrue(main.checkpoint_ready(checkpoint))
            self.assertFalse(main.checkpoint_ready(checkpoint, "bicox-v2.6"))

    def test_internal_admin_api_requires_a_configured_token_and_queues_review_only(self):
        self.assertEqual(self.client.get("/v1/admin/status").status_code, 503)
        with tempfile.TemporaryDirectory() as temp_dir:
            database = Path(temp_dir) / "feedback.sqlite3"
            token = "bico-admin-token-" + ("x" * 40)
            scores = {field: 80 for field in SCORE_FIELDS}
            scores["pronunciation_accuracy"] = 45
            payload = {
                "output_sha256": "a" * 64,
                "reviewer_id": "reviewer-01",
                "consent_record_id": "consent-01",
                "consent_verified": True,
                "scores": scores,
            }
            with patch.object(main, "ADMIN_TOKEN", token), patch.object(main, "FEEDBACK_DATABASE", database):
                self.assertEqual(self.client.get("/v1/admin/status").status_code, 401)
                status = self.client.get("/v1/admin/status", headers={"Authorization": f"Bearer {token}"})
                self.assertEqual(status.status_code, 200)
                self.assertEqual(status.json()["training_jobs"], [])
                self.assertEqual(status.json()["feedback"]["total"], 0)

                rejected = self.client.post("/v1/admin/feedback", headers={"Authorization": f"Bearer {token}"}, json={**payload, "consent_verified": False})
                self.assertEqual(rejected.status_code, 422)
                submitted = self.client.post("/v1/admin/feedback", headers={"Authorization": f"Bearer {token}"}, json=payload)
                self.assertEqual(submitted.status_code, 200)
                self.assertTrue(submitted.json()["flagged_for_review"])
                self.assertFalse(submitted.json()["training_ingested"])
                rejected_same_reviewer = self.client.patch(
                    f"/v1/admin/feedback/{submitted.json()['id']}",
                    headers={"Authorization": f"Bearer {token}"},
                    json={"reviewer_id": "reviewer-01", "decision": "accept", "review_note": "Checked", "consent_verified": True},
                )
                self.assertEqual(rejected_same_reviewer.status_code, 422)
                reviewed = self.client.patch(
                    f"/v1/admin/feedback/{submitted.json()['id']}",
                    headers={"Authorization": f"Bearer {token}"},
                    json={"reviewer_id": "reviewer-02", "decision": "accept", "review_note": "Approved for preference study only.", "consent_verified": True},
                )
                self.assertEqual(reviewed.status_code, 200)
                self.assertEqual(reviewed.json()["review_state"], "accepted_for_preference_research")
                self.assertFalse(reviewed.json()["training_ingested"])
                recent = self.client.get("/v1/admin/feedback", headers={"Authorization": f"Bearer {token}"})
                self.assertEqual(recent.json()["items"][0]["review_state"], "accepted_for_preference_research")

if __name__ == "__main__":
    unittest.main()
