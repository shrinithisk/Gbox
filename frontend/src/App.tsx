import { useCallback, useEffect, useState } from "react";
import { BrowserRouter, Route, Routes } from "react-router-dom";
import {
  AISearchResponse,
  AuthStatus,
  DashboardSummary,
  EmailSummary,
  api,
} from "./api/client";
import { Layout } from "./components/Layout";
import { AIInsights } from "./pages/AIInsights";
import { ApprovalCentre } from "./pages/ApprovalCentre";
import { Assistant } from "./pages/Assistant";
import { EmailDetailPage } from "./pages/EmailDetailPage";
import { GboxInbox } from "./pages/GboxInbox";
import { OneLinerDigest } from "./pages/OneLinerDigest";

function AppShell() {
  const [auth, setAuth] = useState<AuthStatus | null>(null);
  const [summary, setSummary] = useState<DashboardSummary | null>(null);
  const [emails, setEmails] = useState<EmailSummary[]>([]);
  const [activeFolder, setActiveFolder] = useState("inbox");
  const [loadingEmails, setLoadingEmails] = useState(true);
  const [syncing, setSyncing] = useState(false);

  const [searchQuery, setSearchQuery] = useState("");
  const [searchResult, setSearchResult] = useState<AISearchResponse | null>(
    null
  );
  const [searchLoading, setSearchLoading] = useState(false);

  const [activeEmailId, setActiveEmailId] = useState<number | null>(null);
  const [bannerMessage, setBannerMessage] = useState<string | null>(null);
  const [bannerError, setBannerError] = useState<string | null>(null);

  const loadEmails = useCallback(async (folder = activeFolder) => {
    setLoadingEmails(true);
    try {
      const res = await api.listEmails({ limit: 50, folder });
      setEmails(res.items);
    } catch (err) {
      setBannerError(
        err instanceof Error ? err.message : "Failed to load emails"
      );
    } finally {
      setLoadingEmails(false);
    }
  }, [activeFolder]);

  const loadStatusAndSummary = useCallback(async () => {
    try {
      const [status, dash] = await Promise.all([
        api.authStatus(),
        api.dashboardSummary(),
      ]);
      setAuth(status);
      setSummary(dash);
    } catch {
      // ignore initial offline error
    }
  }, []);

  const refreshAll = useCallback(async () => {
    await Promise.all([loadStatusAndSummary(), loadEmails(activeFolder)]);
  }, [loadStatusAndSummary, loadEmails, activeFolder]);

  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    if (params.get("gmail") === "connected") {
      setBannerMessage(
        "Gmail connected successfully. Click Sync to fetch your latest Inbox & Sent messages."
      );
      window.history.replaceState({}, "", window.location.pathname);
    }
    refreshAll();
  }, [refreshAll]);

  const handleFolderChange = useCallback(
    async (folder: string) => {
      setActiveFolder(folder);
      await loadEmails(folder);
    },
    [loadEmails]
  );

  const handleSync = async () => {
    setSyncing(true);
    setBannerError(null);
    setBannerMessage(null);
    try {
      const res = await api.syncEmails("in:inbox OR in:sent", 30);
      setBannerMessage(
        `Synced ${res.fetched} email(s): ${res.inserted} new, ${res.skipped} updated.`
      );
      await refreshAll();
    } catch (err) {
      setBannerError(err instanceof Error ? err.message : "Sync failed");
    } finally {
      setSyncing(false);
    }
  };

  const handleDisconnect = async () => {
    setBannerError(null);
    setBannerMessage(null);
    const res = await api.disconnectGmail();
    setBannerMessage(res.message);
    await loadStatusAndSummary();
  };

  const handleSearchSubmit = async (q: string) => {
    setSearchQuery(q);
    setSearchLoading(true);
    setBannerError(null);
    try {
      const res = await api.aiSearch(q, "keyword");
      setSearchResult(res);
    } catch (err) {
      setBannerError(err instanceof Error ? err.message : "Search failed");
    } finally {
      setSearchLoading(false);
    }
  };

  const handleClearSearch = () => {
    setSearchQuery("");
    setSearchResult(null);
  };

  return (
    <Layout
      auth={auth}
      pendingApprovals={summary?.pending_approvals ?? 0}
      unreadInboxCount={summary?.unread_emails ?? 0}
      syncing={syncing}
      onSync={handleSync}
      onDisconnect={handleDisconnect}
      onSearchSubmit={handleSearchSubmit}
      onClearSearch={handleClearSearch}
      searchQuery={searchQuery}
      activeEmailId={activeEmailId}
      onRefreshAll={refreshAll}
      bannerMessage={bannerMessage}
      bannerError={bannerError}
    >
      <Routes>
        <Route
          path="/"
          element={
            <GboxInbox
              emails={emails}
              loading={loadingEmails}
              searchResult={searchResult}
              searchLoading={searchLoading}
              onClearSearch={handleClearSearch}
              onFolderChange={handleFolderChange}
              onRefreshAll={refreshAll}
            />
          }
        />
        <Route
          path="/email/:emailId"
          element={
            <EmailDetailPage
              onActiveEmailChange={setActiveEmailId}
              onRefreshAll={refreshAll}
            />
          }
        />
        <Route path="/insights" element={<AIInsights />} />
        <Route path="/digest" element={<OneLinerDigest />} />
        <Route
          path="/drafts"
          element={<ApprovalCentre onApprovalChange={refreshAll} />}
        />
        <Route
          path="/assistant"
          element={<Assistant onDraftGenerated={refreshAll} />}
        />
      </Routes>
    </Layout>
  );
}

export default function App() {
  return (
    <BrowserRouter>
      <AppShell />
    </BrowserRouter>
  );
}
