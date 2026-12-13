import React from 'react'

// Inline-SVG icon set from the design prototype. Decorative by default: pair every icon with visible text or an
// accessible name on its button, never rely on the icon alone. Styling comes from `svg.i` in style.css.
const paths = {
  mic: <><rect x="9" y="3" width="6" height="11" rx="3"/><path d="M5 11a7 7 0 0 0 14 0M12 18v3"/></>,
  micoff: <path d="M3 3l18 18M9 9v2a3 3 0 0 0 5 2.2M15 10V6a3 3 0 0 0-5.7-1.3M5 11a7 7 0 0 0 11.5 5.3M19 11a7 7 0 0 1-.6 2.8M12 18v3"/>,
  phone: <path d="M5 4h4l2 5-2.5 1.5a11 11 0 0 0 5 5L15 13l5 2v4a2 2 0 0 1-2 2A16 16 0 0 1 3 6a2 2 0 0 1 2-2"/>,
  end: <path d="M3 15c5-5 13-5 18 0l-2.5 2.5-3-1.5v-3a12 12 0 0 0-7 0v3l-3 1.5z"/>,
  text: <path d="M4 6h16M4 12h16M4 18h10"/>,
  check: <path d="M5 12l5 5 9-10"/>,
  person: <><circle cx="12" cy="8" r="4"/><path d="M4 21c1.5-4 4.5-6 8-6s6.5 2 8 6"/></>,
  alert: <path d="M12 3l10 18H2zM12 10v5M12 18v.5"/>,
  ear: <path d="M7 9a5 5 0 0 1 10 0c0 3-3 4-3 7a3 3 0 0 1-6 0M10 9a2 2 0 0 1 4 0"/>,
  join: <><circle cx="9" cy="8" r="3.5"/><path d="M2.5 20c1-3.5 3.5-5 6.5-5s5.5 1.5 6.5 5M18 8v6M15 11h6"/></>,
  take: <path d="M12 3v10M7 8l5 5 5-5M5 21h14"/>,
  back: <path d="M9 14l-5-5 5-5M4 9h10a6 6 0 0 1 0 12h-3"/>,
  grid: <><rect x="3" y="3" width="7" height="7" rx="2"/><rect x="14" y="3" width="7" height="7" rx="2"/><rect x="3" y="14" width="7" height="7" rx="2"/><rect x="14" y="14" width="7" height="7" rx="2"/></>,
  wave: <path d="M3 12h2M7 8v8M11 5v14M15 8v8M19 11v2"/>,
  cal: <><rect x="3" y="5" width="18" height="16" rx="2"/><path d="M3 10h18M8 3v4M16 3v4"/></>,
  desk: <path d="M3 10h18M5 10v10M19 10v10M8 6h8v4H8z"/>,
  book: <path d="M4 5a2 2 0 0 1 2-2h13v16H6a2 2 0 0 0-2 2zM4 19V5"/>,
  shield: <><path d="M12 3l8 3v6c0 5-3.5 8-8 9-4.5-1-8-4-8-9V6z"/><path d="M9 12l2 2 4-4"/></>,
  file: <path d="M6 3h8l4 4v14H6zM14 3v4h4"/>,
  roster: <><circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/></>,
  bell: <path d="M6 16V11a6 6 0 0 1 12 0v5l2 2H4zM10 21h4"/>,
  x: <path d="M6 6l12 12M18 6L6 18"/>,
}

export type IconName = keyof typeof paths
export const iconNames = Object.keys(paths) as IconName[]

export function Icon({name, className}: {name: IconName, className?: string}) {
  return <svg className={className ? 'i ' + className : 'i'} viewBox="0 0 24 24" aria-hidden="true" focusable="false">{paths[name]}</svg>
}
