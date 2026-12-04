import { useEffect, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import {
  Archive,
  ArrowLeft,
  CheckCircle2,
  FileText,
  Mail,
  RefreshCw,
  Reply,
  RotateCcw,
  Send,
  Sparkles,
  Star,
  Trash2,
} from "lucide-react";
import {
  ApprovalDraft,
  EmailDetail,
  ReplyTone,
  StructuredEmailSummary,
  api,
} from "../api/client";
import { EmailBodyRenderer } from "../components/EmailBodyRenderer";

interface EmailDetailPageProps {
  onActiveEmailChange: (id: number | null) => void;
  onRefreshAll: () => Promise<void>;
}

const TONES: { value: ReplyTone; label: string }[] = [
  { value: "professional", label: "Professional" },
  { value: "formal", label: "Formal" },
  { value: "friendly", label: "Friendly" },
  { value: "concise", label: "Short & Concise" },
  { value: "apologetic", label: "Apologetic" },
];

const CATEGORY_STYLE: Record<string, string> = {
  urgent: "bg-rose-50 text-rose-700 border-rose-200",
  important: "bg-amber-50 text-amber-700 border-amber-200",
  work_academic: "bg-indigo-50 text-indigo-700 border-indigo-200",
  academic: "bg-indigo-50 text-indigo-700 border-indigo-200",
  professional: "bg-sky-50 text-sky-700 border-sky-200",
  personal: "bg-emerald-50 text-emerald-700 border-emerald-200",
  promotions: "bg-purple-50 text-purple-700 border-purple-200",
  promotional: "bg-purple-50 text-purple-700 border-purple-200",
  spam_suspicious: "bg-rose-100 text-rose-800 border-rose-300",
};

export function EmailDetailPage({
  onActiveEmailChange,
  onRefreshAll,
}: EmailDetailPageProps) {
  const { emailId } = useParams();
  const navigate = useNavigate();
  const numericId = emailId ? Number(emailId) : null;

  const [detail, setDetail] = useState<EmailDetail | null>(null);
  const [threadMessages, setThreadMessages] = useState<EmailDetail[]>([]);
  const [loading, setLoading] = useState(true);
  const [refreshingThread, setRefreshingThread] = useState(false);

  const [summary, setSummary] = useState<StructuredEmailSummary | null>(null);
  const [summarizing, setSummarizing] = useState(false);

  const [replyOpen, setReplyOpen] = useState(false);
  const [tone, setTone] = useState<ReplyTone>("professional");
  const [instructions, setInstructions] = useState("");
  const [replyDraft, setReplyDraft] = useState<ApprovalDraft | null>(null);
  const [replyBody, setReplyBody] = useState("");
  const [generatingReply, setGeneratingReply] = useState(false);
  const [confirmSend, setConfirmSend] = useState(false);
  const [sendingReply, setSendingReply] = useState(false);

  const [notice, setNotice] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    onActiveEmailChange(numericId);
    return () => onActiveEmailChange(null);
  }, [numericId, onActiveEmailChange]);

  useEffect(() => {
    if (!numericId) return;
    let cancelled = false;
    setLoading(true);
    setError(null);
    setNotice(null);
    setReplyOpen(false);
    setReplyDraft(null);
    setConfirmSend(false);

    api
      .getEmail(numericId)
      .then(async (em) => {
        if (cancelled) return;
        setDetail(em);
        setSummary(em.analysis?.extracted_info?.structured_summary ?? null);
        if (em.is_unread) {
          await api.patchEmailState(em.id, { is_unread: false });
          if (!cancelled) {
            setDetail({ ...em, is_unread: false });
            await onRefreshAll();
          }
        }
        try {
          const th = await api.getThread(em.gmail_thread_id, false);
          if (!cancelled) setThreadMessages(th.messages);
        } catch {
          if (!cancelled) setThreadMessages([em]);
        }
      })
      .catch((err: Error) => {
        if (!cancelled) setError(err.message);
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });

    return () => {
      cancelled = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [numericId]);

  const handleToggleStar = async () => {
    if (!detail) return;
    const updated = await api.patchEmailState(detail.id, {
      is_starred: !detail.is_starred,
    });
    setDetail(updated);
    await onRefreshAll();
  };

  const handleMarkUnread = async () => {
    if (!detail) return;
    await api.patchEmailState(detail.id, { is_unread: true });
    await onRefreshAll();
    navigate("/");
  };

  const handleArchive = async () => {
    if (!detail) return;
    await api.patchEmailState(detail.id, { is_archived: !detail.is_archived });
    await onRefreshAll();
    navigate("/");
  };

  const handleTrash = async () => {
    if (!detail) return;
    await api.patchEmailState(detail.id, { is_trashed: !detail.is_trashed });
    await onRefreshAll();
    navigate("/");
  };

  const handleRefreshThread = async () => {
    if (!detail) return;
    setRefreshingThread(true);
    try {
      const th = await api.getThread(detail.gmail_thread_id, true);
      setThreadMessages(th.messages);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to refresh thread");
    } finally {
      setRefreshingThread(false);
    }
  };

  const handleSummarize = async (force = false) => {
    if (!detail) return;
    setSummarizing(true);
    setError(null);
    try {
      const res = await api.summarizeEmail(detail.id, force);
      setSummary(res.summary);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Summarisation failed");
    } finally {
      setSummarizing(false);
    }
  };

  const handleGenerateReply = async (selectedTone = tone) => {
    if (!detail) return;
    setReplyOpen(true);
    setGeneratingReply(true);
    setConfirmSend(false);
    setError(null);
    try {
      const res = await api.generateAiReply(detail.id, {
        tone: selectedTone,
        instructions,
        draft_id: replyDraft?.id,
      });
      setReplyDraft(res.draft);
      setReplyBody(res.draft.body);
      setNotice(
        `AI Reply generated (${res.tone} tone). Review & edit before sending.`
      );
      await onRefreshAll();
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "AI Reply generation failed"
      );
    } finally {
      setGeneratingReply(false);
    }
  };

  const handleSendReply = async () => {
    if (!detail || !replyBody.trim()) return;
    setSendingReply(true);
    setError(null);
    try {
      await api.composeEmail({
        to_email: replyDraft?.recipient || detail.sender,
        subject:
          replyDraft?.subject ||
          (detail.subject.toLowerCase().startsWith("re:")
            ? detail.subject
            : `Re: ${detail.subject}`),
        body: replyBody,
        thread_id: detail.gmail_thread_id,
        confirmed: true,
      });
      setNotice("Reply sent via Gmail.");
      setReplyOpen(false);
      setConfirmSend(false);
      setReplyDraft(null);
      await onRefreshAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to send reply");
    } finally {
      setSendingReply(false);
    }
  };

  if (loading) {
    return (
      <div className="max-w-4xl mx-auto bg-white rounded-2xl border border-slate-200 p-10 text-center text-sm text-slate-500">
        Loading email...
      </div>
    );
  }

  if (!detail) {
    return (
      <div className="max-w-4xl mx-auto bg-white rounded-2xl border border-slate-200 p-10 text-center space-y-3">
        <p className="text-sm text-rose-600">{error || "Email not found."}</p>
        <button
          onClick={() => navigate("/")}
          className="inline-flex items-center gap-1.5 px-4 py-2 rounded-full bg-slate-900 text-white text-xs font-medium"
        >
          <ArrowLeft className="h-4 w-4" />
          Back to Inbox
        </button>
      </div>
    );
  }

  const cat = detail.analysis?.category;
  const prio = detail.analysis?.priority;

  return (
    <div className="max-w-4xl mx-auto space-y-4 pb-12">
      {/* Top Action Toolbar */}
      <div className="bg-white rounded-2xl border border-slate-200 px-4 py-2.5 flex flex-wrap items-center justify-between gap-2 shadow-sm sticky top-0 z-20">
        <div className="flex items-center gap-2">
          <button
            onClick={() => navigate(-1)}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-full hover:bg-slate-100 text-xs font-semibold text-slate-700"
          >
            <ArrowLeft className="h-4 w-4" />
            Back to Inbox
          </button>

          <div className="h-4 w-px bg-slate-200" />

          <button
            onClick={handleToggleStar}
            title="Star"
            className="p-2 rounded-full hover:bg-slate-100 text-slate-500"
          >
            <Star
              className={`h-4 w-4 ${
                detail.is_starred ? "fill-amber-400 text-amber-400" : ""
              }`}
            />
          </button>
          <button
            onClick={handleMarkUnread}
            title="Mark as unread"
            className="p-2 rounded-full hover:bg-slate-100 text-slate-500"
          >
            <Mail className="h-4 w-4" />
          </button>
          <button
            onClick={handleArchive}
            title={detail.is_archived ? "Unarchive" : "Archive"}
            className="p-2 rounded-full hover:bg-slate-100 text-slate-500"
          >
            <Archive className="h-4 w-4" />
          </button>
          <button
            onClick={handleTrash}
            title={detail.is_trashed ? "Restore from Trash" : "Delete"}
            className="p-2 rounded-full hover:bg-rose-50 hover:text-rose-600 text-slate-500"
          >
            <Trash2 className="h-4 w-4" />
          </button>
          <button
            onClick={handleRefreshThread}
            disabled={refreshingThread}
            title="Refresh thread from Gmail"
            className="p-2 rounded-full hover:bg-slate-100 text-slate-500"
          >
            <RefreshCw
              className={`h-4 w-4 ${refreshingThread ? "animate-spin" : ""}`}
            />
          </button>
        </div>

        <div className="flex items-center gap-2">
          <button
            onClick={() => handleSummarize(false)}
            disabled={summarizing}
            className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-full bg-indigo-50 hover:bg-indigo-100 text-indigo-700 border border-indigo-200 text-xs font-semibold"
          >
            <Sparkles
              className={`h-3.5 w-3.5 ${summarizing ? "animate-spin" : ""}`}
            />
            {summarizing ? "Summarising..." : "Summarise with AI"}
          </button>
          <button
            onClick={() => handleGenerateReply(tone)}
            disabled={generatingReply}
            className="inline-flex items-center gap-1.5 px-4 py-1.5 rounded-full bg-slate-900 hover:bg-slate-800 text-white text-xs font-semibold"
          >
            <Reply className="h-3.5 w-3.5" />
            {generatingReply ? "Drafting..." : "AI Reply"}
          </button>
        </div>
      </div>

      {notice && (
        <div className="rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-2.5 text-xs font-medium text-emerald-800 flex items-center gap-2">
          <CheckCircle2 className="h-4 w-4 shrink-0" />
          {notice}
        </div>
      )}
      {error && (
        <div className="rounded-xl border border-rose-200 bg-rose-50 px-4 py-2.5 text-xs font-medium text-rose-800">
          {error}
        </div>
      )}

      {/* Subject & Metadata Card */}
      <div className="bg-white rounded-2xl border border-slate-200 px-6 py-5 shadow-sm space-y-3">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <h1 className="text-xl font-bold text-slate-900 leading-snug">
            {detail.subject}
          </h1>
          <div className="flex flex-wrap items-center gap-1.5">
            {cat && (
              <span
                className={`text-xs font-medium px-2.5 py-0.5 rounded-full border ${
                  CATEGORY_STYLE[cat] ||
                  "bg-slate-100 text-slate-700 border-slate-200"
                }`}
              >
                {cat.replace("_", "/")}
              </span>
            )}
            {prio && (
              <span className="text-xs font-semibold capitalize px-2.5 py-0.5 rounded-full bg-slate-100 text-slate-700 border border-slate-200">
                {prio} priority
              </span>
            )}
          </div>
        </div>

        {detail.attachments && detail.attachments.length > 0 && (
          <div className="flex flex-wrap gap-2 pt-1">
            {detail.attachments.map((att, idx) => (
              <span
                key={idx}
                className="inline-flex items-center gap-1.5 text-xs px-3 py-1 rounded-full bg-slate-100 text-slate-700 border border-slate-200"
              >
                <FileText className="h-3.5 w-3.5 text-indigo-600" />
                {att.filename}
              </span>
            ))}
          </div>
        )}
      </div>

      {/* Structured AI Summary Card */}
      {summary && (
        <div className="bg-white rounded-2xl border border-indigo-200 p-5 space-y-3 shadow-sm">
          <div className="flex items-center justify-between">
            <h3 className="text-xs font-bold uppercase tracking-wider text-indigo-700 flex items-center gap-1.5">
              <Sparkles className="h-4 w-4" />
              AI Email Summary
            </h3>
            <button
              onClick={() => handleSummarize(true)}
              disabled={summarizing}
              className="text-xs text-slate-500 hover:text-indigo-600"
            >
              Regenerate summary
            </button>
          </div>
          <p className="text-sm text-slate-800 leading-relaxed">
            {summary.overview}
          </p>

          <div className="grid grid-cols-1 md:grid-cols-2 gap-3 text-xs">
            {summary.important_points.length > 0 && (
              <div className="rounded-xl bg-slate-50 p-3.5 border border-slate-100">
                <p className="font-semibold text-slate-800 mb-1.5">
                  Important Points
                </p>
                <ul className="list-disc list-inside space-y-1 text-slate-600">
                  {summary.important_points.map((pt, i) => (
                    <li key={i}>{pt}</li>
                  ))}
                </ul>
              </div>
            )}
            {summary.action_items.length > 0 && (
              <div className="rounded-xl bg-indigo-50/50 p-3.5 border border-indigo-100">
                <p className="font-semibold text-indigo-900 mb-1.5">
                  Action Items
                </p>
                <ul className="list-disc list-inside space-y-1 text-indigo-800">
                  {summary.action_items.map((a, i) => (
                    <li key={i}>{a}</li>
                  ))}
                </ul>
              </div>
            )}
            {summary.dates_and_deadlines.length > 0 && (
              <div className="rounded-xl bg-amber-50/70 p-3.5 border border-amber-100">
                <p className="font-semibold text-amber-900 mb-1.5">
                  Dates & Deadlines
                </p>
                <ul className="list-disc list-inside space-y-1 text-amber-800">
                  {summary.dates_and_deadlines.map((d, i) => (
                    <li key={i}>{d}</li>
                  ))}
                </ul>
              </div>
            )}
            {summary.questions_to_answer.length > 0 && (
              <div className="rounded-xl bg-emerald-50/60 p-3.5 border border-emerald-100">
                <p className="font-semibold text-emerald-900 mb-1.5">
                  Questions Requiring Response
                </p>
                <ul className="list-disc list-inside space-y-1 text-emerald-800">
                  {summary.questions_to_answer.map((q, i) => (
                    <li key={i}>{q}</li>
                  ))}
                </ul>
              </div>
            )}
          </div>
        </div>
      )}

      {/* AI Reply Composer */}
      {replyOpen && (
        <div className="bg-white rounded-2xl border border-slate-300 p-5 space-y-3 shadow-sm">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h3 className="text-xs font-bold uppercase tracking-wider text-slate-700">
              AI Reply Generator (Review Before Sending)
            </h3>
            <div className="flex flex-wrap gap-1.5">
              {TONES.map((t) => (
                <button
                  key={t.value}
                  onClick={() => {
                    setTone(t.value);
                    handleGenerateReply(t.value);
                  }}
                  className={`px-3 py-1 rounded-full text-xs font-medium border transition-colors ${
                    tone === t.value
                      ? "bg-indigo-600 text-white border-indigo-600"
                      : "bg-slate-50 text-slate-600 border-slate-200 hover:bg-slate-100"
                  }`}
                >
                  {t.label}
                </button>
              ))}
            </div>
          </div>

          <div className="flex gap-2">
            <input
              type="text"
              value={instructions}
              onChange={(e) => setInstructions(e.target.value)}
              placeholder="Optional guidance (e.g. ask for a 2-day extension)..."
              className="flex-1 px-3 py-2 rounded-xl border border-slate-200 text-xs focus:outline-none focus:border-indigo-500"
            />
            <button
              onClick={() => handleGenerateReply(tone)}
              disabled={generatingReply}
              className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl border border-slate-200 hover:bg-slate-100 text-xs font-medium text-slate-700"
            >
              <RotateCcw className="h-3.5 w-3.5" />
              Regenerate
            </button>
          </div>

          <textarea
            rows={7}
            value={replyBody}
            onChange={(e) => setReplyBody(e.target.value)}
            placeholder="Edit generated response..."
            className="w-full rounded-xl border border-slate-200 p-3.5 text-sm text-slate-800 focus:outline-none focus:border-indigo-500"
          />

          <div className="flex flex-wrap items-center justify-between gap-2">
            {confirmSend ? (
              <div className="flex items-center justify-between w-full gap-2 bg-amber-50 border border-amber-200 rounded-xl px-4 py-2.5">
                <span className="text-xs font-medium text-amber-900">
                  Confirm sending this reply to{" "}
                  <strong>{replyDraft?.recipient || detail.sender}</strong>?
                </span>
                <div className="flex items-center gap-2">
                  <button
                    onClick={() => setConfirmSend(false)}
                    className="px-3 py-1.5 rounded-lg border border-slate-300 bg-white text-xs font-medium text-slate-700"
                  >
                    Edit Response
                  </button>
                  <button
                    onClick={handleSendReply}
                    disabled={sendingReply}
                    className="inline-flex items-center gap-1.5 px-4 py-1.5 rounded-lg bg-emerald-600 hover:bg-emerald-700 text-white text-xs font-semibold"
                  >
                    <Send className="h-3.5 w-3.5" />
                    {sendingReply ? "Sending..." : "Confirm & Send"}
                  </button>
                </div>
              </div>
            ) : (
              <>
                <span className="text-xs text-slate-500">
                  Edit freely — Gbox never sends without your confirmation.
                </span>
                <div className="flex items-center gap-2">
                  <button
                    onClick={() => setReplyOpen(false)}
                    className="px-3.5 py-1.5 rounded-full border border-slate-200 text-xs font-medium text-slate-600 hover:bg-slate-50"
                  >
                    Cancel
                  </button>
                  <button
                    onClick={() => setConfirmSend(true)}
                    disabled={!replyBody.trim()}
                    className="inline-flex items-center gap-1.5 px-5 py-1.5 rounded-full bg-indigo-600 hover:bg-indigo-700 disabled:opacity-40 text-white text-xs font-semibold"
                  >
                    <Send className="h-3.5 w-3.5" />
                    Send Email
                  </button>
                </div>
              </>
            )}
          </div>
        </div>
      )}

      {/* Thread Conversation Messages (Full Width & Clean Formatting) */}
      <div className="space-y-4">
        {threadMessages.map((msg) => {
          const initial = (msg.sender || "?").trim()[0]?.toUpperCase() || "?";
          return (
            <div
              key={msg.id}
              className="bg-white rounded-2xl border border-slate-200 p-6 shadow-sm space-y-4"
            >
              <div className="flex flex-wrap items-center justify-between gap-3 pb-3 border-b border-slate-100">
                <div className="flex items-center gap-3 min-w-0">
                  <div className="h-10 w-10 rounded-full bg-indigo-100 text-indigo-700 font-bold text-sm flex items-center justify-center shrink-0">
                    {initial}
                  </div>
                  <div className="min-w-0">
                    <p className="text-sm font-semibold text-slate-900 truncate">
                      {msg.sender}
                    </p>
                    {msg.recipients.length > 0 && (
                      <p className="text-xs text-slate-500 truncate">
                        to {msg.recipients.join(", ")}
                      </p>
                    )}
                  </div>
                </div>
                <span className="text-xs text-slate-500 shrink-0">
                  {msg.received_at
                    ? new Date(msg.received_at).toLocaleString()
                    : ""}
                </span>
              </div>

              <EmailBodyRenderer
                body={msg.clean_body || msg.snippet}
                htmlBody={msg.html_body}
              />
            </div>
          );
        })}
      </div>
    </div>
  );
}
