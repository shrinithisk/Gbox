import { useLocation, useNavigate } from "react-router-dom";

interface FloatingAssistantProps {
  activeEmailId: number | null;
  onDraftGenerated: () => Promise<void>;
}

export function FloatingAssistant(_props: FloatingAssistantProps) {
  const navigate = useNavigate();
  const location = useLocation();

  if (location.pathname === "/assistant") {
    return null;
  }

  return (
    <button
      onClick={() => navigate("/assistant")}
      title="Open Gbox AI Assistant"
      aria-label="Open Gbox AI Assistant"
      className="fixed bottom-6 right-6 z-40 h-14 w-14 rounded-full bg-gradient-to-tr from-indigo-600 to-violet-500 hover:from-indigo-700 hover:to-violet-600 text-white shadow-xl flex items-center justify-center transition-transform hover:scale-105"
    >
      {/* Mini Robot Face SVG */}
      <svg
        viewBox="0 0 36 36"
        className="h-8 w-8"
        fill="none"
        xmlns="http://www.w3.org/2000/svg"
      >
        {/* Antenna */}
        <line
          x1="18"
          y1="4.5"
          x2="18"
          y2="9"
          stroke="currentColor"
          strokeWidth="2.2"
          strokeLinecap="round"
        />
        <circle cx="18" cy="4" r="2" fill="#A5F3FC" />

        {/* Ears */}
        <rect x="4" y="15.5" width="3" height="7" rx="1.5" fill="currentColor" />
        <rect x="29" y="15.5" width="3" height="7" rx="1.5" fill="currentColor" />

        {/* Robot Head */}
        <rect
          x="7"
          y="9"
          width="22"
          height="19"
          rx="6.5"
          fill="white"
        />

        {/* Eyes */}
        <circle cx="13.5" cy="17.5" r="2.1" fill="#4F46E5" />
        <circle cx="22.5" cy="17.5" r="2.1" fill="#4F46E5" />

        {/* Friendly Smile */}
        <path
          d="M14 22.5C15.1 23.8 16.5 24.3 18 24.3C19.5 24.3 20.9 23.8 22 22.5"
          stroke="#4F46E5"
          strokeWidth="2"
          strokeLinecap="round"
        />
      </svg>
    </button>
  );
}
