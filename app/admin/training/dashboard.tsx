"use client";

import { FormEvent, useCallback, useEffect, useState } from "react";

const scoreFields = [
  ["pronunciation_accuracy", "Pronunciation accuracy"],
  ["grammar_accuracy", "Grammar accuracy"],
  ["naturalness", "Naturalness"],
  ["lyrical_meaning", "Lyrical meaning"],
  ["cultural_authenticity", "Cultural authenticity"],
  ["emotional_expression", "Emotional expression"],
  ["vocal_quality", "Vocal quality"],
  ["instrument_authenticity", "Instrument authenticity"],
  ["rhythm_accuracy", "Rhythm accuracy"],
  ["melody_quality", "Melody quality"],
  ["song_structure", "Song structure"],
  ["audio_quality", "Audio quality"],
  ["originality", "Originality"],
] as const;

type Feedback = {
  id: number;
  output_sha256: string;
  reviewer_id: string;
  scores: Record<string, number>;
  flagged_for_review: boolean;
  created_at: string;
  review_state: string;
  review_note: string | null;
  training_ingested: boolean;
};

type TrainingStatus = {
  service: string;
  models: Array<{ id: string; name: string; available: boolean; loaded: boolean; reason?: string }>;
  gpu: { available: boolean; device: string; allocated_bytes?: number; total_bytes?: number };
  training_jobs: unknown[];
  feedback: { total: number; pending_manual_review: number; flagged: number };
  training_manager: string;
};

type PlanId = "free" | "pro" | "premium" | "platinum";

type ManagedAccount = {
  id: string;
  email: string;
  role: "user" | "admin";
  credits: number;
  plan: PlanId | "admin";
  plan_credits: number | null;
};

const plans: PlanId[] = ["free", "pro", "premium", "platinum"];
const planLabels: Record<PlanId, string> = {
  free: "Free",
  pro: "Pro",
  premium: "Premium",
  platinum: "Platinum",
};

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null;
}

function isPlanId(value: unknown): value is PlanId {
  return typeof value === "string" && plans.some((plan) => plan === value);
}

function isManagedAccount(value: unknown): value is ManagedAccount {
  return isRecord(value)
    && typeof value.id === "string"
    && typeof value.email === "string"
    && (value.role === "user" || value.role === "admin")
    && typeof value.credits === "number"
    && (isPlanId(value.plan) || value.plan === "admin")
    && (value.plan_credits === null || typeof value.plan_credits === "number");
}

function isAccountDirectory(value: unknown): value is { items: ManagedAccount[]; plan_credits: Record<PlanId, number> } {
  if (!isRecord(value) || !Array.isArray(value.items) || !isRecord(value.plan_credits)) return false;
  const planCreditValues = value.plan_credits;
  return value.items.every(isManagedAccount)
    && plans.every((plan) => typeof planCreditValues[plan] === "number");
}

function isTrainingStatus(value: unknown): value is TrainingStatus {
  if (!isRecord(value) || !Array.isArray(value.models) || !Array.isArray(value.training_jobs) || !isRecord(value.gpu) || !isRecord(value.feedback)) return false;
  return typeof value.service === "string"
    && typeof value.training_manager === "string"
    && typeof value.gpu.available === "boolean"
    && typeof value.gpu.device === "string"
    && typeof value.feedback.total === "number"
    && typeof value.feedback.pending_manual_review === "number"
    && typeof value.feedback.flagged === "number"
    && value.models.every((model) => isRecord(model)
      && typeof model.id === "string"
      && typeof model.name === "string"
      && typeof model.available === "boolean"
      && typeof model.loaded === "boolean");
}

function isFeedback(value: unknown): value is Feedback {
  return isRecord(value)
    && typeof value.id === "number"
    && typeof value.output_sha256 === "string"
    && typeof value.reviewer_id === "string"
    && isRecord(value.scores)
    && typeof value.flagged_for_review === "boolean"
    && typeof value.created_at === "string"
    && typeof value.review_state === "string"
    && (value.review_note === null || typeof value.review_note === "string")
    && value.training_ingested === false;
}

export default function AdminTrainingDashboard({ authenticated, loginMessage = "" }: { authenticated: boolean; loginMessage?: string }) {
  const [token, setToken] = useState("");
  const [reviewerId, setReviewerId] = useState("");
  const [secondReviewerId, setSecondReviewerId] = useState("");
  const [reviewNote, setReviewNote] = useState("");
  const [reviewConsentVerified, setReviewConsentVerified] = useState(false);
  const [consentRecordId, setConsentRecordId] = useState("");
  const [outputHash, setOutputHash] = useState("");
  const [consentVerified, setConsentVerified] = useState(false);
  const [scores, setScores] = useState<Record<string, number>>(
    Object.fromEntries(scoreFields.map(([key]) => [key, 75])),
  );
  const [status, setStatus] = useState<TrainingStatus | null>(null);
  const [accounts, setAccounts] = useState<ManagedAccount[]>([]);
  const [planCredits, setPlanCredits] = useState<Record<PlanId, number>>({ free: 5, pro: 100, premium: 180, platinum: 450 });
  const [selectedPlans, setSelectedPlans] = useState<Record<string, PlanId>>({});
  const [feedback, setFeedback] = useState<Feedback[]>([]);
  const [error, setError] = useState(loginMessage);
  const [notice, setNotice] = useState("");
  const [accountNotice, setAccountNotice] = useState("");
  const [busy, setBusy] = useState(false);

  const refresh = useCallback(async () => {
    const [statusResponse, feedbackResponse, accountsResponse] = await Promise.all([
      fetch("/api/admin/status", { cache: "no-store" }),
      fetch("/api/admin/feedback", { cache: "no-store" }),
      fetch("/api/admin/accounts", { cache: "no-store" }),
    ]);
    if (!statusResponse.ok) {
      const result = await statusResponse.json();
      throw new Error(result.error || "Unable to load training status.");
    }
    if (!feedbackResponse.ok) {
      const result = await feedbackResponse.json();
      throw new Error(result.error || "Unable to load feedback queue.");
    }
    if (!accountsResponse.ok) {
      const result = await accountsResponse.json();
      throw new Error(result.error || "Unable to load subscription accounts.");
    }
    const statusResult: unknown = await statusResponse.json();
    const feedbackResult: unknown = await feedbackResponse.json();
    const accountsResult: unknown = await accountsResponse.json();
    if (!isTrainingStatus(statusResult)) {
      throw new Error("Training status response has an invalid shape.");
    }
    if (!isRecord(feedbackResult) || !Array.isArray(feedbackResult.items) || !feedbackResult.items.every(isFeedback)) {
      throw new Error("Feedback response has an invalid shape.");
    }
    if (!isAccountDirectory(accountsResult)) {
      throw new Error("Account plan response has an invalid shape.");
    }
    setStatus(statusResult);
    setFeedback(feedbackResult.items);
    setAccounts(accountsResult.items);
    setPlanCredits(accountsResult.plan_credits);
  }, []);

  useEffect(() => {
    if (!authenticated) return;
    void refresh().catch((caught: unknown) => setError(caught instanceof Error ? caught.message : "Training dashboard failed to load."));
  }, [authenticated, refresh]);

  async function login(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      const response = await fetch("/api/admin/session", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ token }),
      });
      const result = await response.json();
      if (!response.ok) throw new Error(result.error || "Administrator login failed.");
      setToken("");
      window.location.reload();
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Administrator login failed.");
    } finally {
      setBusy(false);
    }
  }

  async function logout() {
    setBusy(true);
    setError("");
    try {
      const response = await fetch("/api/admin/session", { method: "DELETE" });
      if (!response.ok) {
        const result = await response.json();
        throw new Error(result.error || "Administrator sign-out failed.");
      }
      window.location.reload();
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Administrator sign-out failed.");
    } finally {
      setBusy(false);
    }
  }

  async function assignAccountPlan(accountId: string, plan: PlanId) {
    setBusy(true);
    setError("");
    setAccountNotice("");
    try {
      const response = await fetch("/api/admin/accounts", {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ account_id: accountId, plan }),
      });
      const result: unknown = await response.json();
      if (!response.ok) {
        const message = isRecord(result) && typeof result.error === "string" ? result.error : "Plan assignment failed.";
        throw new Error(message);
      }
      setSelectedPlans((current) => {
        const next = { ...current };
        delete next[accountId];
        return next;
      });
      await refresh();
      setAccountNotice(`${planLabels[plan]} assigned. The account balance was reset to ${planCredits[plan]} monthly credits.`);
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Plan assignment failed.");
    } finally {
      setBusy(false);
    }
  }

  async function submitFeedback(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    setError("");
    setNotice("");
    try {
      const response = await fetch("/api/admin/feedback", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          output_sha256: outputHash,
          reviewer_id: reviewerId,
          consent_record_id: consentRecordId,
          consent_verified: consentVerified,
          scores,
        }),
      });
      const result = await response.json();
      if (!response.ok) throw new Error(result.error || "Feedback could not be submitted.");
      setNotice(result.flagged_for_review ? "Submitted and flagged for low-score review. Not used for training." : "Submitted to the manual review queue. Not used for training.");
      setOutputHash("");
      await refresh();
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Feedback could not be submitted.");
    } finally {
      setBusy(false);
    }
  }

  async function resolveFeedback(id: number, decision: "accept" | "reject") {
    setBusy(true);
    setError("");
    setNotice("");
    try {
      const response = await fetch("/api/admin/feedback", {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          id,
          reviewer_id: secondReviewerId,
          decision,
          review_note: reviewNote,
          consent_verified: reviewConsentVerified,
        }),
      });
      const result = await response.json();
      if (!response.ok) throw new Error(result.error || "Feedback review failed.");
      setNotice(decision === "accept"
        ? "Accepted for preference research only; it was not added to training."
        : "Feedback rejected; it was not added to training.");
      setReviewNote("");
      await refresh();
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Feedback review failed.");
    } finally {
      setBusy(false);
    }
  }

  if (!authenticated) {
    return (
      <main className="admin-page">
        <section className="admin-card admin-login">
          <p className="eyebrow">BICO MUSIC · INTERNAL</p>
          <h1>Training operations</h1>
          <p>Authorized BICOX engineers only. The token is validated by the internal inference service and stored in an HttpOnly, short-lived cookie.</p>
          <form onSubmit={login}>
            <label>Administrator token<input type="password" value={token} onChange={(event) => setToken(event.target.value)} autoComplete="current-password" required minLength={32} /></label>
            <button type="submit" disabled={busy}>{busy ? "Checking…" : "Sign in"}</button>
          </form>
          {error && <p className="admin-error" role="alert">{error}</p>}
        </section>
      </main>
    );
  }

  return (
    <main className="admin-page">
      <header className="admin-header">
        <div><p className="eyebrow">BICO MUSIC · INTERNAL</p><h1>AI training operations</h1></div>
        <button type="button" disabled={busy} onClick={() => void logout()}>{busy ? "Signing out…" : "Sign out"}</button>
      </header>
      {error && <p className="admin-error" role="alert">{error}</p>}
      {status ? (
        <>
          <section className="admin-metrics">
            <article><span>Compute</span><strong>{status.gpu.available ? status.gpu.device : "CPU · no CUDA GPU"}</strong></article>
            <article><span>Feedback awaiting review</span><strong>{status.feedback.pending_manual_review}</strong></article>
            <article><span>Low scores flagged</span><strong>{status.feedback.flagged}</strong></article>
            <article><span>Training jobs</span><strong>{status.training_jobs.length}</strong></article>
          </section>
          <section className="admin-card">
            <h2>Model checkpoints</h2>
            <div className="admin-model-list">{status.models.map((model) => (
              <article key={model.id}><strong>{model.name}</strong><span>{model.available ? "Ready" : "Unavailable"}</span><small>{model.reason || (model.loaded ? "Loaded in memory" : "Checkpoint exists")}</small></article>
            ))}</div>
            <p className="admin-caption">{status.training_manager}. Dataset validation and training are currently run with reviewed CLI workflows; this page does not upload datasets, start jobs, deploy, or roll back models.</p>
          </section>
          <section className="admin-card account-plans">
            <h2>Subscription plans and monthly credits</h2>
            <p>Plans are assigned manually. Assigning or renewing a user plan resets its balance to that plan’s monthly quota. There is no payment verification.</p>
            <div className="plan-credit-summary">{plans.map((plan) => (
              <span key={plan}>{planLabels[plan]} <strong>{planCredits[plan]} credits/month</strong></span>
            ))}</div>
            <div className="account-plan-list">{accounts.map((account) => {
              const currentPlan = account.plan === "admin" ? "free" : account.plan;
              const selectedPlan = selectedPlans[account.id] || currentPlan;
              return (
                <article className="account-plan-row" key={account.id}>
                  <div className="account-plan-identity"><strong>{account.email}</strong><span>{account.role === "admin" ? "Platform administrator" : `Current plan: ${planLabels[currentPlan]}`}</span></div>
                  {account.role === "admin"
                    ? <strong className="unlimited-credits">Unlimited credits</strong>
                    : <>
                      <span className="account-credit-balance">{account.credits} / {account.plan_credits} credits</span>
                      <label className="plan-selector"><span>Assign plan</span><select aria-label={`Plan for ${account.email}`} value={selectedPlan} disabled={busy} onChange={(event) => {
                        const plan = event.target.value;
                        if (isPlanId(plan)) setSelectedPlans((current) => ({ ...current, [account.id]: plan }));
                      }}>
                        {plans.map((plan) => <option key={plan} value={plan}>{planLabels[plan]} · {planCredits[plan]} credits/month</option>)}
                      </select></label>
                      <button type="button" disabled={busy || selectedPlan === currentPlan} onClick={() => void assignAccountPlan(account.id, selectedPlan)}>Assign and reset credits</button>
                    </>}
                </article>
              );
            })}{!accounts.length && <p>No accounts to manage.</p>}</div>
            {accountNotice && <p className="admin-notice" role="status">{accountNotice}</p>}
          </section>
          <div className="admin-columns">
            <section className="admin-card">
              <h2>BICO Human AI Studio · review submission</h2>
              <p>Score only authorized outputs. Verified consent is required. Scores are queued for manual review and never automatically train a model.</p>
              <form onSubmit={submitFeedback} className="feedback-form">
                <label>Generated output SHA-256<input value={outputHash} onChange={(event) => setOutputHash(event.target.value)} minLength={64} maxLength={64} pattern="[a-f0-9]{64}" required /></label>
                <label>Reviewer ID<input value={reviewerId} onChange={(event) => setReviewerId(event.target.value)} maxLength={120} required /></label>
                <label>Consent record ID<input value={consentRecordId} onChange={(event) => setConsentRecordId(event.target.value)} maxLength={200} required /></label>
                <label className="consent-checkbox"><input type="checkbox" checked={consentVerified} onChange={(event) => setConsentVerified(event.target.checked)} required /> I verified that this review is authorized for AI-training preference research.</label>
                <div className="score-grid">{scoreFields.map(([key, label]) => (
                  <label key={key}>{label}<input type="number" min="1" max="100" value={scores[key]} onChange={(event) => setScores((current) => ({ ...current, [key]: Number(event.target.value) }))} required /></label>
                ))}</div>
                <button type="submit" disabled={busy || !consentVerified}>{busy ? "Submitting…" : "Submit for manual review"}</button>
              </form>
              {notice && <p className="admin-notice" role="status">{notice}</p>}
            </section>
            <section className="admin-card">
              <h2>Recent feedback queue</h2>
              <div className="feedback-list">{feedback.map((item) => (
                <article key={item.id}>
                  <strong>#{item.id} · {item.review_state}{item.flagged_for_review ? " · Flagged low score" : ""}</strong>
                  <span>{item.reviewer_id} · {new Date(item.created_at).toLocaleString()}</span>
                  <code>{item.output_sha256}</code>
                  <small>Training ingested: no</small>
                  {item.review_state === "pending_manual_review" && (
                    <div className="second-review">
                      <label>Second reviewer ID<input value={secondReviewerId} onChange={(event) => setSecondReviewerId(event.target.value)} maxLength={120} required /></label>
                      <label>Review note<input value={reviewNote} onChange={(event) => setReviewNote(event.target.value)} maxLength={1000} required /></label>
                      <label className="consent-checkbox"><input type="checkbox" checked={reviewConsentVerified} onChange={(event) => setReviewConsentVerified(event.target.checked)} required /> I verified authority to review this record.</label>
                      <div className="review-actions">
                        <button type="button" disabled={busy || !reviewConsentVerified || !secondReviewerId.trim() || !reviewNote.trim()} onClick={() => void resolveFeedback(item.id, "accept")}>Accept for preference research</button>
                        <button type="button" disabled={busy || !reviewConsentVerified || !secondReviewerId.trim() || !reviewNote.trim()} onClick={() => void resolveFeedback(item.id, "reject")}>Reject</button>
                      </div>
                    </div>
                  )}
                  {item.review_note && <small>Review: {item.review_note}</small>}
                </article>
              ))}{!feedback.length && <p>No reviewer feedback submitted yet.</p>}</div>
            </section>
          </div>
        </>
      ) : <p>Loading protected training status…</p>}
    </main>
  );
}
