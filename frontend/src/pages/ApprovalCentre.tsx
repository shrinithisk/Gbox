import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import {
  CheckCircle2,
  RefreshCw,
  RotateCcw,
  Send,
  ShieldCheck,
  XCircle,
} from "lucide-react";
import { ApprovalDraft, api } from "../api/client";

interface ApprovalCentreProps {
  onApprovalChange: () => Promise<void>;
}

const approvalBadge: Record<string, string> = {
  pending: "bg-amber-50 text-amber-700 border-amber-200",
  approved: "bg-emerald-50 text-emerald-700 border-emerald-200",
  rejected: "bg-rose-50 text-rose-700 border-rose-200",
};

export function ApprovalCentre({ onApprovalChange }: ApprovalCentreProps) {
  const [tab, setTab] = useState<"pending" | "all">("pending");
  const [items, setItems] = useState<ApprovalDraft[]>([]);
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [editedBody, setEditedBody] = useState("");
  const [labelsInput, setLabelsInput] = useState("");
  const [archive, setArchive] = useState(false);
  const [feedback, setFeedback] = useState("");
  const [loading, setLoading] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const loadApprovals = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const list =
        tab === "pending"
          ? await api.listPendingApprovals()
          : await api.listAllApprovals();
      setItems(list);
      if (list.length > 0 && !list.some((d) => d.id === selectedId)) {
        setSelectedId(list[0].id);
      } else if (list.length === 0) {
        setSelectedId(null);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load drafts");
    } finally {
      setLoading(false);
    }
  }, [tab, selectedId]);

  useEffect(() => {
    loadApprovals();
  }, [loadApprovals]);

  const selected = items.find((d) => d.id === selectedId) ?? null;

  useEffect(() => {
    if (!selected) return;
    setEditedBody(selected.body);
    setLabelsInput(selected.proposed_labels.join(", "));
    setArchive(selected.proposed_action === "reply_and_archive");
    setFeedback("");
  }, [selected?.id, selected?.body]);

  const parseLabels = () =>
    labelsInput
      .split(",")
      .map((s) => s.trim())
      .filter(Boolean);

  const handleDecision = async (action: "approve" | "revise" | "reject") => {
    if (!selected) return;
    setSubmitting(true);
    setError(null);
    setMessage(null);
    try {
      // Handle standalone drafts created via /ai-reply or Chat Orchestrator (outside LangGraph interrupt checkpoint)
      if (
        action === "approve" &&
        (selected.graph_thread_id.startsWith("reply-") ||
          selected.graph_thread_id.startsWith("orch-"))
      ) {
        await api.composeEmail({
          to_email: selected.recipient,
          subject: selected.subject,
          body: editedBody,
          confirmed: true,
        });
        setMessage(`Email sent to ${selected.recipient}.`);
        await Promise.all([loadApprovals(), onApprovalChange()]);
        return;
      }

      const res = await api.decideApproval(selected.id, {
        action,
        edited_body: action === "approve" ? editedBody : undefined,
        proposed_labels: parseLabels(),
        archive,
        feedback: feedback.trim() || undefined,
      });

      if (action === "approve") {
        if (res.draft.execution_status === "executed") {
          setMessage("Approved and executed in Gmail.");
        } else {
          setError(
            res.draft.error_message ||
              "Approved, but Gmail execution failed. Check permissions or retry."
          );
        }
      } else if (action === "revise") {
        setMessage("Draft revised by Gbox agent.");
      } else {
        setMessage("Draft rejected and cancelled.");
      }

      await Promise.all([loadApprovals(), onApprovalChange()]);
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Failed to process draft action"
      );
    } finally {
      setSubmitting(false);
    }
  };

  const handleRetry = async () => {
    if (!selected) return;
    setSubmitting(true);
    setError(null);
    setMessage(null);
    try {
      const res = await api.retryApproval(selected.id);
      if (res.draft.execution_status === "executed") {
        setMessage("Retried execution succeeded in Gmail.");
      } else {
        setError(res.draft.error_message || "Retry execution failed.");
      }
      await Promise.all([loadApprovals(), onApprovalChange()]);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Retry failed");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="space-y-6 max-w-6xl">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div>
          <h2 className="text-2xl font-bold text-slate-900">Drafts</h2>
        </div>

        <div className="flex items-center gap-2">
          <button
            onClick={() => setTab("pending")}
            className={`px-3 py-1.5 rounded-xl text-sm font-medium border ${
              tab === "pending"
                ? "bg-amber-50 border-amber-200 text-amber-800"
                : "bg-white border-slate-200 text-slate-600 hover:bg-slate-50"
            }`}
          >
            Pending Review
          </button>
          <button
            onClick={() => setTab("all")}
            className={`px-3 py-1.5 rounded-xl text-sm font-medium border ${
              tab === "all"
                ? "bg-indigo-50 border-indigo-200 text-indigo-800"
                : "bg-white border-slate-200 text-slate-600 hover:bg-slate-50"
            }`}
          >
            All Drafts
          </button>
          <button
            onClick={loadApprovals}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl bg-white border border-slate-200 hover:bg-slate-50 text-sm text-slate-700"
          >
            <RefreshCw className="h-4 w-4" />
            Refresh
          </button>
        </div>
      </div>

      {message && (
        <div className="rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-2.5 text-sm text-emerald-800">
          {message}
        </div>
      )}
      {error && (
        <div className="rounded-xl border border-rose-200 bg-rose-50 px-4 py-2.5 text-sm text-rose-700">
          {error}
        </div>
      )}

      {loading ? (
        <p className="text-sm text-slate-500">Loading drafts...</p>
      ) : items.length === 0 ? (
        <div className="rounded-2xl border border-slate-200 bg-white p-10 text-center space-y-3 shadow-sm">
          <div className="mx-auto h-11 w-11 rounded-full bg-indigo-50 border border-indigo-100 flex items-center justify-center text-indigo-600">
            <ShieldCheck className="h-6 w-6" />
          </div>
          <h3 className="text-lg font-semibold text-slate-900">
            {tab === "pending" ? "No Pending Drafts" : "No Draft History Yet"}
          </h3>
          <p className="text-sm text-slate-500 max-w-xl mx-auto">
            Open any email in{" "}
            <Link to="/" className="text-indigo-600 underline">
              Inbox
            </Link>{" "}
            and click <strong>AI Reply</strong> or ask the{" "}
            <strong>Gbox AI Assistant</strong> to prepare a draft.
          </p>
        </div>
      ) : (
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-5">
          <div className="lg:col-span-4 rounded-2xl border border-slate-200 bg-white divide-y divide-slate-100 max-h-[70vh] overflow-y-auto shadow-sm">
            {items.map((item) => (
              <button
                key={item.id}
                onClick={() => setSelectedId(item.id)}
                className={`w-full text-left p-4 transition-colors ${
                  item.id === selected?.id
                    ? "bg-[#EEF2FF] border-l-4 border-l-indigo-600"
                    : "hover:bg-slate-50"
                }`}
              >
                <div className="flex items-center justify-between gap-2">
                  <span
                    className={`px-2 py-0.5 rounded-full text-[11px] font-medium border ${
                      approvalBadge[item.approval_status] ??
                      approvalBadge.pending
                    }`}
                  >
                    {item.approval_status}
                  </span>
                  <span className="text-[11px] text-slate-400">
                    {item.proposed_action}
                  </span>
                </div>
                <p className="font-semibold text-sm text-slate-900 truncate mt-1.5">
                  {item.subject}
                </p>
                <p className="text-xs text-slate-500 truncate mt-0.5">
                  To: {item.recipient}
                </p>
              </button>
            ))}
          </div>

          {selected && (
            <div className="lg:col-span-8 rounded-2xl border border-slate-200 bg-white p-5 space-y-4 shadow-sm">
              <div className="flex flex-wrap items-start justify-between gap-2 border-b border-slate-100 pb-3">
                <div>
                  <h3 className="text-lg font-semibold text-slate-900">
                    {selected.subject}
                  </h3>
                  <p className="text-xs text-slate-500 mt-0.5">
                    Reply to {selected.email_sender} · Draft #{selected.id}
                  </p>
                </div>
                <div className="flex items-center gap-2 text-xs">
                  <span
                    className={`px-2.5 py-0.5 rounded-full border font-medium ${
                      approvalBadge[selected.approval_status] ??
                      approvalBadge.pending
                    }`}
                  >
                    {selected.approval_status}
                  </span>
                  <span className="px-2.5 py-0.5 rounded-full bg-slate-100 text-slate-700">
                    {selected.execution_status}
                  </span>
                </div>
              </div>

              {selected.email_snippet && (
                <div className="rounded-xl bg-slate-50 border border-slate-200 p-3 text-xs text-slate-600">
                  <strong className="text-slate-800">Original Email:</strong>{" "}
                  {selected.email_snippet}
                </div>
              )}

              <div>
                <label className="block text-xs font-semibold text-slate-700 mb-1">
                  Reply Body (To: {selected.recipient})
                </label>
                <textarea
                  rows={7}
                  value={editedBody}
                  onChange={(e) => setEditedBody(e.target.value)}
                  disabled={selected.approval_status !== "pending"}
                  className="w-full rounded-xl bg-white border border-slate-200 p-3 text-sm text-slate-800 focus:outline-none focus:border-indigo-500 disabled:bg-slate-50"
                />
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div>
                  <label className="block text-xs font-semibold text-slate-700 mb-1">
                    Gmail Labels (comma-separated)
                  </label>
                  <input
                    type="text"
                    value={labelsInput}
                    onChange={(e) => setLabelsInput(e.target.value)}
                    disabled={selected.approval_status !== "pending"}
                    className="w-full rounded-xl bg-white border border-slate-200 px-3 py-2 text-sm text-slate-800"
                  />
                </div>
                <div className="flex items-end pb-2">
                  <label className="inline-flex items-center gap-2 text-sm text-slate-700 cursor-pointer">
                    <input
                      type="checkbox"
                      checked={archive}
                      onChange={(e) => setArchive(e.target.checked)}
                      disabled={selected.approval_status !== "pending"}
                      className="rounded border-slate-300"
                    />
                    Archive original email after executing
                  </label>
                </div>
              </div>

              {selected.approval_status === "pending" && (
                <>
                  <div>
                    <label className="block text-xs font-semibold text-slate-700 mb-1">
                      Revision Feedback (optional)
                    </label>
                    <input
                      type="text"
                      value={feedback}
                      onChange={(e) => setFeedback(e.target.value)}
                      placeholder="e.g. Make it warmer and shorter..."
                      className="w-full rounded-xl bg-white border border-slate-200 px-3 py-2 text-sm text-slate-800"
                    />
                  </div>

                  <div className="flex flex-wrap items-center gap-2.5 pt-2">
                    <button
                      onClick={() => handleDecision("approve")}
                      disabled={submitting}
                      className="inline-flex items-center gap-1.5 px-4 py-2 rounded-full bg-indigo-600 hover:bg-indigo-700 disabled:opacity-50 text-white font-semibold text-sm"
                    >
                      <Send className="h-4 w-4" />
                      Approve & Send
                    </button>
                    {!selected.graph_thread_id.startsWith("reply-") &&
                      !selected.graph_thread_id.startsWith("orch-") && (
                        <button
                          onClick={() => handleDecision("revise")}
                          disabled={submitting}
                          className="inline-flex items-center gap-1.5 px-4 py-2 rounded-full bg-indigo-50 border border-indigo-200 hover:bg-indigo-100 text-indigo-700 font-medium text-sm"
                        >
                          <RotateCcw className="h-4 w-4" />
                          Revise with Agent
                        </button>
                      )}
                    <button
                      onClick={() => handleDecision("reject")}
                      disabled={submitting}
                      className="inline-flex items-center gap-1.5 px-4 py-2 rounded-full border border-rose-200 hover:bg-rose-50 text-rose-700 font-medium text-sm"
                    >
                      <XCircle className="h-4 w-4" />
                      Reject
                    </button>
                  </div>
                </>
              )}

              {selected.approval_status === "approved" &&
                selected.execution_status === "failed" && (
                  <div className="rounded-xl border border-rose-200 bg-rose-50 p-3 space-y-2">
                    <p className="text-xs text-rose-700">
                      Execution error: {selected.error_message}
                    </p>
                    <button
                      onClick={handleRetry}
                      disabled={submitting}
                      className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-amber-500 hover:bg-amber-600 text-white font-medium text-xs"
                    >
                      <CheckCircle2 className="h-3.5 w-3.5" />
                      Retry Gmail Execution
                    </button>
                  </div>
                )}
            </div>
          )}
        </div>
      )}
    </div>
  );
}
