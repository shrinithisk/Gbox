import { useMemo, useRef, useState } from "react";
import { ChevronDown, ChevronRight, ExternalLink } from "lucide-react";

interface EmailBodyRendererProps {
  body: string;
  htmlBody?: string | null;
}

const URL_REGEX = /(https?:\/\/[^\s<>"')\]]+)/g;

function formatUrlLabel(rawUrl: string): string {
  try {
    const parsed = new URL(rawUrl);
    const host = parsed.hostname.replace(/^www\./, "");
    const path = parsed.pathname && parsed.pathname !== "/" ? parsed.pathname : "";
    const shortPath = path.length > 22 ? `${path.slice(0, 22)}…` : path;
    return `${host}${shortPath}`;
  } catch {
    return rawUrl.length > 42 ? `${rawUrl.slice(0, 42)}…` : rawUrl;
  }
}

function renderLineWithLinks(line: string) {
  const parts = line.split(URL_REGEX);
  return parts.map((part, idx) => {
    if (part.startsWith("http://") || part.startsWith("https://")) {
      return (
        <a
          key={idx}
          href={part}
          target="_blank"
          rel="noopener noreferrer"
          title={part}
          className="inline-flex items-center gap-1 mx-0.5 px-2 py-0.5 rounded-md bg-indigo-50 hover:bg-indigo-100 text-indigo-700 border border-indigo-200/80 text-xs font-medium break-all align-baseline transition-colors"
        >
          <span>{formatUrlLabel(part)}</span>
          <ExternalLink className="h-3 w-3 shrink-0" />
        </a>
      );
    }
    return <span key={idx}>{part}</span>;
  });
}

function splitMainAndQuoted(raw: string): { main: string; quoted: string } {
  const lines = raw.split(/\r?\n/);
  const quoteStartIdx = lines.findIndex(
    (l) =>
      /^On .+ wrote:\s*$/i.test(l.trim()) ||
      /^-{2,}\s*Original Message\s*-{2,}$/i.test(l.trim()) ||
      /^From:\s+.+@.+/.test(l.trim())
  );

  if (quoteStartIdx > 0) {
    return {
      main: lines.slice(0, quoteStartIdx).join("\n").trim(),
      quoted: lines.slice(quoteStartIdx).join("\n").trim(),
    };
  }
  return { main: raw.trim(), quoted: "" };
}

function buildWrappedHtmlDocument(rawHtml: string): string {
  const baseTag = '<base target="_blank" rel="noopener noreferrer" />';
  const styleTag = `
    <style>
      html, body {
        margin: 0;
        padding: 0;
        background: #ffffff;
        color: #1e293b;
        font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Inter, sans-serif;
        overflow-x: auto;
      }
      img {
        max-width: 100%;
        height: auto;
      }
      table {
        max-width: 100%;
      }
      a {
        color: #4f46e5;
      }
    </style>
  `;
  if (/<head[^>]*>/i.test(rawHtml)) {
    return rawHtml.replace(/<head[^>]*>/i, (m) => `${m}${baseTag}${styleTag}`);
  }
  return `<!doctype html><html><head>${baseTag}${styleTag}</head><body>${rawHtml}</body></html>`;
}

export function EmailBodyRenderer({ body, htmlBody }: EmailBodyRendererProps) {
  const [viewMode, setViewMode] = useState<"rich" | "plain">(
    htmlBody ? "rich" : "plain"
  );
  const [frameHeight, setFrameHeight] = useState<number>(420);
  const [showQuoted, setShowQuoted] = useState(false);
  const iframeRef = useRef<HTMLIFrameElement | null>(null);

  const srcDoc = useMemo(
    () => (htmlBody ? buildWrappedHtmlDocument(htmlBody) : ""),
    [htmlBody]
  );

  const handleIframeLoad = () => {
    const doc = iframeRef.current?.contentDocument;
    if (!doc) return;
    const height = Math.max(
      doc.documentElement?.scrollHeight || 0,
      doc.body?.scrollHeight || 0,
      240
    );
    setFrameHeight(height + 24);
  };

  if (htmlBody && viewMode === "rich") {
    return (
      <div className="space-y-2">
        <div className="flex justify-end">
          <button
            type="button"
            onClick={() => setViewMode("plain")}
            className="text-[11px] px-2.5 py-0.5 rounded-full bg-slate-100 hover:bg-slate-200 text-slate-600 font-medium"
          >
            Switch to Plain Text
          </button>
        </div>
        <iframe
          ref={iframeRef}
          title="Email content"
          srcDoc={srcDoc}
          onLoad={handleIframeLoad}
          sandbox="allow-same-origin allow-popups allow-popups-to-escape-sandbox"
          style={{ height: `${frameHeight}px` }}
          className="w-full border-0 rounded-xl bg-white"
        />
      </div>
    );
  }

  const { main, quoted } = splitMainAndQuoted(body || "");
  const paragraphs = main
    .split(/\n{2,}/)
    .map((p) => p.trim())
    .filter(Boolean);

  return (
    <div className="space-y-3.5 text-[15px] leading-relaxed text-slate-800 break-words">
      {htmlBody && (
        <div className="flex justify-end">
          <button
            type="button"
            onClick={() => setViewMode("rich")}
            className="text-[11px] px-2.5 py-0.5 rounded-full bg-indigo-50 hover:bg-indigo-100 text-indigo-700 font-medium"
          >
            Switch to Formatted Email
          </button>
        </div>
      )}

      {paragraphs.length === 0 ? (
        <p className="text-slate-400 italic text-sm">(Empty message body)</p>
      ) : (
        paragraphs.map((para, pIdx) => {
          const lines = para.split(/\r?\n/).filter((l) => l.trim() !== "");
          const isShortHeading =
            lines.length === 1 &&
            lines[0].length < 75 &&
            !lines[0].includes("http") &&
            !/[.!?]$/.test(lines[0]);

          if (isShortHeading && pIdx > 0) {
            return (
              <h4
                key={pIdx}
                className="text-[15px] font-semibold text-slate-900 pt-2"
              >
                {lines[0]}
              </h4>
            );
          }

          return (
            <div key={pIdx} className="space-y-1.5">
              {lines.map((line, lIdx) => {
                const trimmed = line.trim();
                const isQuotedLine = trimmed.startsWith(">");
                if (isQuotedLine) {
                  return (
                    <blockquote
                      key={lIdx}
                      className="pl-3 border-l-2 border-slate-300 text-slate-500 text-sm"
                    >
                      {renderLineWithLinks(trimmed.replace(/^>+\s*/, ""))}
                    </blockquote>
                  );
                }

                if (/^https?:\/\/\S+$/.test(trimmed)) {
                  return (
                    <div key={lIdx} className="py-0.5">
                      {renderLineWithLinks(trimmed)}
                    </div>
                  );
                }

                return (
                  <p key={lIdx} className="text-slate-700 break-words">
                    {renderLineWithLinks(trimmed)}
                  </p>
                );
              })}
            </div>
          );
        })
      )}

      {quoted && (
        <div className="pt-2">
          <button
            type="button"
            onClick={() => setShowQuoted((v) => !v)}
            className="inline-flex items-center gap-1 px-2.5 py-1 rounded-full bg-slate-100 hover:bg-slate-200 text-xs font-medium text-slate-600"
          >
            {showQuoted ? (
              <ChevronDown className="h-3.5 w-3.5" />
            ) : (
              <ChevronRight className="h-3.5 w-3.5" />
            )}
            {showQuoted ? "Hide quoted message" : "Show quoted message"}
          </button>
          {showQuoted && (
            <div className="mt-2 pl-3 border-l-2 border-slate-200 text-xs text-slate-500 whitespace-pre-wrap break-words">
              {quoted}
            </div>
          )}
        </div>
      )}
    </div>
  );
}
