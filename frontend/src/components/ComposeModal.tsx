import { useState } from "react";
import { Send, X } from "lucide-react";
import { api } from "../api/client";

interface ComposeModalProps {
  open: boolean;
  onClose: () => void;
  onSent: () => Promise<void>;
}

export function ComposeModal({ open, onClose, onSent }: ComposeModalProps) {
  const [toEmail, setToEmail] = useState("");
  const [subject, setSubject] = useState("");
  const [body, setBody] = useState("");
  const [confirming, setConfirming] = useState(false);
  const [sending, setSending] = useState(false);
  const [error, setError] = useState<string | null>(null);

  if (!open) return null;

  const handleSend = async () => {
    if (!toEmail.trim() || !subject.trim() || !body.trim()) {
      setError("Recipient, subject, and message body are required.");
      return;
    }
    setSending(true);
    setError(null);
    try {
      await api.composeEmail({
        to_email: toEmail.trim(),
        subject: subject.trim(),
        body,
        confirmed: true,
      });
      setToEmail("");
      setSubject("");
      setBody("");
      setConfirming(false);
      await onSent();
      onClose();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to send email");
    } finally {
      setSending(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-end sm:items-center justify-center bg-slate-900/35 backdrop-blur-[1px] p-4">
      <div className="w-full max-w-2xl rounded-2xl bg-white shadow-2xl border border-slate-200 overflow-hidden">
        <div className="flex items-center justify-between px-5 py-3.5 bg-slate-50 border-b border-slate-200">
          <h3 className="text-sm font-semibold text-slate-900">New Message</h3>
          <button
            onClick={onClose}
            className="p-1 rounded-lg text-slate-500 hover:bg-slate-200/70"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="p-5 space-y-3">
          {error && (
            <div className="rounded-lg bg-rose-50 border border-rose-200 px-3 py-2 text-xs text-rose-700">
              {error}
            </div>
          )}

          <input
            type="email"
            value={toEmail}
            onChange={(e) => setToEmail(e.target.value)}
            placeholder="To (e.g. professor@university.edu)"
            className="w-full px-3 py-2 text-sm border-b border-slate-200 focus:outline-none focus:border-indigo-500"
          />
          <input
            type="text"
            value={subject}
            onChange={(e) => setSubject(e.target.value)}
            placeholder="Subject"
            className="w-full px-3 py-2 text-sm border-b border-slate-200 focus:outline-none focus:border-indigo-500"
          />
          <textarea
            rows={9}
            value={body}
            onChange={(e) => setBody(e.target.value)}
            placeholder="Write your message..."
            className="w-full px-3 py-2 text-sm rounded-lg border border-slate-200 focus:outline-none focus:border-indigo-500 resize-y"
          />
        </div>

        <div className="px-5 py-3.5 bg-slate-50 border-t border-slate-200 flex items-center justify-between gap-3">
          {confirming ? (
            <div className="flex items-center justify-between w-full gap-3">
              <span className="text-xs font-medium text-amber-700">
                Confirm sending email to <strong>{toEmail || "recipient"}</strong>?
              </span>
              <div className="flex items-center gap-2">
                <button
                  onClick={() => setConfirming(false)}
                  disabled={sending}
                  className="px-3 py-1.5 rounded-lg border border-slate-300 text-xs font-medium text-slate-700 hover:bg-slate-100"
                >
                  Back
                </button>
                <button
                  onClick={handleSend}
                  disabled={sending}
                  className="inline-flex items-center gap-1.5 px-4 py-1.5 rounded-lg bg-indigo-600 hover:bg-indigo-700 text-white text-xs font-semibold disabled:opacity-50"
                >
                  <Send className="h-3.5 w-3.5" />
                  {sending ? "Sending..." : "Confirm & Send"}
                </button>
              </div>
            </div>
          ) : (
            <>
              <span className="text-xs text-slate-500">
                Explicit confirmation required before sending.
              </span>
              <button
                onClick={() => setConfirming(true)}
                className="inline-flex items-center gap-2 px-5 py-2 rounded-full bg-indigo-600 hover:bg-indigo-700 text-white text-sm font-medium shadow-sm"
              >
                <Send className="h-4 w-4" />
                Send
              </button>
            </>
          )}
        </div>
      </div>
    </div>
  );
}
