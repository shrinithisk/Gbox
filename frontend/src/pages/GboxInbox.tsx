import { useEffect, useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import {
  Archive,
  CheckCircle2,
  Mail,
  MailOpen,
  Paperclip,
  RefreshCw,
  Star,
  Trash2,
  Wand2,
} from "lucide-react";
import { AISearchResponse, EmailSummary, api } from "../api/client";

interface GboxInboxProps {
  emails: EmailSummary[];
  loading: boolean;
  searchResult: AISearchResponse | null;
  searchLoading: boolean;
  onClearSearch: () => void;
  onFolderChange: (folder: string) => Promise<void>;
  onRefreshAll: () => Promise<void>;
}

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

const PRIORITY_DOT: Record<string, string> = {
  urgent: "bg-rose-500",
  high: "bg-amber-500",
  medium: "bg-sky-500",
  low: "bg-slate-300",
};

function formatShortDate(iso: string | null): string {
  if (!iso) return "";
  const dt = new Date(iso);
  const now = new Date();
  if (dt.toDateString() === now.toDateString()) {
    return dt.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
  }
  return dt.toLocaleDateString([], { month: "short", day: "numeric" });
}

function cleanSenderName(sender: string): string {
  const match = sender.match(/^"?([^"<]+)"?\s*<.+>$/);
  return match ? match[1].trim() : sender;
}

export function GboxInbox({
  emails,
  loading,
  searchResult,
  searchLoading,
  onClearSearch,
  onFolderChange,
  onRefreshAll,
}: GboxInboxProps) {
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();
  const folder = searchParams.get("folder") || "inbox";
  const [analyzingBatch, setAnalyzingBatch] = useState(false);
  const [statusNotice, setStatusNotice] = useState<string | null>(null);
  const [errorNotice, setErrorNotice] = useState<string | null>(null);

  useEffect(() => {
    onFolderChange(folder);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [folder]);

  const displayList: EmailSummary[] = searchResult
    ? searchResult.matches.map((m) => m.email)
    : emails;

  const handleToggleStar = async (
    e: React.MouseEvent,
    email: EmailSummary
  ) => {
    e.stopPropagation();
    await api.patchEmailState(email.id, { is_starred: !email.is_starred });
    await onRefreshAll();
  };

  const handleToggleUnread = async (
    e: React.MouseEvent,
    email: EmailSummary
  ) => {
    e.stopPropagation();
    await api.patchEmailState(email.id, { is_unread: !email.is_unread });
    await onRefreshAll();
  };

  const handleArchive = async (e: React.MouseEvent, email: EmailSummary) => {
    e.stopPropagation();
    await api.patchEmailState(email.id, { is_archived: !email.is_archived });
    setStatusNotice(email.is_archived ? "Moved to Inbox." : "Archived.");
    await onRefreshAll();
  };

  const handleTrash = async (e: React.MouseEvent, email: EmailSummary) => {
    e.stopPropagation();
    await api.patchEmailState(email.id, { is_trashed: !email.is_trashed });
    setStatusNotice(email.is_trashed ? "Restored from Trash." : "Moved to Trash.");
    await onRefreshAll();
  };

  const handleAnalyzeNew = async () => {
    setAnalyzingBatch(true);
    setErrorNotice(null);
    setStatusNotice(null);
    try {
      const res = await api.analyzePending(2);
      setStatusNotice(
        `Classified ${res.processed} email(s) and extracted tasks.`
      );
      await onRefreshAll();
    } catch (err) {
      setErrorNotice(
        err instanceof Error ? err.message : "Agent classification failed"
      );
    } finally {
      setAnalyzingBatch(false);
    }
  };

  return (
    <div className="bg-white rounded-2xl border border-slate-200/90 shadow-sm flex flex-col min-h-[calc(100vh-7rem)] overflow-hidden">
      {/* Toolbar */}
      <div className="px-5 py-3 border-b border-slate-200 flex flex-wrap items-center justify-between gap-2 bg-white">
        <div className="flex items-center gap-2.5">
          <h2 className="text-sm font-semibold capitalize text-slate-800">
            {searchResult
              ? `Search Results (${searchResult.total})`
              : `${folder} (${displayList.length})`}
          </h2>
          {searchResult && (
            <div className="flex items-center gap-2">
              <span className="text-xs px-2.5 py-0.5 rounded-full bg-indigo-50 text-indigo-700 border border-indigo-200">
                {searchResult.interpretation}
              </span>
              <button
                onClick={onClearSearch}
                className="text-xs text-slate-500 hover:text-slate-900 underline"
              >
                Clear
              </button>
            </div>
          )}
        </div>

        <div className="flex items-center gap-2">
          <button
            onClick={handleAnalyzeNew}
            disabled={analyzingBatch}
            className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-full bg-indigo-50 hover:bg-indigo-100 text-indigo-700 text-xs font-semibold border border-indigo-200/80"
          >
            <Wand2
              className={`h-3.5 w-3.5 ${analyzingBatch ? "animate-spin" : ""}`}
            />
            {analyzingBatch ? "Classifying..." : "Classify & Extract Tasks"}
          </button>
          <button
            onClick={() => onFolderChange(folder)}
            className="p-2 rounded-full hover:bg-slate-100 text-slate-500"
            title="Refresh"
          >
            <RefreshCw className="h-4 w-4" />
          </button>
        </div>
      </div>

      {statusNotice && (
        <div className="mx-5 mt-3 rounded-xl border border-emerald-200 bg-emerald-50 px-3.5 py-2 text-xs text-emerald-800 flex items-center gap-2">
          <CheckCircle2 className="h-4 w-4 shrink-0" />
          {statusNotice}
        </div>
      )}
      {errorNotice && (
        <div className="mx-5 mt-3 rounded-xl border border-rose-200 bg-rose-50 px-3.5 py-2 text-xs text-rose-800">
          {errorNotice}
        </div>
      )}

      {/* Full-width Gmail-style Email Rows */}
      <div className="flex-1 divide-y divide-slate-100">
        {loading || searchLoading ? (
          <div className="p-10 text-center text-sm text-slate-500">
            {searchLoading ? "Searching with Search Agent..." : "Loading emails..."}
          </div>
        ) : displayList.length === 0 ? (
          <div className="p-14 text-center text-sm text-slate-500">
            No emails in {searchResult ? "search results" : folder}.
          </div>
        ) : (
          displayList.map((email) => {
            const matchMeta = searchResult?.matches.find(
              (m) => m.email.id === email.id
            );
            const cat = email.analysis?.category;
            const prio = email.analysis?.priority;

            return (
              <div
                key={email.id}
                onClick={() => navigate(`/email/${email.id}`)}
                className={`group px-5 py-3.5 cursor-pointer flex items-center gap-3 transition-colors ${
                  email.is_unread
                    ? "bg-white hover:bg-indigo-50/40"
                    : "bg-[#F8FAFC]/70 hover:bg-slate-100/80"
                }`}
              >
                {/* Star */}
                <button
                  onClick={(e) => handleToggleStar(e, email)}
                  title={email.is_starred ? "Unstar" : "Star"}
                  className="text-slate-400 hover:text-amber-500 shrink-0"
                >
                  <Star
                    className={`h-4 w-4 ${
                      email.is_starred ? "fill-amber-400 text-amber-400" : ""
                    }`}
                  />
                </button>

                {/* Sender column */}
                <div className="w-48 sm:w-56 shrink-0 flex items-center gap-2 min-w-0">
                  {prio && (
                    <span
                      title={`Priority: ${prio}`}
                      className={`h-2 w-2 rounded-full shrink-0 ${
                        PRIORITY_DOT[prio] || PRIORITY_DOT.low
                      }`}
                    />
                  )}
                  <span
                    className={`text-sm truncate ${
                      email.is_unread
                        ? "font-semibold text-slate-900"
                        : "font-normal text-slate-700"
                    }`}
                  >
                    {cleanSenderName(email.sender || "Unknown")}
                  </span>
                </div>

                {/* Subject + Snippet + Badges */}
                <div className="flex-1 min-w-0 flex items-center gap-2">
                  {cat && (
                    <span
                      className={`text-[10px] font-medium px-2 py-0.5 rounded-full border shrink-0 ${
                        CATEGORY_STYLE[cat] ||
                        "bg-slate-100 text-slate-600 border-slate-200"
                      }`}
                    >
                      {cat.replace("_", "/")}
                    </span>
                  )}

                  <p className="text-sm truncate min-w-0">
                    <span
                      className={
                        email.is_unread
                          ? "font-semibold text-slate-900"
                          : "font-medium text-slate-800"
                      }
                    >
                      {email.subject}
                    </span>
                    <span className="text-slate-400 mx-1.5">—</span>
                    <span className="text-slate-500 font-normal">
                      {email.snippet}
                    </span>
                  </p>

                  {email.attachments && email.attachments.length > 0 && (
                    <span className="hidden md:inline-flex items-center gap-1 text-[11px] px-2 py-0.5 rounded-md bg-slate-100 text-slate-600 border border-slate-200 shrink-0">
                      <Paperclip className="h-3 w-3" />
                      {email.attachments[0].filename}
                    </span>
                  )}

                  {matchMeta && (
                    <span className="hidden xl:inline text-[11px] text-indigo-600 font-medium shrink-0">
                      · {matchMeta.match_reason}
                    </span>
                  )}
                </div>

                {/* Hover Quick Actions / Date */}
                <div className="shrink-0 flex items-center gap-1">
                  <div className="hidden group-hover:flex items-center gap-1 mr-1">
                    <button
                      onClick={(e) => handleToggleUnread(e, email)}
                      title={
                        email.is_unread ? "Mark as read" : "Mark as unread"
                      }
                      className="p-1.5 rounded-full hover:bg-slate-200/70 text-slate-600"
                    >
                      {email.is_unread ? (
                        <MailOpen className="h-3.5 w-3.5" />
                      ) : (
                        <Mail className="h-3.5 w-3.5" />
                      )}
                    </button>
                    <button
                      onClick={(e) => handleArchive(e, email)}
                      title={email.is_archived ? "Unarchive" : "Archive"}
                      className="p-1.5 rounded-full hover:bg-slate-200/70 text-slate-600"
                    >
                      <Archive className="h-3.5 w-3.5" />
                    </button>
                    <button
                      onClick={(e) => handleTrash(e, email)}
                      title={email.is_trashed ? "Restore" : "Delete"}
                      className="p-1.5 rounded-full hover:bg-rose-100 text-slate-600 hover:text-rose-600"
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                    </button>
                  </div>
                  <span
                    className={`text-xs w-16 text-right ${
                      email.is_unread
                        ? "font-semibold text-slate-900"
                        : "text-slate-500"
                    }`}
                  >
                    {formatShortDate(email.received_at)}
                  </span>
                </div>
              </div>
            );
          })
        )}
      </div>
    </div>
  );
}
