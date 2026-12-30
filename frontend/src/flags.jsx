const FLAG_URLS = import.meta.glob("../node_modules/flag-icons/flags/4x3/*.svg", {
  eager: true,
  query: "?url",
  import: "default",
});

export const flagUrl = (cc) => FLAG_URLS[`../node_modules/flag-icons/flags/4x3/${String(cc).toLowerCase()}.svg`];

export function Flag({ cc, title }) {
  const u = flagUrl(cc);
  return u ? (
    <img src={u} alt="" title={title} className="inline-block h-[11px] w-[15px] shrink-0 outline outline-1 outline-black/15 dark:outline-white/25" />
  ) : null;
}

export function Globe({ className = "h-3.5 w-3.5" }) {
  return (
    <svg viewBox="0 0 16 16" className={"inline-block shrink-0 text-ink/50 " + className} aria-hidden="true">
      <circle cx="8" cy="8" r="6.5" fill="none" stroke="currentColor" strokeWidth="1.2" />
      <path d="M1.5 8h13M8 1.5c2 2 2.8 4.2 2.8 6.5S10 12.5 8 14.5M8 1.5C6 3.5 5.2 5.7 5.2 8S6 12.5 8 14.5" fill="none" stroke="currentColor" strokeWidth="1" />
    </svg>
  );
}
