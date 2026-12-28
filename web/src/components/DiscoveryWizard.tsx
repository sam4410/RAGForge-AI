"use client";

import React, { useEffect, useState } from "react";
import { CheckCircle2, HelpCircle, Sparkles, UserCheck, AlertTriangle } from "lucide-react";
import { api, ApiError } from "@/lib/api";
import type {
  AnswerRecord,
  BriefIngestResponse,
  QuestionDefinition,
  QuestionnaireSection,
  QuestionsResponse,
  RequirementStatus,
} from "@/lib/types";

const SECTION_LABELS: Record<QuestionnaireSection, string> = {
  A: "A · Business Goal & Non-RAG Check",
  B: "B · Data Sources & Modalities",
  C: "C · Query Patterns & Reasoning",
  D: "D · Quality, Citations & Abstention",
  E: "E · Failure Consequences & Risk",
  F: "F · Security, ACLs & Residency",
  G: "G · Latency & Scale",
  H: "H · Deployment & Providers",
  I: "I · Budget & Ops Capacity",
};

interface Props {
  actor: string;
  sectionOwners: Record<string, string>;
  onRefreshOverview: () => Promise<void>;
}

export function DiscoveryWizard({ actor, sectionOwners, onRefreshOverview }: Props) {
  const [data, setData] = useState<QuestionsResponse | null>(null);
  const [activeSection, setActiveSection] = useState<QuestionnaireSection>("A");
  const [coreOnly, setCoreOnly] = useState(false);
  const [draftInputs, setDraftInputs] = useState<Record<string, unknown>>({});
  const [savingId, setSavingId] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  // Brief-First AI drawer state
  const [showBrief, setShowBrief] = useState(false);
  const [briefText, setBriefText] = useState("");
  const [useOfflineFake, setUseOfflineFake] = useState(true);
  const [briefLoading, setBriefLoading] = useState(false);
  const [briefResult, setBriefResult] = useState<BriefIngestResponse | null>(null);

  // Section owner delegation
  const [ownerInput, setOwnerInput] = useState("");

  async function loadQuestions() {
    try {
      const res = await api.getQuestions({ coreOnly });
      setData(res);
      const initial: Record<string, unknown> = {};
      for (const q of res.questions) {
        const ans = res.answers[q.question_id];
        if (ans !== undefined) {
          initial[q.question_id] = ans.value;
        }
      }
      setDraftInputs(initial);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load questions.");
    }
  }

  useEffect(() => {
    void loadQuestions();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [coreOnly]);

  async function saveAnswer(q: QuestionDefinition, status: RequirementStatus = "confirmed") {
    setSavingId(q.question_id);
    setError(null);
    setMessage(null);
    try {
      let value: unknown = draftInputs[q.question_id];
      if (status === "unknown" || status === "not_applicable") {
        value = null;
      } else if (q.input_type === "list_text" && typeof value === "string") {
        value = value
          .split("\n")
          .map((s) => s.trim())
          .filter(Boolean);
      } else if (q.input_type === "integer" && typeof value === "string") {
        value = parseInt(value, 10);
      } else if (q.input_type === "number" && typeof value === "string") {
        value = parseFloat(value);
      }

      const res = await api.recordAnswer({
        question_id: q.question_id,
        value,
        status,
        actor,
        expected_etag: data?.revision_etag ?? null,
      });
      const unlocked =
        res.newly_unlocked_question_ids.length > 0
          ? ` Unlocked follow-ups: ${res.newly_unlocked_question_ids.join(", ")}.`
          : "";
      setMessage(`Saved ${q.question_id} (${status}).${unlocked}`);
      await loadQuestions();
      await onRefreshOverview();
    } catch (err) {
      setError(err instanceof ApiError ? `${err.code}: ${err.message}` : String(err));
    } finally {
      setSavingId(null);
    }
  }

  async function confirmAssumed(questionId: string) {
    setSavingId(questionId);
    setError(null);
    try {
      await api.confirmAssumed({ question_id: questionId, actor });
      setMessage(`Confirmed AI-extracted answer ${questionId}.`);
      await loadQuestions();
      await onRefreshOverview();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setSavingId(null);
    }
  }

  async function handleIngestBrief(e: React.FormEvent) {
    e.preventDefault();
    if (!briefText.trim()) return;
    setBriefLoading(true);
    setError(null);
    try {
      const res = await api.ingestBrief({
        brief_text: briefText,
        actor,
        use_offline_fake: useOfflineFake,
      });
      setBriefResult(res);
      setMessage(
        `Brief ingested via ${res.provider_name}/${res.model_name}: ${res.accepted_proposals.length} assumed answers drafted.`
      );
      await loadQuestions();
      await onRefreshOverview();
    } catch (err) {
      setError(err instanceof ApiError ? `${err.code}: ${err.message}` : String(err));
    } finally {
      setBriefLoading(false);
    }
  }

  async function handleAssignOwner() {
    if (!ownerInput.trim()) return;
    try {
      await api.assignSection({ section: activeSection, assignee: ownerInput.trim(), actor });
      setOwnerInput("");
      setMessage(`Assigned section ${activeSection} to ${ownerInput.trim()}.`);
      await onRefreshOverview();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  }

  const allQuestions = data?.questions ?? [];
  const sectionQuestions = allQuestions.filter((q) => q.section === activeSection);
  const answers = data?.answers ?? {};

  return (
    <div className="space-y-6">
      {/* Brief-First AI Drawer Toggle */}
      <div className="rounded-xl border border-indigo-200 bg-indigo-50/70 p-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2.5">
            <Sparkles className="h-5 w-5 text-indigo-600" />
            <div>
              <h3 className="text-sm font-semibold text-indigo-950">
                Brief-First AI Extraction (Optional Fast-Start)
              </h3>
              <p className="text-xs text-indigo-800">
                Paste a rough project brief or PRD. Proposals are strictly verified against verbatim
                quotes, tagged <code className="font-mono">assumed</code>, and never overwrite
                confirmed answers.
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={() => setShowBrief((v) => !v)}
            className="rounded-lg bg-indigo-600 px-3.5 py-2 text-xs font-medium text-white shadow-sm hover:bg-indigo-700"
          >
            {showBrief ? "Hide Brief Drawer" : "Paste Project Brief"}
          </button>
        </div>

        {showBrief && (
          <form onSubmit={handleIngestBrief} className="mt-4 space-y-3 border-t border-indigo-200 pt-4">
            <textarea
              rows={4}
              value={briefText}
              onChange={(e) => setBriefText(e.target.value)}
              placeholder="Example: We need an internal assistant to answer employee HR policy questions across PDF handbooks, Confluence, and Jira with strict EU data residency..."
              className="w-full rounded-lg border border-indigo-200 bg-white p-3 text-sm focus:border-indigo-500 focus:outline-none"
            />
            <div className="flex flex-wrap items-center justify-between gap-3">
              <label className="flex items-center gap-2 text-xs text-slate-700">
                <input
                  type="checkbox"
                  checked={useOfflineFake}
                  onChange={(e) => setUseOfflineFake(e.target.checked)}
                  className="rounded border-slate-300"
                />
                Use deterministic offline extractor (uncheck to call configured OpenAI/Gemini LLM)
              </label>
              <button
                type="submit"
                disabled={briefLoading || !briefText.trim()}
                className="rounded-lg bg-slate-900 px-4 py-2 text-xs font-medium text-white hover:bg-slate-800 disabled:opacity-50"
              >
                {briefLoading ? "Extracting..." : "Extract Draft Answers"}
              </button>
            </div>

            {briefResult && (
              <div className="rounded-lg border border-indigo-200 bg-white p-3 text-xs space-y-2">
                <div className="font-semibold text-slate-800">
                  Extracted via {briefResult.provider_name}/{briefResult.model_name} — Accepted:{" "}
                  {briefResult.accepted_proposals.length}, Rejected:{" "}
                  {briefResult.rejected_proposals.length}
                </div>
                {briefResult.security_warnings.length > 0 && (
                  <div className="rounded bg-amber-50 p-2 text-amber-900">
                    <AlertTriangle className="mr-1 inline h-3.5 w-3.5" />
                    Security warnings: {briefResult.security_warnings.join(" | ")}
                  </div>
                )}
              </div>
            )}
          </form>
        )}
      </div>

      {error && (
        <div role="alert" className="rounded-lg border border-red-200 bg-red-50 p-3 text-sm text-red-800">
          {error}
        </div>
      )}
      {message && (
        <div role="status" className="rounded-lg border border-emerald-200 bg-emerald-50 p-3 text-sm text-emerald-800">
          {message}
        </div>
      )}

      {/* Main 2-column Adaptive Discovery Layout */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        {/* Left Sidebar: 9 Sections */}
        <aside className="lg:col-span-4 space-y-3">
          <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
            <div className="mb-3 flex items-center justify-between">
              <span className="text-xs font-semibold uppercase tracking-wide text-slate-500">
                Sections A–I
              </span>
              <label className="flex items-center gap-1.5 text-xs text-slate-600">
                <input
                  type="checkbox"
                  checked={coreOnly}
                  onChange={(e) => setCoreOnly(e.target.checked)}
                />
                Core only
              </label>
            </div>
            <nav aria-label="Discovery sections" className="space-y-1">
              {(Object.keys(SECTION_LABELS) as QuestionnaireSection[]).map((sec) => {
                const secQs = allQuestions.filter((q) => q.section === sec);
                const answered = secQs.filter((q) => answers[q.question_id] !== undefined).length;
                const active = activeSection === sec;
                return (
                  <button
                    key={sec}
                    type="button"
                    onClick={() => setActiveSection(sec)}
                    className={`flex w-full items-center justify-between rounded-lg px-3 py-2 text-left text-xs font-medium transition ${
                      active
                        ? "bg-brand-50 text-brand-700 ring-1 ring-brand-200"
                        : "text-slate-700 hover:bg-slate-100"
                    }`}
                  >
                    <span className="truncate">{SECTION_LABELS[sec]}</span>
                    <span className="ml-2 shrink-0 rounded-full bg-slate-100 px-2 py-0.5 text-[11px] text-slate-600">
                      {answered}/{secQs.length}
                    </span>
                  </button>
                );
              })}
            </nav>

            {data && (
              <div className="mt-4 border-t border-slate-100 pt-3 text-xs text-slate-600">
                <div className="flex justify-between">
                  <span>Informational Progress</span>
                  <span className="font-semibold">
                    {data.progress.answered_count}/{data.progress.total_visible} (
                    {data.progress.completeness_pct}%)
                  </span>
                </div>
                <p className="mt-1 text-[11px] text-slate-500">
                  Progress percentage is informational only; Gate G1 checks real criteria.
                </p>
              </div>
            )}
          </div>

          {/* Section Owner Delegation */}
          <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm space-y-2">
            <div className="flex items-center gap-1.5 text-xs font-semibold text-slate-700">
              <UserCheck className="h-4 w-4 text-slate-500" />
              Section {activeSection} Owner
            </div>
            <p className="text-xs text-slate-500">
              Current:{" "}
              <span className="font-medium text-slate-800">
                {sectionOwners[activeSection] || "Unassigned"}
              </span>
            </p>
            <div className="flex gap-2">
              <input
                type="text"
                value={ownerInput}
                onChange={(e) => setOwnerInput(e.target.value)}
                placeholder="e.g., infosec.lead"
                className="flex-1 rounded-lg border border-slate-200 px-2.5 py-1.5 text-xs"
              />
              <button
                type="button"
                onClick={handleAssignOwner}
                className="rounded-lg bg-slate-800 px-3 py-1.5 text-xs font-medium text-white hover:bg-slate-700"
              >
                Assign
              </button>
            </div>
          </div>
        </aside>

        {/* Right Panel: Questions in Active Section */}
        <section className="lg:col-span-8 space-y-4">
          <div className="flex items-center justify-between">
            <h2 className="text-lg font-semibold text-slate-900">
              {SECTION_LABELS[activeSection]}
            </h2>
            <span className="text-xs text-slate-500">
              {sectionQuestions.length} visible question(s)
            </span>
          </div>

          {sectionQuestions.map((q) => {
            const ans: AnswerRecord | undefined = answers[q.question_id];
            const val = draftInputs[q.question_id];

            return (
              <div
                key={q.question_id}
                className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm space-y-3"
              >
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <div>
                    <div className="flex items-center gap-2">
                      <span className="rounded bg-slate-100 px-2 py-0.5 font-mono text-xs font-semibold text-slate-700">
                        {q.question_id}
                      </span>
                      {q.required && (
                        <span className="rounded bg-rose-50 px-2 py-0.5 text-[11px] font-medium text-rose-700">
                          Required
                        </span>
                      )}
                      {q.hard_constraint && (
                        <span className="rounded bg-amber-50 px-2 py-0.5 text-[11px] font-medium text-amber-800">
                          Hard Constraint
                        </span>
                      )}
                      {ans && (
                        <span
                          className={`rounded px-2 py-0.5 text-[11px] font-medium ${
                            ans.status === "confirmed"
                              ? "bg-emerald-50 text-emerald-700"
                              : ans.status === "assumed"
                              ? "bg-indigo-50 text-indigo-700"
                              : "bg-slate-100 text-slate-600"
                          }`}
                        >
                          {ans.status}
                        </span>
                      )}
                    </div>
                    <label className="mt-1.5 block text-sm font-medium text-slate-900">
                      {q.prompt}
                    </label>
                    {q.help_text && <p className="mt-0.5 text-xs text-slate-500">{q.help_text}</p>}
                  </div>
                </div>

                {/* Dynamic Input Control */}
                <QuestionInput
                  question={q}
                  value={val}
                  onChange={(nextVal) =>
                    setDraftInputs((prev) => ({ ...prev, [q.question_id]: nextVal }))
                  }
                />

                {/* Action Row */}
                <div className="flex flex-wrap items-center justify-between gap-2 pt-1">
                  <div className="flex flex-wrap gap-2">
                    <button
                      type="button"
                      disabled={savingId === q.question_id}
                      onClick={() => saveAnswer(q, "confirmed")}
                      className="inline-flex items-center gap-1.5 rounded-lg bg-brand-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-brand-700 disabled:opacity-50"
                    >
                      <CheckCircle2 className="h-3.5 w-3.5" />
                      {savingId === q.question_id ? "Saving..." : "Save Confirmed"}
                    </button>

                    {ans?.status === "assumed" && (
                      <button
                        type="button"
                        disabled={savingId === q.question_id}
                        onClick={() => confirmAssumed(q.question_id)}
                        className="rounded-lg border border-indigo-300 bg-indigo-50 px-3 py-1.5 text-xs font-medium text-indigo-800 hover:bg-indigo-100"
                      >
                        Confirm AI Draft
                      </button>
                    )}
                  </div>

                  <div className="flex gap-2">
                    <button
                      type="button"
                      disabled={savingId === q.question_id}
                      onClick={() => saveAnswer(q, "unknown")}
                      className="inline-flex items-center gap-1 rounded-lg border border-slate-200 px-2.5 py-1.5 text-xs text-slate-600 hover:bg-slate-50"
                    >
                      <HelpCircle className="h-3.5 w-3.5" />
                      Unknown
                    </button>
                    {!q.hard_constraint && (
                      <button
                        type="button"
                        disabled={savingId === q.question_id}
                        onClick={() => saveAnswer(q, "not_applicable")}
                        className="rounded-lg border border-slate-200 px-2.5 py-1.5 text-xs text-slate-600 hover:bg-slate-50"
                      >
                        N/A
                      </button>
                    )}
                  </div>
                </div>
              </div>
            );
          })}
        </section>
      </div>
    </div>
  );
}

function QuestionInput({
  question,
  value,
  onChange,
}: {
  question: QuestionDefinition;
  value: unknown;
  onChange: (v: unknown) => void;
}) {
  if (question.input_type === "boolean") {
    return (
      <div className="flex gap-3">
        {[true, false].map((boolVal) => (
          <button
            key={String(boolVal)}
            type="button"
            onClick={() => onChange(boolVal)}
            className={`rounded-lg border px-4 py-2 text-xs font-medium ${
              value === boolVal
                ? "border-brand-600 bg-brand-50 text-brand-700"
                : "border-slate-200 bg-white text-slate-700 hover:bg-slate-50"
            }`}
          >
            {boolVal ? "Yes (True)" : "No (False)"}
          </button>
        ))}
      </div>
    );
  }

  if (question.input_type === "single_select") {
    return (
      <select
        value={typeof value === "string" ? value : ""}
        onChange={(e) => onChange(e.target.value)}
        className="w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm focus:border-brand-500 focus:outline-none"
      >
        <option value="">-- Select an option --</option>
        {question.allowed_values.map((opt) => (
          <option key={opt} value={opt}>
            {opt}
          </option>
        ))}
      </select>
    );
  }

  if (question.input_type === "multi_select") {
    const selected = Array.isArray(value) ? (value as string[]) : [];
    return (
      <div className="flex flex-wrap gap-2">
        {question.allowed_values.map((opt) => {
          const isChecked = selected.includes(opt);
          return (
            <button
              key={opt}
              type="button"
              onClick={() => {
                if (isChecked) {
                  onChange(selected.filter((x) => x !== opt));
                } else {
                  onChange([...selected, opt]);
                }
              }}
              className={`rounded-full border px-3 py-1 text-xs font-medium transition ${
                isChecked
                  ? "border-brand-600 bg-brand-600 text-white"
                  : "border-slate-300 bg-white text-slate-700 hover:bg-slate-50"
              }`}
            >
              {opt}
            </button>
          );
        })}
      </div>
    );
  }

  if (question.input_type === "integer" || question.input_type === "number") {
    return (
      <input
        type="number"
        min={question.min_value ?? undefined}
        max={question.max_value ?? undefined}
        value={value === undefined || value === null ? "" : String(value)}
        onChange={(e) => onChange(e.target.value)}
        placeholder={
          question.min_value !== null && question.max_value !== null
            ? `${question.min_value} – ${question.max_value}`
            : "Enter number"
        }
        className="w-48 rounded-lg border border-slate-300 px-3 py-2 text-sm focus:border-brand-500 focus:outline-none"
      />
    );
  }

  if (question.input_type === "list_text") {
    const strVal = Array.isArray(value)
      ? (value as string[]).join("\n")
      : typeof value === "string"
      ? value
      : "";
    return (
      <textarea
        rows={3}
        value={strVal}
        onChange={(e) => onChange(e.target.value)}
        placeholder="Enter one item per line..."
        className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm focus:border-brand-500 focus:outline-none"
      />
    );
  }

  if (question.input_type === "textarea") {
    return (
      <textarea
        rows={3}
        value={typeof value === "string" ? value : ""}
        onChange={(e) => onChange(e.target.value)}
        className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm focus:border-brand-500 focus:outline-none"
      />
    );
  }

  return (
    <input
      type="text"
      value={typeof value === "string" ? value : ""}
      onChange={(e) => onChange(e.target.value)}
      className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm focus:border-brand-500 focus:outline-none"
    />
  );
}
