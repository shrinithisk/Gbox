import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import {
  ArrowRight,
  Calendar,
  Newspaper,
  RefreshCw,
  Sparkles,
} from "lucide-react";
import { OneLinerDigestResponse, api } from "../api/client";

function localDateISO(offsetDays = 0): string {
  const dt = new Date();
  dt.setDate(dt.getDate() + offsetDays);
  const y = dt.getFullYear();
  const m = String(dt.getMonth() + 1).padStart(2, "0");
  const d = String(dt.getDate()).padStart(2, "0");
  return `${y}-${m}-${d}`;
}

function cleanSenderName(sender: string): string {
  const match = sender.match(/^"?([^"<]+)"?\s*<.+>$/);
  return match ? match[1].trim() : sender;
}

const PRIORITY_STYLE: Record<string, string> = {
  urgent: "bg-rose-50 text-rose-700 border-rose-200",
  high: "bg-amber-50 text-amber-700 border-amber-200",
  medium: "bg-sky-50 text-sky-700 border-sky-200",
  low: "bg-slate-100 text-slate-600 border-slate-200",
};

export function OneLinerDigest() {
  const [selectedDate, setSelectedDate] = useState<string>(() => localDateISO(0));
  const [mode, setMode] = useState<"date" | "latest">("date");
  const [data, setData] = useState<OneLinerDigestResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadDigest = useCallback(
    async (force = false) => {
      setLoading(true);
      setError(null);
      try {
        const res = await api.oneLinerDigest({
          target_date: mode === "date" ? selectedDate : undefined,
          mode,
          limit: 10,
          force,
        });
        setData(res);
      } catch (err) {
        setError(
          err instanceof Error ? err.message : "Failed to load mail digest"
        );
      } finally {
        setLoading(false);
      }
    },
    [mode, selectedDate]
  );

  useEffect(() => {
    loadDigest(false);
  }, [loadDigest]);

  return (
    <div className="space-y-5 max-w-5xl">
      <div className="flex flex-col md:flex-row md:items-center justify-between gap-4">
        <div>
          <h2 className="text-2xl font-bold text-slate-900 flex items-center gap-2.5">
            <Newspaper className="h-6 w-6 text-indigo-600" />
            Mail Digest
          </h2>
          <p className="text-sm text-slate-500 mt-1">
            One-line summaries of emails by date (or your latest 10 emails) so
            you can decide what to read first.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <div className="inline-flex items-center gap-1.5 bg-white border border-slate-200 rounded-xl px-3 py-1.5">
            <Calendar className="h-4 w-4 text-slate-500" />
            <input
              type="date"
              value={selectedDate}
              onChange={(e) => {
                setSelectedDate(e.target.value);
                setMode("date");
              }}
              className="text-xs font-medium text-slate-800 focus:outline-none bg-transparent"
            />
          </div>

          <button
            onClick={() => {
              setSelectedDate(localDateISO(0));
              setMode("date");
            }}
            className={`px-3 py-1.5 rounded-xl text-xs font-medium border ${
              mode === "date" && selectedDate === localDateISO(0)
                ? "bg-indigo-600 text-white border-indigo-600"
                : "bg-white text-slate-700 border-slate-200 hover:bg-slate-50"
            }`}
          >
            Today
          </button>

          <button
            onClick={() => {
              setSelectedDate(localDateISO(-1));
              setMode("date");
            }}
            className={`px-3 py-1.5 rounded-xl text-xs font-medium border ${
              mode === "date" && selectedDate === localDateISO(-1)
                ? "bg-indigo-600 text-white border-indigo-600"
                : "bg-white text-slate-700 border-slate-200 hover:bg-slate-50"
            }`}
          >
            Yesterday
          </button>

          <button
            onClick={() => setMode("latest")}
            className={`px-3 py-1.5 rounded-xl text-xs font-medium border ${
              mode === "latest"
                ? "bg-slate-900 text-white border-slate-900"
                : "bg-white text-slate-700 border-slate-200 hover:bg-slate-50"
            }`}
          >
            Latest 10
          </button>

          <button
            onClick={() => loadDigest(true)}
            disabled={loading}
            title="Regenerate one-line summaries"
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl bg-indigo-50 hover:bg-indigo-100 text-indigo-700 text-xs font-semibold border border-indigo-200"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
            Refresh
          </button>
        </div>
      </div>

      {data?.fallback_to_latest && (
        <div className="rounded-xl border border-amber-200 bg-amber-50 px-4 py-2.5 text-xs text-amber-800">
          No emails were received on <strong>{data.target_date}</strong> —
          showing one-line summaries for your <strong>latest {data.total} emails</strong> instead.
        </div>
      )}

      {error && (
        <div className="rounded-xl border border-rose-200 bg-rose-50 px-4 py-2.5 text-xs text-rose-700">
          {error}
        </div>
      )}

      <div className="bg-white rounded-2xl border border-slate-200 shadow-sm overflow-hidden">
        <div className="px-5 py-3 border-b border-slate-100 flex items-center justify-between bg-[#FAFBFD]">
          <span className="text-xs font-semibold text-slate-700 flex items-center gap-1.5">
            <Sparkles className="h-3.5 w-3.5 text-indigo-600" />
            {data?.mode === "date" && !data.fallback_to_latest
              ? `Emails on ${data.target_date} (${data.total})`
              : `Latest ${data?.total ?? 0} Emails`}
          </span>
          <span className="text-[11px] text-slate-400">
            Click any summary to open the full email
          </span>
        </div>

        {loading ? (
          <div className="p-10 text-center text-sm text-slate-500">
            Generating crisp one-line summaries...
          </div>
        ) : !data || data.items.length === 0 ? (
          <div className="p-10 text-center text-sm text-slate-500">
            No synced emails found. Click <strong>Sync</strong> in the top bar
            first.
          </div>
        ) : (
          <div className="divide-y divide-slate-100">
            {data.items.map((item, idx) => (
              <Link
                key={item.email_id}
                to={`/email/${item.email_id}`}
                className="flex items-start justify-between gap-4 px-5 py-4 hover:bg-indigo-50/35 transition-colors group"
              >
                <div className="flex items-start gap-3.5 min-w-0">
                  <span className="h-6 w-6 rounded-full bg-slate-100 text-slate-600 font-semibold text-xs flex items-center justify-center shrink-0 mt-0.5">
                    {idx + 1}
                  </span>

                  <div className="min-w-0 space-y-1">
                    <div className="flex flex-wrap items-center gap-2">
                      {item.is_unread && (
                        <span className="h-2 w-2 rounded-full bg-indigo-600 shrink-0" />
                      )}
                      <span className="text-xs font-semibold text-slate-800">
                        {cleanSenderName(item.sender)}
                      </span>
                      <span
                        className={`text-[10px] font-semibold uppercase px-2 py-0.5 rounded-full border ${
                          PRIORITY_STYLE[item.priority] ?? PRIORITY_STYLE.medium
                        }`}
                      >
                        {item.priority}
                      </span>
                      {item.category && (
                        <span className="text-[10px] px-2 py-0.5 rounded-full bg-slate-100 text-slate-600 border border-slate-200">
                          {item.category.replace("_", "/")}
                        </span>
                      )}
                    </div>

                    <p className="text-sm font-semibold text-slate-900 leading-snug">
                      {item.one_liner}
                    </p>

                    <p className="text-xs text-slate-500 truncate">
                      Subject: {item.subject}
                    </p>
                  </div>
                </div>

                <div className="shrink-0 flex flex-col items-end gap-1.5">
                  <span className="text-[11px] text-slate-400">
                    {item.received_at
                      ? new Date(item.received_at).toLocaleString([], {
                          month: "short",
                          day: "numeric",
                          hour: "2-digit",
                          minute: "2-digit",
                        })
                      : ""}
                  </span>
                  <span className="inline-flex items-center gap-1 text-xs font-medium text-indigo-600 opacity-80 group-hover:opacity-100">
                    Read
                    <ArrowRight className="h-3.5 w-3.5" />
                  </span>
                </div>
              </Link>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}
