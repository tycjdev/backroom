/** Backroom's mark: a half-open door with light spilling out, the room where IT keeps things running. */
export function Mark({ size = 22 }: { size?: number }) {
  return (
    <svg className="brand__mark" width={size} height={size} viewBox="0 0 32 32" aria-hidden>
      <rect width="32" height="32" rx="7" fill="currentColor" />
      <path d="M13 27H26L20.5 7H13Z" fill="#F6C26B" />
      <path d="M9 27V6.6C9 5.7 9.7 5 10.6 5H21.4C22.3 5 23 5.7 23 6.6V27" fill="none" stroke="#fff" strokeWidth="2.2" strokeLinejoin="round" />
      <path d="M9.2 5.4 15 7.3V25.4L9.2 26.8Z" fill="#fff" />
      <circle cx="13.2" cy="16.7" r="1.05" fill="currentColor" />
    </svg>
  );
}
