import type { ReactNode } from "react";

/** Drawn here so that nothing is loaded from elsewhere. Each stands beside its name. */
export function Icon({ size = 24, children }: { size?: number; children: ReactNode }) {
  return (
    <svg
      viewBox="0 0 24 24"
      width={size}
      height={size}
      fill="none"
      stroke="currentColor"
      strokeWidth="1.75"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      {children}
    </svg>
  );
}

export function JournalIcon() {
  return (
    <Icon>
      <path d="M6 3h12v18H6zM9.5 3v18M12.5 8h3M12.5 12h3" />
    </Icon>
  );
}

export function RemindersIcon() {
  return (
    <Icon>
      <path d="M6 17V11a6 6 0 0 1 12 0v6l1.5 1.5h-15zM10 21h4" />
    </Icon>
  );
}

export function CalendarIcon() {
  return (
    <Icon>
      <path d="M4 5.5h16V20H4zM4 10h16M8 3v4M16 3v4" />
    </Icon>
  );
}

export function TasksIcon() {
  return (
    <Icon>
      <path d="m4 7 1.5 1.5L8.5 5M4 16l1.5 1.5 3-3.5M12 7h8M12 16h8" />
    </Icon>
  );
}

export function SettingsIcon() {
  return (
    <Icon>
      <path d="M4 8h8M18 8h2M4 16h2M12 16h8" />
      <circle cx="15" cy="8" r="2.5" />
      <circle cx="9" cy="16" r="2.5" />
    </Icon>
  );
}
