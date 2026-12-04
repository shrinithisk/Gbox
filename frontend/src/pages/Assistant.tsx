import { useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { Bot, Send, Sparkles, Trash2 } from "lucide-react";
import { ChatMessageItem, api } from "../api/client";

interface AssistantProps {
  onDraftGenerated: () => Promise<void>;
}

const EXAMPLE_PROMPTS = [
  "Summarise my emails from today.",
  "Which emails require an immediate response?",
  "What are my most important unread emails?",
  "Did anyone ask me to complete a task?",
  "Find all emails related to my upcoming interviews.",
  "Find the email from my professor about the assignment and draft a reply asking for an extension.",
];

export function Assistant({ onDraftGenerated }: AssistantProps) {
  const navigate = useNavigate();
  const [messages, setMessages] = useState<ChatMessageItem[]>([]);
  const [input, setInput] = useState("");
  const [sending, setSending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const bottomRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    api
      .chatHistory("default")
      .then(setMessages)
      .catch(() => {});
  }, []);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages]);

  const sendMessage = async (text: string) => {
    const clean = text.trim();
    if (!clean || sending) return;
    setInput("");
    setError(null);
    setSending(true);

    const tempUser: ChatMessageItem = {
      id: Date.now(),
      session_id: "default",
      role: "user",
      content: clean,
      referenced_emails: [],
      generated_draft: null,
      agent_trace: null,
      created_at: new Date().toISOString(),
    };
    setMessages((prev) => [...prev, tempUser]);

    try {
      const reply = await api.chat({
        message: clean,
        session_id: "default",
      });
      setMessages((prev) => [...prev, reply]);
      if (reply.generated_draft) {
        await onDraftGenerated();
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Assistant failed");
    } finally {
      setSending(false);
    }
  };

  return (
    <div className="max-w-5xl mx-auto bg-white rounded-2xl border border-slate-200 shadow-sm flex flex-col h-[calc(100vh-7rem)] overflow-hidden">
      <div className="px-6 py-4 border-b border-slate-200 flex items-center justify-between bg-gradient-to-r from-indigo-50/70 via-white to-sky-50/70">
        <div className="flex items-center gap-3">
          <div className="h-9 w-9 rounded-xl bg-indigo-600 text-white flex items-center justify-center">
            <Bot className="h-5 w-5" />
          </div>
          <div>
            <h2 className="text-base font-bold text-slate-900">
              Gbox Full-Page AI Assistant
            </h2>
            <p className="text-xs text-slate-500">
              Orchestrator Agent coordinating Search, Summarisation, Priority,
              Task, Reply & Follow-up Agents
            </p>
          </div>
        </div>
        <button
          onClick={async () => {
            await api.clearChatHistory("default");
            setMessages([]);
          }}
          className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-slate-200 hover:bg-rose-50 hover:text-rose-700 text-xs font-medium text-slate-600"
        >
          <Trash2 className="h-3.5 w-3.5" />
          Clear Chat
        </button>
      </div>

      <div className="flex-1 overflow-y-auto p-6 space-y-4 bg-[#FAFBFD]">
        {messages.length === 0 ? (
          <div className="max-w-2xl mx-auto text-center py-10 space-y-4">
            <div className="mx-auto h-14 w-14 rounded-2xl bg-indigo-50 border border-indigo-100 flex items-center justify-center text-indigo-600">
              <Sparkles className="h-7 w-7" />
            </div>
            <div>
              <h3 className="text-lg font-semibold text-slate-900">
                Ask Gbox to manage your inbox
              </h3>
              <p className="text-sm text-slate-500 mt-1">
                Try multi-step requests—the Orchestrator plans, retrieves real
                emails, and drafts responses for your review.
              </p>
            </div>
            <div className="flex flex-wrap justify-center gap-2 pt-2">
              {EXAMPLE_PROMPTS.map((p) => (
                <button
                  key={p}
                  onClick={() => sendMessage(p)}
                  className="text-xs px-3 py-2 rounded-xl bg-white border border-slate-200 hover:border-indigo-300 hover:bg-indigo-50/50 text-slate-700 text-left"
                >
                  {p}
                </button>
              ))}
            </div>
          </div>
        ) : (
          messages.map((m) => (
            <div
              key={m.id}
              className={`flex flex-col ${
                m.role === "user" ? "items-end" : "items-start"
              }`}
            >
              <div
                className={`max-w-2xl rounded-2xl px-4 py-3 text-sm leading-relaxed whitespace-pre-wrap ${
                  m.role === "user"
                    ? "bg-indigo-600 text-white rounded-br-sm"
                    : "bg-white border border-slate-200 text-slate-800 rounded-bl-sm shadow-sm"
                }`}
              >
                {m.content}
              </div>

              {m.agent_trace && (
                <div className="mt-2 max-w-2xl rounded-xl bg-white border border-slate-200 p-3 text-xs space-y-1.5">
                  <div className="flex flex-wrap gap-1.5">
                    {m.agent_trace.agents_used?.map((ag) => (
                      <span
                        key={ag}
                        className="px-2 py-0.5 rounded-full bg-indigo-50 text-indigo-700 font-semibold border border-indigo-100"
                      >
                        {ag}
                      </span>
                    ))}
                  </div>
                  {m.agent_trace.execution_plan &&
                    m.agent_trace.execution_plan.length > 0 && (
                      <p className="text-slate-500">
                        Plan: {m.agent_trace.execution_plan.join(" → ")}
                      </p>
                    )}
                </div>
              )}

              {m.referenced_emails && m.referenced_emails.length > 0 && (
                <div className="flex flex-wrap gap-1.5 mt-2 max-w-2xl">
                  {m.referenced_emails.map((em) => (
                    <button
                      key={em.id}
                      onClick={() => navigate(`/email/${em.id}`)}
                      className="text-xs px-3 py-1 rounded-full bg-white border border-slate-200 hover:border-indigo-300 text-slate-700"
                    >
                      {em.subject}
                    </button>
                  ))}
                </div>
              )}

              {m.generated_draft && (
                <div className="mt-2 max-w-2xl w-full rounded-xl border border-amber-200 bg-amber-50/70 p-3.5 text-xs space-y-2">
                  <div className="flex items-center justify-between">
                    <span className="font-semibold text-amber-900">
                      Draft Reply Prepared for Confirmation
                    </span>
                    <button
                      onClick={() => navigate("/drafts")}
                      className="text-indigo-600 hover:underline font-semibold"
                    >
                      Review & Send in Drafts →
                    </button>
                  </div>
                  <p className="text-slate-700 whitespace-pre-wrap">
                    {m.generated_draft.body}
                  </p>
                </div>
              )}
            </div>
          ))
        )}

        {sending && (
          <div className="text-xs text-slate-500 flex items-center gap-2">
            <Sparkles className="h-4 w-4 animate-spin text-indigo-600" />
            Orchestrator Agent executing workflow...
          </div>
        )}
        {error && (
          <div className="rounded-xl bg-rose-50 border border-rose-200 px-4 py-2 text-xs text-rose-700">
            {error}
          </div>
        )}
        <div ref={bottomRef} />
      </div>

      <form
        onSubmit={(e) => {
          e.preventDefault();
          sendMessage(input);
        }}
        className="p-4 bg-white border-t border-slate-200 flex items-center gap-3"
      >
        <input
          type="text"
          value={input}
          onChange={(e) => setInput(e.target.value)}
          placeholder="Ask Gbox to search, summarize, brief, or draft an email..."
          className="flex-1 px-4 py-2.5 rounded-full bg-slate-100 text-sm text-slate-900 placeholder-slate-500 focus:outline-none focus:ring-2 focus:ring-indigo-500/30"
        />
        <button
          type="submit"
          disabled={sending || !input.trim()}
          className="inline-flex items-center gap-1.5 px-5 py-2.5 rounded-full bg-indigo-600 hover:bg-indigo-700 disabled:opacity-40 text-white text-sm font-medium"
        >
          <Send className="h-4 w-4" />
          Send
        </button>
      </form>
    </div>
  );
}
