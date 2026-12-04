import { useCallback, useEffect, useState } from "react";
import {
  BarChart3,
  Clock,
  Inbox,
  MailWarning,
  RefreshCw,
  Reply,
  Sparkles,
} from "lucide-react";
import {
  DailyBriefingResponse,
  DashboardSummary,
  FollowUpItem,
  api,
} from "../api/client";

export function AIInsights() {
  const [summary, setSummary] = useState<DashboardSummary | null>(null);
  const [briefing, setBriefing] = useState<DailyBriefingResponse | null>(null);
  const [followups, setFollowups] = useState<FollowUpItem[]>([]);
  const [loadingBriefing, setLoadingBriefing] = useState(false);
  const [checkingFollowups, setCheckingFollowups] = useState(false);

  const loadAll = useCallback(async () => {
    const [sumRes, fupRes] = await Promise.all([
      api.dashboardSummary(),
      api.listFollowups(),
    ]);
    setSummary(sumRes);
    setFollowups(fupRes);
  }, []);

  const loadBriefing = useCallback(async () => {
    setLoadingBriefing(true);
    try {
      const res = await api.dailyBriefing();
      setBriefing(res);
    } finally {
      setLoadingBriefing(false);
    }
  }, []);

  useEffect(() => {
    loadAll();
    loadBriefing();
  }, [loadAll, loadBriefing]);

  const handleCheckFollowups = async () => {
    setCheckingFollowups(true);
    try {
      await api.checkFollowups();
      await loadAll();
    } finally {
      setCheckingFollowups(false);
    }
  };

  const catEntries = Object.entries(summary?.category_breakdown ?? {});
  const maxCat = Math.max(1, ...catEntries.map(([, v]) => v));

  return (
    <div className="space-y-6 max-w-6xl">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-2xl font-bold text-slate-900">
            AI Insights & Daily Briefing
          </h2>
          <p className="text-sm text-slate-500">
            Real-time email analytics, My Daily Briefing, follow-up monitoring,
            and multi-agent audit logs.
          </p>
        </div>
        <button
          onClick={() => {
            loadAll();
            loadBriefing();
          }}
          className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-full bg-white border border-slate-200 hover:bg-slate-50 text-xs font-medium text-slate-700"
        >
          <RefreshCw className="h-3.5 w-3.5" />
          Refresh Insights
        </button>
      </div>

      {/* KPI Grid */}
      <div className="grid grid-cols-2 lg:grid-cols-5 gap-4">
        <div className="bg-white rounded-2xl border border-slate-200 p-4">
          <div className="flex items-center justify-between text-xs text-slate-500">
            <span>Total Emails</span>
            <Inbox className="h-4 w-4 text-indigo-500" />
          </div>
          <p className="text-2xl font-bold text-slate-900 mt-2">
            {summary?.total_emails ?? "—"}
          </p>
          <p className="text-[11px] text-slate-500 mt-0.5">
            {summary?.unread_emails ?? 0} unread
          </p>
        </div>

        <div className="bg-white rounded-2xl border border-slate-200 p-4">
          <div className="flex items-center justify-between text-xs text-slate-500">
            <span>Urgent / High</span>
            <MailWarning className="h-4 w-4 text-rose-500" />
          </div>
          <p className="text-2xl font-bold text-slate-900 mt-2">
            {summary
              ? summary.urgent_emails + summary.high_priority_emails
              : "—"}
          </p>
          <p className="text-[11px] text-slate-500 mt-0.5">
            {summary?.urgent_emails ?? 0} urgent ·{" "}
            {summary?.high_priority_emails ?? 0} high
          </p>
        </div>

        <div className="bg-white rounded-2xl border border-slate-200 p-4">
          <div className="flex items-center justify-between text-xs text-slate-500">
            <span>Awaiting Replies</span>
            <Reply className="h-4 w-4 text-amber-500" />
          </div>
          <p className="text-2xl font-bold text-slate-900 mt-2">
            {briefing?.stats?.emails_requiring_replies ?? "—"}
          </p>
          <p className="text-[11px] text-slate-500 mt-0.5">
            {summary?.pending_approvals ?? 0} drafts pending review
          </p>
        </div>

        <div className="bg-white rounded-2xl border border-slate-200 p-4">
          <div className="flex items-center justify-between text-xs text-slate-500">
            <span>Pending Tasks</span>
            <BarChart3 className="h-4 w-4 text-emerald-500" />
          </div>
          <p className="text-2xl font-bold text-slate-900 mt-2">
            {summary?.pending_tasks ?? "—"}
          </p>
          <p className="text-[11px] text-slate-500 mt-0.5">
            Extracted from emails
          </p>
        </div>

        <div className="bg-white rounded-2xl border border-slate-200 p-4">
          <div className="flex items-center justify-between text-xs text-slate-500">
            <span>Overdue Follow-ups</span>
            <Clock className="h-4 w-4 text-rose-500" />
          </div>
          <p className="text-2xl font-bold text-slate-900 mt-2">
            {summary?.overdue_followups ?? 0}
          </p>
          <button
            onClick={handleCheckFollowups}
            disabled={checkingFollowups}
            className="text-[11px] text-indigo-600 hover:underline mt-0.5"
          >
            {checkingFollowups ? "Checking..." : "Run Follow-up Check"}
          </button>
        </div>
      </div>

      {/* My Daily Briefing */}
      <div className="bg-white rounded-2xl border border-indigo-200/80 p-5 space-y-4 shadow-sm">
        <div className="flex items-center justify-between gap-3">
          <div className="flex items-center gap-2">
            <div className="h-8 w-8 rounded-xl bg-indigo-600 text-white flex items-center justify-center">
              <Sparkles className="h-4 w-4" />
            </div>
            <div>
              <h3 className="font-semibold text-slate-900">
                My Daily Briefing
              </h3>
              <p className="text-xs text-slate-500">
                Synthesized from your synced inbox, deadlines, and open tasks
              </p>
            </div>
          </div>
          <button
            onClick={loadBriefing}
            disabled={loadingBriefing}
            className="px-3 py-1.5 rounded-lg bg-indigo-50 hover:bg-indigo-100 text-indigo-700 text-xs font-medium"
          >
            {loadingBriefing ? "Generating..." : "Regenerate Briefing"}
          </button>
        </div>

        {briefing && (
          <div className="space-y-4">
            <div className="rounded-xl bg-gradient-to-r from-indigo-50 to-sky-50 p-4 border border-indigo-100">
              <p className="font-semibold text-slate-900 text-sm">
                {briefing.briefing.headline}
              </p>
              <p className="text-xs text-slate-700 mt-1 leading-relaxed">
                {briefing.briefing.executive_summary}
              </p>
            </div>

            <div className="grid grid-cols-1 md:grid-cols-3 gap-4 text-xs">
              <div className="rounded-xl border border-slate-200 p-3.5">
                <p className="font-semibold text-slate-800 mb-1.5">
                  Urgent & Important Highlights
                </p>
                {briefing.briefing.urgent_highlights.length === 0 ? (
                  <p className="text-slate-400">None flagged.</p>
                ) : (
                  <ul className="list-disc list-inside space-y-1 text-slate-600">
                    {briefing.briefing.urgent_highlights.map((item, i) => (
                      <li key={i}>{item}</li>
                    ))}
                  </ul>
                )}
              </div>

              <div className="rounded-xl border border-slate-200 p-3.5">
                <p className="font-semibold text-slate-800 mb-1.5">
                  Upcoming Deadlines
                </p>
                {briefing.briefing.upcoming_deadlines.length === 0 ? (
                  <p className="text-slate-400">No upcoming deadlines.</p>
                ) : (
                  <ul className="list-disc list-inside space-y-1 text-slate-600">
                    {briefing.briefing.upcoming_deadlines.map((item, i) => (
                      <li key={i}>{item}</li>
                    ))}
                  </ul>
                )}
              </div>

              <div className="rounded-xl border border-slate-200 p-3.5">
                <p className="font-semibold text-slate-800 mb-1.5">
                  Recommended Replies
                </p>
                {briefing.briefing.reply_recommendations.length === 0 ? (
                  <p className="text-slate-400">All caught up.</p>
                ) : (
                  <ul className="list-disc list-inside space-y-1 text-slate-600">
                    {briefing.briefing.reply_recommendations.map((item, i) => (
                      <li key={i}>{item}</li>
                    ))}
                  </ul>
                )}
              </div>
            </div>
          </div>
        )}
      </div>

      {/* Charts + Follow-ups */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <div className="bg-white rounded-2xl border border-slate-200 p-5 space-y-3">
          <h3 className="font-semibold text-slate-900 text-sm">
            Category Distribution
          </h3>
          {catEntries.length === 0 ? (
            <p className="text-xs text-slate-400">
              Click "Classify & Extract Tasks" in Inbox to analyze emails.
            </p>
          ) : (
            <div className="space-y-2.5">
              {catEntries.map(([cat, count]) => (
                <div key={cat} className="space-y-1">
                  <div className="flex justify-between text-xs">
                    <span className="capitalize font-medium text-slate-700">
                      {cat.replace("_", " / ")}
                    </span>
                    <span className="text-slate-500">{count}</span>
                  </div>
                  <div className="h-2 rounded-full bg-slate-100 overflow-hidden">
                    <div
                      className="h-full rounded-full bg-indigo-500"
                      style={{ width: `${Math.round((count / maxCat) * 100)}%` }}
                    />
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>

        <div className="bg-white rounded-2xl border border-slate-200 p-5 space-y-3">
          <div className="flex items-center justify-between">
            <h3 className="font-semibold text-slate-900 text-sm">
              Follow-up Agent Queue ({followups.length})
            </h3>
            <button
              onClick={handleCheckFollowups}
              className="text-xs text-indigo-600 hover:underline font-medium"
            >
              Check Overdue
            </button>
          </div>
          {followups.length === 0 ? (
            <p className="text-xs text-slate-400">
              No pending follow-ups scheduled.
            </p>
          ) : (
            <div className="space-y-2 max-h-56 overflow-y-auto">
              {followups.map((f) => (
                <div
                  key={f.id}
                  className="p-3 rounded-xl border border-slate-100 bg-slate-50 flex items-center justify-between gap-2 text-xs"
                >
                  <div className="min-w-0">
                    <p className="font-medium text-slate-800 truncate">
                      {f.email_subject || `Email #${f.email_id}`}
                    </p>
                    <p className="text-slate-500 truncate">{f.reason}</p>
                  </div>
                  <span
                    className={`px-2 py-0.5 rounded-full font-medium shrink-0 ${
                      f.status === "overdue"
                        ? "bg-rose-100 text-rose-700"
                        : f.status === "resolved"
                        ? "bg-emerald-100 text-emerald-700"
                        : "bg-amber-100 text-amber-800"
                    }`}
                  >
                    {f.status}
                  </span>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
