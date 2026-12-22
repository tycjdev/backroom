/** Backroom's mark: a half-open door with light spilling out, the room where IT keeps things running. */
export function Mark({ size = 22 }: { size?: number }) {
  return (
    <svg className="brand__mark" width={size} height={size} viewBox="0 0 64 64" aria-hidden>
      <rect width="64" height="64" rx="15" fill="#0D4F45"/>
      <path d="M13 12H38a9 9 0 0 1 0 18H13Z" fill="#F7F4EC"/>
      <path d="M13 34H43a9 9 0 0 1 0 18H13Z" fill="#F7F4EC"/>
      <rect x="19.5" y="18.6" width="10.5" height="4.8" rx="2.4" fill="#0D4F45"/>
      <rect x="19.5" y="40.6" width="10.5" height="4.8" rx="2.4" fill="#0D4F45"/>
      <circle cx="42.5" cy="43" r="3.6" fill="#FFB938"/>
    </svg>
  );
}
