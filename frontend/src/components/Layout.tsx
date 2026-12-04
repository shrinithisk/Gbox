import { ReactNode, useState } from "react";
import { NavLink, useLocation, useNavigate } from "react-router-dom";
import {
  Archive,
  BarChart3,
  Bot,
  FileEdit,
  Inbox,
  Mail,
  Newspaper,
  PenSquare,
  RefreshCw,
  Search,
  Send,
  Settings,
  Sparkles,
  Star,
  Trash2,
  X,
} from "lucide-react";
import { AuthStatus, api } from "../api/client";
import { ComposeModal } from "./ComposeModal";
import { FloatingAssistant } from "./FloatingAssistant";
import { SettingsModal } from "./SettingsModal";

interface LayoutProps {
  children: ReactNode;
  auth: AuthStatus | null;
  pendingApprovals: number;
  unreadInboxCount: number;
  syncing: boolean;
  onSync: () => void;
  onDisconnect: () => Promise<void>;
  onSearchSubmit: (q: string) => void;
  onClearSearch: () => void;
  searchQuery: string;
  activeEmailId: number | null;
  onRefreshAll: () => Promise<void>;
  bannerMessage: string | null;
  bannerError: string | null;
}

const folderLinks = [
  { folder: "inbox", label: "Inbox", icon: Inbox },
  { folder: "starred", label: "Starred", icon: Star },
  { folder: "sent", label: "Sent", icon: Send },
  { folder: "important", label: "Important", icon: Sparkles },
  { folder: "archived", label: "Archived", icon: Archive },
  { folder: "trash", label: "Trash", icon: Trash2 },
];

export function Layout({
  children,
  auth,
  pendingApprovals,
  unreadInboxCount,
  syncing,
  onSync,
  onDisconnect,
  onSearchSubmit,
  onClearSearch,
  searchQuery,
  activeEmailId,
  onRefreshAll,
  bannerMessage,
  bannerError,
}: LayoutProps) {
  const location = useLocation();
  const navigate = useNavigate();
  const [composeOpen, setComposeOpen] = useState(false);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [draftQuery, setDraftQuery] = useState(searchQuery);

  const currentParams = new URLSearchParams(location.search);
  const currentFolder =
    location.pathname === "/" ? currentParams.get("folder") || "inbox" : "";

  const handleSubmitSearch = (e: React.FormEvent) => {
    e.preventDefault();
    if (!draftQuery.trim()) {
      onClearSearch();
      return;
    }
    if (location.pathname !== "/") {
      navigate("/");
    }
    onSearchSubmit(draftQuery.trim());
  };

  return (
    <div className="min-h-screen bg-[#F6F8FC] text-slate-900 flex flex-col">
      {/* Top Navigation */}
      <header className="h-16 bg-white/95 backdrop-blur border-b border-slate-200 px-4 sm:px-6 flex items-center justify-between gap-4 sticky top-0 z-30">
        {/* Logo */}
        <div className="flex items-center gap-3 w-56 shrink-0">
          <button
            onClick={() => {
              onClearSearch();
              setDraftQuery("");
              navigate("/");
            }}
            className="flex items-center gap-2.5 text-left"
          >
            <div className="h-9 w-9 rounded-xl bg-gradient-to-tr from-indigo-600 to-sky-500 text-white flex items-center justify-center shadow-sm">
              <Mail className="h-5 w-5" />
            </div>
            <div>
              <span className="text-lg font-bold tracking-tight text-slate-900">
                Gbox
              </span>
              <span className="ml-1.5 text-[10px] font-semibold uppercase tracking-wider px-1.5 py-0.5 rounded bg-indigo-50 text-indigo-600">
                AI
              </span>
            </div>
          </button>
        </div>

        {/* Search Bar */}
        <form
          onSubmit={handleSubmitSearch}
          className="flex-1 max-w-2xl flex items-center bg-[#EEF2F6] focus-within:bg-white focus-within:ring-2 focus-within:ring-indigo-500/25 focus-within:shadow-sm rounded-full px-3.5 py-1.5 border border-transparent focus-within:border-indigo-200 transition-all"
        >
          <Search className="h-4 w-4 text-slate-500 ml-1 shrink-0" />
          <input
            type="text"
            value={draftQuery}
            onChange={(e) => setDraftQuery(e.target.value)}
            placeholder="Search mail by sender, subject, keywords, or attachments..."
            className="flex-1 bg-transparent px-3 py-1 text-sm text-slate-900 placeholder-slate-500 focus:outline-none"
          />
          {draftQuery && (
            <button
              type="button"
              onClick={() => {
                setDraftQuery("");
                onClearSearch();
              }}
              className="p-1 text-slate-400 hover:text-slate-600"
            >
              <X className="h-3.5 w-3.5" />
            </button>
          )}
        </form>

        {/* Right Controls */}
        <div className="flex items-center gap-2 shrink-0">
          {auth?.connected ? (
            <>
              {!auth.has_write_scopes && (
                <a
                  href={api.googleLoginUrl()}
                  className="hidden md:inline-flex items-center gap-1.5 px-3 py-1.5 rounded-full bg-amber-50 border border-amber-200 hover:bg-amber-100 text-amber-800 text-xs font-medium"
                >
                  Grant Send Access
                </a>
              )}
              <button
                onClick={onSync}
                disabled={syncing}
                title="Sync Gmail"
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-full border border-slate-200 bg-white hover:bg-slate-50 text-xs font-medium text-slate-700"
              >
                <RefreshCw
                  className={`h-3.5 w-3.5 ${syncing ? "animate-spin text-indigo-600" : ""}`}
                />
                <span className="hidden sm:inline">
                  {syncing ? "Syncing..." : "Sync"}
                </span>
              </button>
            </>
          ) : (
            <a
              href={api.googleLoginUrl()}
              className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-full bg-indigo-600 hover:bg-indigo-700 text-white text-xs font-medium"
            >
              Connect Gmail
            </a>
          )}

          <button
            onClick={() => setSettingsOpen(true)}
            title="Settings"
            className="p-2 rounded-full hover:bg-slate-100 text-slate-600"
          >
            <Settings className="h-4 w-4" />
          </button>

          <button
            onClick={() => setSettingsOpen(true)}
            title={auth?.email || "Profile"}
            className="h-8 w-8 rounded-full bg-indigo-100 text-indigo-700 font-semibold text-xs flex items-center justify-center border border-indigo-200"
          >
            {auth?.email ? auth.email[0].toUpperCase() : "G"}
          </button>
        </div>
      </header>

      <div className="flex-1 flex min-h-0">
        {/* Left Sidebar */}
        <aside className="w-60 shrink-0 px-3 py-4 flex flex-col gap-4 bg-[#F6F8FC] border-r border-slate-200/70">
          <button
            onClick={() => setComposeOpen(true)}
            className="flex items-center justify-center gap-2.5 w-full py-3 px-4 rounded-2xl bg-slate-900 hover:bg-slate-800 text-white font-medium text-sm shadow-sm transition-colors"
          >
            <PenSquare className="h-4 w-4" />
            Compose
          </button>

          <nav className="space-y-0.5">
            {folderLinks.map(({ folder, label, icon: Icon }) => {
              const active = currentFolder === folder;
              return (
                <button
                  key={folder}
                  onClick={() => {
                    onClearSearch();
                    setDraftQuery("");
                    navigate(folder === "inbox" ? "/" : `/?folder=${folder}`);
                  }}
                  className={`w-full flex items-center justify-between px-3.5 py-2 rounded-full text-sm transition-colors ${
                    active
                      ? "bg-[#E0E7FF] text-indigo-900 font-semibold"
                      : "text-slate-700 hover:bg-slate-200/60 font-medium"
                  }`}
                >
                  <span className="flex items-center gap-3">
                    <Icon className="h-4 w-4" />
                    {label}
                  </span>
                  {folder === "inbox" && unreadInboxCount > 0 && (
                    <span className="text-xs font-semibold text-indigo-700">
                      {unreadInboxCount}
                    </span>
                  )}
                </button>
              );
            })}

            <NavLink
              to="/drafts"
              className={({ isActive }) =>
                `flex items-center justify-between px-3.5 py-2 rounded-full text-sm transition-colors ${
                  isActive
                    ? "bg-[#E0E7FF] text-indigo-900 font-semibold"
                    : "text-slate-700 hover:bg-slate-200/60 font-medium"
                }`
              }
            >
              <span className="flex items-center gap-3">
                <FileEdit className="h-4 w-4" />
                Drafts
              </span>
              {pendingApprovals > 0 && (
                <span className="px-1.5 py-0.5 rounded-full text-[11px] font-semibold bg-amber-100 text-amber-800">
                  {pendingApprovals}
                </span>
              )}
            </NavLink>
          </nav>

          <div className="border-t border-slate-200 pt-3 space-y-0.5">
            <p className="px-3.5 pb-1 text-[11px] font-semibold uppercase tracking-wider text-slate-400">
              Agentic Workspace
            </p>
            <NavLink
              to="/insights"
              className={({ isActive }) =>
                `flex items-center gap-3 px-3.5 py-2 rounded-full text-sm transition-colors ${
                  isActive
                    ? "bg-[#E0E7FF] text-indigo-900 font-semibold"
                    : "text-slate-700 hover:bg-slate-200/60 font-medium"
                }`
              }
            >
              <BarChart3 className="h-4 w-4" />
              AI Insights
            </NavLink>
            <NavLink
              to="/digest"
              className={({ isActive }) =>
                `flex items-center gap-3 px-3.5 py-2 rounded-full text-sm transition-colors ${
                  isActive
                    ? "bg-[#E0E7FF] text-indigo-900 font-semibold"
                    : "text-slate-700 hover:bg-slate-200/60 font-medium"
                }`
              }
            >
              <Newspaper className="h-4 w-4" />
              Mail Digest
            </NavLink>
            <NavLink
              to="/assistant"
              className={({ isActive }) =>
                `flex items-center gap-3 px-3.5 py-2 rounded-full text-sm transition-colors ${
                  isActive
                    ? "bg-[#E0E7FF] text-indigo-900 font-semibold"
                    : "text-slate-700 hover:bg-slate-200/60 font-medium"
                }`
              }
            >
              <Bot className="h-4 w-4" />
              AI Assistant
            </NavLink>
          </div>

          <div className="mt-auto px-3.5 py-2.5 rounded-xl bg-white border border-slate-200/80 text-xs space-y-1">
            <div className="flex items-center justify-between">
              <span className="text-slate-500">Gmail Status</span>
              <span
                className={`font-semibold ${
                  auth?.connected ? "text-emerald-600" : "text-amber-600"
                }`}
              >
                {auth?.connected ? "Connected" : "Offline"}
              </span>
            </div>
            {auth?.email && (
              <p className="text-[11px] text-slate-500 truncate">{auth.email}</p>
            )}
          </div>
        </aside>

        {/* Main Workspace */}
        <main className="flex-1 min-w-0 p-4 sm:p-5 overflow-auto">
          {(bannerMessage || bannerError) && (
            <div className="mb-3 space-y-2">
              {bannerMessage && (
                <div className="rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-2.5 text-xs font-medium text-emerald-800">
                  {bannerMessage}
                </div>
              )}
              {bannerError && (
                <div className="rounded-xl border border-rose-200 bg-rose-50 px-4 py-2.5 text-xs font-medium text-rose-800">
                  {bannerError}
                </div>
              )}
            </div>
          )}

          {children}
        </main>
      </div>

      <ComposeModal
        open={composeOpen}
        onClose={() => setComposeOpen(false)}
        onSent={onRefreshAll}
      />
      <SettingsModal
        open={settingsOpen}
        onClose={() => setSettingsOpen(false)}
        auth={auth}
        onDisconnect={onDisconnect}
      />
      <FloatingAssistant
        activeEmailId={activeEmailId}
        onDraftGenerated={onRefreshAll}
      />
    </div>
  );
}
