import { useEffect, useState } from "react";
import { Save, Settings, Unplug, X } from "lucide-react";
import { AuthStatus, ReplyTone, api } from "../api/client";

interface SettingsModalProps {
  open: boolean;
  onClose: () => void;
  auth: AuthStatus | null;
  onDisconnect: () => Promise<void>;
}

export function SettingsModal({
  open,
  onClose,
  auth,
  onDisconnect,
}: SettingsModalProps) {
  const [vipInput, setVipInput] = useState("");
  const [tone, setTone] = useState<ReplyTone>("professional");
  const [signature, setSignature] = useState("");
  const [saving, setSaving] = useState(false);
  const [savedMsg, setSavedMsg] = useState<string | null>(null);

  useEffect(() => {
    if (!open) return;
    setSavedMsg(null);
    api
      .getSettings()
      .then((s) => {
        setVipInput(s.vip_senders.join(", "));
        setTone(s.default_reply_tone);
        setSignature(s.signature);
      })
      .catch(() => {});
  }, [open]);

  if (!open) return null;

  const handleSave = async () => {
    setSaving(true);
    setSavedMsg(null);
    try {
      await api.updateSettings({
        vip_senders: vipInput
          .split(",")
          .map((s) => s.trim())
          .filter(Boolean),
        default_reply_tone: tone,
        signature,
      });
      setSavedMsg("Preferences saved.");
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/35 backdrop-blur-[1px] p-4">
      <div className="w-full max-w-lg rounded-2xl bg-white shadow-2xl border border-slate-200 overflow-hidden">
        <div className="flex items-center justify-between px-5 py-4 bg-slate-50 border-b border-slate-200">
          <div className="flex items-center gap-2">
            <Settings className="h-4 w-4 text-indigo-600" />
            <h3 className="text-sm font-semibold text-slate-900">
              Gbox Settings & Preferences
            </h3>
          </div>
          <button
            onClick={onClose}
            className="p-1 rounded-lg text-slate-500 hover:bg-slate-200/70"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="p-5 space-y-4 text-sm">
          {savedMsg && (
            <div className="rounded-lg bg-emerald-50 border border-emerald-200 px-3 py-2 text-xs text-emerald-700">
              {savedMsg}
            </div>
          )}

          <div className="rounded-xl border border-slate-200 bg-slate-50 p-3.5 space-y-2">
            <div className="flex items-center justify-between">
              <span className="text-xs font-medium text-slate-600">
                Gmail Account
              </span>
              <span
                className={`text-xs font-semibold ${
                  auth?.connected ? "text-emerald-600" : "text-amber-600"
                }`}
              >
                {auth?.connected ? auth.email : "Not connected"}
              </span>
            </div>
            <div className="flex flex-wrap gap-2 pt-1">
              <a
                href={api.googleLoginUrl()}
                className="px-3 py-1.5 rounded-lg bg-indigo-600 hover:bg-indigo-700 text-white text-xs font-medium"
              >
                {auth?.connected
                  ? auth.has_write_scopes
                    ? "Reconnect Gmail"
                    : "Grant Send & Label Access"
                  : "Connect Gmail"}
              </a>
              {auth?.connected && (
                <button
                  onClick={onDisconnect}
                  className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg border border-slate-300 hover:bg-rose-50 hover:text-rose-700 text-xs font-medium text-slate-700"
                >
                  <Unplug className="h-3.5 w-3.5" />
                  Disconnect
                </button>
              )}
            </div>
          </div>

          <div>
            <label className="block text-xs font-medium text-slate-700 mb-1">
              VIP Senders (boosts priority automatically, comma-separated)
            </label>
            <input
              type="text"
              value={vipInput}
              onChange={(e) => setVipInput(e.target.value)}
              placeholder="e.g. advisor@uni.edu, recruiter@company.com"
              className="w-full px-3 py-2 rounded-lg border border-slate-200 text-sm focus:outline-none focus:border-indigo-500"
            />
          </div>

          <div>
            <label className="block text-xs font-medium text-slate-700 mb-1">
              Default AI Reply Tone
            </label>
            <select
              value={tone}
              onChange={(e) => setTone(e.target.value as ReplyTone)}
              className="w-full px-3 py-2 rounded-lg border border-slate-200 text-sm bg-white"
            >
              <option value="professional">Professional</option>
              <option value="formal">Formal</option>
              <option value="friendly">Friendly</option>
              <option value="concise">Short & Concise</option>
              <option value="apologetic">Apologetic</option>
            </select>
          </div>

          <div>
            <label className="block text-xs font-medium text-slate-700 mb-1">
              Default Signature
            </label>
            <input
              type="text"
              value={signature}
              onChange={(e) => setSignature(e.target.value)}
              placeholder="e.g. Best regards, Shrinithi"
              className="w-full px-3 py-2 rounded-lg border border-slate-200 text-sm focus:outline-none focus:border-indigo-500"
            />
          </div>
        </div>

        <div className="px-5 py-3.5 bg-slate-50 border-t border-slate-200 flex justify-end gap-2">
          <button
            onClick={onClose}
            className="px-4 py-1.5 rounded-lg border border-slate-300 text-xs font-medium text-slate-700 hover:bg-slate-100"
          >
            Close
          </button>
          <button
            onClick={handleSave}
            disabled={saving}
            className="inline-flex items-center gap-1.5 px-4 py-1.5 rounded-lg bg-indigo-600 hover:bg-indigo-700 text-white text-xs font-semibold"
          >
            <Save className="h-3.5 w-3.5" />
            {saving ? "Saving..." : "Save Settings"}
          </button>
        </div>
      </div>
    </div>
  );
}
