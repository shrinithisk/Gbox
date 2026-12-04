const API_BASE =
  import.meta.env.VITE_API_URL?.replace(/\/$/, "") || "http://127.0.0.1:8000";

export type ReplyTone =
  | "professional"
  | "formal"
  | "friendly"
  | "concise"
  | "apologetic";

export interface HealthResponse {
  status: string;
  service: string;
}

export interface AuthStatus {
  connected: boolean;
  email: string | null;
  connection_status: string;
  scopes: string[];
  has_write_scopes: boolean;
  last_synced_at: string | null;
}

export interface AttachmentMeta {
  filename: string;
  mime_type: string;
  size_bytes: number;
}

export interface StructuredEmailSummary {
  overview: string;
  important_points: string[];
  dates_and_deadlines: string[];
  action_items: string[];
  questions_to_answer: string[];
  attachments_mentioned: string[];
}

export interface EmailAnalysis {
  id: number;
  email_id: number;
  category: string;
  priority: string;
  intent: string;
  requires_response: boolean;
  requires_action: boolean;
  extracted_info: {
    deadlines?: string[];
    requests?: string[];
    commitments?: string[];
    key_people_or_orgs?: string[];
    reasoning?: string;
    structured_summary?: StructuredEmailSummary;
    action_plan?: {
      priority: string;
      requires_response: boolean;
      next_workflow: string;
      recommended_labels?: string[];
      followup_reason?: string | null;
      decision_summary?: string;
    };
  };
  summary: string;
  created_at: string;
}

export interface EmailSummary {
  id: number;
  gmail_message_id: string;
  gmail_thread_id: string;
  sender: string;
  recipients: string[];
  subject: string;
  snippet: string;
  received_at: string | null;
  gmail_labels: string[];
  attachments: AttachmentMeta[];
  is_unread: boolean;
  is_starred: boolean;
  is_archived: boolean;
  is_trashed: boolean;
  folder: string;
  processing_status: string;
  analysis?: EmailAnalysis | null;
}

export interface EmailDetail extends EmailSummary {
  clean_body: string;
  html_body?: string | null;
  created_at: string;
}

export interface EmailListResponse {
  total: number;
  items: EmailSummary[];
}

export interface EmailSyncResponse {
  fetched: number;
  inserted: number;
  skipped: number;
  last_synced_at: string;
}

export interface ThreadResponse {
  gmail_thread_id: string;
  messages: EmailDetail[];
}

export interface SearchMatchItem {
  email: EmailSummary;
  relevance_score: number;
  match_reason: string;
}

export interface AISearchResponse {
  query: string;
  mode: "keyword" | "ai";
  interpretation: string;
  total: number;
  matches: SearchMatchItem[];
}

export interface TaskItem {
  id: number;
  email_id: number;
  title: string;
  description: string;
  deadline: string | null;
  priority: string;
  status: string;
  created_at: string;
  updated_at: string;
}

export interface AgentLogItem {
  id: number;
  graph_thread_id: string;
  email_id: number | null;
  agent_name: string;
  decision: string;
  tool_called: string | null;
  tool_input: Record<string, unknown> | null;
  result: string;
  created_at: string;
}

export interface ApprovalDraft {
  id: number;
  email_id: number;
  graph_thread_id: string;
  recipient: string;
  subject: string;
  body: string;
  proposed_action: string;
  proposed_labels: string[];
  approval_status: string;
  execution_status: string;
  gmail_draft_id: string | null;
  sent_message_id: string | null;
  error_message: string | null;
  created_at: string;
  updated_at: string;
  email_subject: string | null;
  email_sender: string | null;
  email_snippet: string | null;
}

export interface ApprovalDecisionResponse {
  draft: ApprovalDraft;
  processing_status: string;
  execution_result: Record<string, unknown>;
}

export interface FollowUpItem {
  id: number;
  email_id: number;
  gmail_thread_id: string;
  due_at: string;
  reason: string;
  status: string;
  created_at: string;
  updated_at: string;
  email_subject: string | null;
  email_sender: string | null;
}

export interface FollowUpCheckResponse {
  checked: number;
  overdue_count: number;
  resolved_count: number;
}

export interface WorkflowRunResponse {
  graph_thread_id: string;
  email_id: number;
  processing_status: string;
  next_workflow: string;
  awaiting_approval: boolean;
  analysis: EmailAnalysis;
  tasks_created: TaskItem[];
  draft: ApprovalDraft | null;
  logs: AgentLogItem[];
}

export interface BatchAnalyzeResponse {
  processed: number;
  results: WorkflowRunResponse[];
}

export interface DashboardSummary {
  total_emails: number;
  unread_emails: number;
  analyzed_emails: number;
  pending_analysis_emails: number;
  urgent_emails: number;
  high_priority_emails: number;
  pending_tasks: number;
  pending_approvals: number;
  overdue_followups: number;
  category_breakdown: Record<string, number>;
  priority_breakdown: Record<string, number>;
}

export interface DailyBriefingResponse {
  generated_at: string;
  stats: Record<string, number>;
  briefing: {
    headline: string;
    executive_summary: string;
    urgent_highlights: string[];
    upcoming_deadlines: string[];
    reply_recommendations: string[];
    meetings_and_events: string[];
  };
}

export interface OneLinerDigestItem {
  email_id: number;
  sender: string;
  subject: string;
  received_at: string | null;
  is_unread: boolean;
  category: string | null;
  priority: string;
  one_liner: string;
  cached: boolean;
}

export interface OneLinerDigestResponse {
  mode: "date" | "latest";
  target_date: string | null;
  fallback_to_latest: boolean;
  total: number;
  items: OneLinerDigestItem[];
}

export interface ChatMessageItem {
  id: number;
  session_id: string;
  role: "user" | "assistant" | string;
  content: string;
  referenced_emails: EmailSummary[];
  generated_draft: ApprovalDraft | null;
  agent_trace: {
    graph_thread_id?: string;
    understood_intent?: string;
    primary_action?: string;
    agents_used?: string[];
    execution_plan?: string[];
  } | null;
  created_at: string;
}

export interface UserSettings {
  email: string | null;
  name: string;
  vip_senders: string[];
  default_reply_tone: ReplyTone;
  signature: string;
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, {
    headers: {
      "Content-Type": "application/json",
      ...(init?.headers || {}),
    },
    ...init,
  });

  if (!res.ok) {
    let detail = `Request failed (${res.status})`;
    try {
      const err = await res.json();
      if (err?.detail) detail = String(err.detail);
    } catch {
      // ignore non-JSON errors
    }
    throw new Error(detail);
  }
  return res.json() as Promise<T>;
}

export const api = {
  baseUrl: API_BASE,
  health: () => request<HealthResponse>("/health"),
  authStatus: () => request<AuthStatus>("/auth/status"),
  googleLoginUrl: () =>
    `${API_BASE}/auth/google/login?redirect=true&next=frontend`,
  disconnectGmail: () =>
    request<{ disconnected: boolean; message: string }>(
      "/auth/google/disconnect",
      { method: "POST" }
    ),
  syncEmails: (query = "in:inbox OR in:sent", maxResults = 25) =>
    request<EmailSyncResponse>("/emails/sync", {
      method: "POST",
      body: JSON.stringify({ query, max_results: maxResults }),
    }),
  listEmails: (params?: {
    limit?: number;
    offset?: number;
    folder?: string;
    search?: string;
    unread_only?: boolean;
    category?: string;
    priority?: string;
  }) => {
    const qs = new URLSearchParams();
    if (params?.limit) qs.set("limit", String(params.limit));
    if (params?.offset) qs.set("offset", String(params.offset));
    if (params?.folder) qs.set("folder", params.folder);
    if (params?.search) qs.set("search", params.search);
    if (params?.unread_only) qs.set("unread_only", "true");
    if (params?.category) qs.set("category", params.category);
    if (params?.priority) qs.set("priority", params.priority);
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    return request<EmailListResponse>(`/emails${suffix}`);
  },
  aiSearch: (q: string, mode: "ai" | "keyword" = "ai") =>
    request<AISearchResponse>(
      `/emails/ai-search?q=${encodeURIComponent(q)}&mode=${mode}`
    ),
  getEmail: (emailId: number) => request<EmailDetail>(`/emails/${emailId}`),
  getThread: (threadId: string, refresh = false) =>
    request<ThreadResponse>(
      `/emails/thread/${encodeURIComponent(threadId)}?refresh=${refresh}`
    ),
  patchEmailState: (
    emailId: number,
    payload: {
      is_unread?: boolean;
      is_starred?: boolean;
      is_archived?: boolean;
      is_trashed?: boolean;
    }
  ) =>
    request<EmailDetail>(`/emails/${emailId}/state`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),
  composeEmail: (payload: {
    to_email: string;
    subject: string;
    body: string;
    thread_id?: string;
    confirmed: boolean;
  }) =>
    request<{ sent: boolean; gmail_message_id: string; email: EmailSummary }>(
      "/emails/compose",
      {
        method: "POST",
        body: JSON.stringify(payload),
      }
    ),
  summarizeEmail: (emailId: number, force = false) =>
    request<{ email_id: number; summary: StructuredEmailSummary; cached: boolean }>(
      `/emails/${emailId}/summarize?force=${force}`,
      { method: "POST" }
    ),
  generateAiReply: (
    emailId: number,
    payload: { tone: ReplyTone; instructions?: string; draft_id?: number }
  ) =>
    request<{ draft: ApprovalDraft; sender_intent: string; tone: ReplyTone }>(
      `/emails/${emailId}/ai-reply`,
      {
        method: "POST",
        body: JSON.stringify(payload),
      }
    ),
  dashboardSummary: () => request<DashboardSummary>("/dashboard/summary"),
  dailyBriefing: () => request<DailyBriefingResponse>("/briefing/daily"),
  oneLinerDigest: (params: {
    target_date?: string;
    mode?: "date" | "latest";
    limit?: number;
    force?: boolean;
  }) => {
    const qs = new URLSearchParams();
    if (params.target_date) qs.set("target_date", params.target_date);
    if (params.mode) qs.set("mode", params.mode);
    if (params.limit) qs.set("limit", String(params.limit));
    if (params.force) qs.set("force", "true");
    qs.set("tz_offset_minutes", String(new Date().getTimezoneOffset()));
    return request<OneLinerDigestResponse>(`/digest/one-liners?${qs.toString()}`);
  },
  analyzeEmail: (emailId: number) =>
    request<WorkflowRunResponse>(`/workflows/run/${emailId}`, {
      method: "POST",
    }),
  analyzePending: (limit = 5) =>
    request<BatchAnalyzeResponse>(`/workflows/analyze-pending?limit=${limit}`, {
      method: "POST",
    }),
  listAgentLogs: (params?: { email_id?: number; agent_name?: string; limit?: number }) => {
    const qs = new URLSearchParams();
    if (params?.email_id !== undefined) qs.set("email_id", String(params.email_id));
    if (params?.agent_name) qs.set("agent_name", params.agent_name);
    if (params?.limit) qs.set("limit", String(params.limit));
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    return request<AgentLogItem[]>(`/agent-logs${suffix}`);
  },
  listTasks: (params?: { status?: string; priority?: string }) => {
    const qs = new URLSearchParams();
    if (params?.status) qs.set("status", params.status);
    if (params?.priority) qs.set("priority", params.priority);
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    return request<TaskItem[]>(`/tasks${suffix}`);
  },
  updateTask: (
    taskId: number,
    payload: { status?: string; priority?: string }
  ) =>
    request<TaskItem>(`/tasks/${taskId}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),
  listPendingApprovals: () => request<ApprovalDraft[]>("/approvals/pending"),
  listAllApprovals: () => request<ApprovalDraft[]>("/approvals"),
  decideApproval: (
    draftId: number,
    payload: {
      action: "approve" | "reject" | "revise";
      edited_body?: string;
      proposed_labels?: string[];
      archive?: boolean;
      feedback?: string;
    }
  ) =>
    request<ApprovalDecisionResponse>(`/approvals/${draftId}/decide`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  retryApproval: (draftId: number) =>
    request<ApprovalDecisionResponse>(`/approvals/${draftId}/retry`, {
      method: "POST",
    }),
  listFollowups: () => request<FollowUpItem[]>("/followups"),
  checkFollowups: () =>
    request<FollowUpCheckResponse>("/followups/check", { method: "POST" }),
  updateFollowup: (followupId: number, status: string) =>
    request<FollowUpItem>(`/followups/${followupId}`, {
      method: "PATCH",
      body: JSON.stringify({ status }),
    }),
  chat: (payload: {
    message: string;
    session_id?: string;
    active_email_id?: number | null;
  }) =>
    request<ChatMessageItem>("/chat", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  chatHistory: (sessionId = "default") =>
    request<ChatMessageItem[]>(
      `/chat/history?session_id=${encodeURIComponent(sessionId)}`
    ),
  clearChatHistory: (sessionId = "default") =>
    request<{ cleared: boolean }>(
      `/chat/history?session_id=${encodeURIComponent(sessionId)}`,
      { method: "DELETE" }
    ),
  getSettings: () => request<UserSettings>("/settings"),
  updateSettings: (payload: Partial<UserSettings>) =>
    request<UserSettings>("/settings", {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),
};
