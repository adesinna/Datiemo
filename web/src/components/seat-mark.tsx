/** A chair seen from above: filled when the part is working, an outline when it is not. */
export function SeatMark({ filled, waiting }: { filled: boolean; waiting: boolean }) {
  return (
    <svg
      viewBox="0 0 24 24"
      aria-hidden="true"
      className={`size-7 ${waiting ? "motion-safe:animate-pulse" : ""}`}
      fill="none"
      stroke="currentColor"
      strokeWidth="2"
      strokeLinecap="round"
    >
      <path d="M4 9.5a8 6.5 0 0 1 16 0" />
      <rect x="6.5" y="10" width="11" height="10" rx="2.5" fill={filled ? "currentColor" : "none"} />
    </svg>
  );
}
