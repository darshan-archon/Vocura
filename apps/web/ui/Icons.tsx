import React from 'react'

// Inline line icons, 24px grid, 1.8 stroke. Decorative: every icon sits beside visible text or inside a control that
// has its own accessible name.
const paths = {
  mic: <><rect x="9" y="3" width="6" height="11" rx="3"/><path d="M5 11a7 7 0 0 0 14 0M12 18v3"/></>,
  micoff: <path d="M3 3l18 18M9 9v2a3 3 0 0 0 5 2.2M15 10V6a3 3 0 0 0-5.7-1.3M5 11a7 7 0 0 0 11.5 5.3M19 11a7 7 0 0 1-.6 2.8M12 18v3"/>,
  phone: <path d="M5 4h4l2 5-2.5 1.5a11 11 0 0 0 5 5L15 13l5 2v4a2 2 0 0 1-2 2A16 16 0 0 1 3 6a2 2 0 0 1 2-2"/>,
  end: <path d="M3 15c5-5 13-5 18 0l-2.5 2.5-3-1.5v-3a12 12 0 0 0-7 0v3l-3 1.5z"/>,
  text: <path d="M4 6h16M4 12h16M4 18h10"/>,
  check: <path d="M5 12l5 5 9-10"/>,
  person: <><circle cx="12" cy="8" r="4"/><path d="M4 21c1.5-4 4.5-6 8-6s6.5 2 8 6"/></>,
  people: <><circle cx="9" cy="8" r="3.5"/><path d="M2.5 20c1-3.5 3.5-5 6.5-5s5.5 1.5 6.5 5"/><path d="M16 4.5a3.5 3.5 0 0 1 0 7M18 15c1.8.6 3 2.3 3.5 5"/></>,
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
  file: <path d="M6 3h8l4 4v14H6zM14 3v4h4M9 13h6M9 17h4"/>,
  roster: <><circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/></>,
  bell: <path d="M6 16V11a6 6 0 0 1 12 0v5l2 2H4zM10 21h4"/>,
  x: <path d="M6 6l12 12M18 6L6 18"/>,
  copy: <><rect x="8" y="8" width="12" height="12" rx="2"/><path d="M16 8V5a1 1 0 0 0-1-1H5a1 1 0 0 0-1 1v10a1 1 0 0 0 1 1h3"/></>,
  out: <path d="M15 4h4v16h-4M10 8l-4 4 4 4M6 12h10"/>,
  refresh: <path d="M20 11a8 8 0 0 0-14.5-4.5L4 8M4 4v4h4M4 13a8 8 0 0 0 14.5 4.5L20 16M20 20v-4h-4"/>,
  search: <><circle cx="11" cy="11" r="7"/><path d="M20 20l-4-4"/></>,
  clock: <><circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/></>,
  down: <path d="M6 9l6 6 6-6"/>,
  right: <path d="M9 6l6 6-6 6"/>,
  globe: <><circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3c2.6 2.6 3.8 5.6 3.8 9s-1.2 6.4-3.8 9c-2.6-2.6-3.8-5.6-3.8-9S9.4 5.6 12 3"/></>,
  key: <><circle cx="8" cy="15" r="4"/><path d="M11 12l9-9M16 7l3 3M14 9l2 2"/></>,
  lock: <><rect x="5" y="11" width="14" height="10" rx="2"/><path d="M8 11V8a4 4 0 0 1 8 0v3"/></>,
  pause: <path d="M9 5v14M15 5v14"/>,
  plus: <path d="M12 5v14M5 12h14"/>,
  sound: <path d="M4 10v4h4l5 4V6L8 10zM16.5 8.5a5 5 0 0 1 0 7M19 6a8.5 8.5 0 0 1 0 12"/>,
  flag: <path d="M5 21V4M5 4h12l-2 4 2 4H5"/>,
  info: <><circle cx="12" cy="12" r="9"/><path d="M12 11v6M12 7.5v.5"/></>,
  eye: <><path d="M2.5 12S6 5.5 12 5.5 21.5 12 21.5 12 18 18.5 12 18.5 2.5 12 2.5 12z"/><circle cx="12" cy="12" r="3"/></>,
  stetho: <><path d="M6 3v5a5 5 0 0 0 10 0V3"/><path d="M11 13v2a5 5 0 0 0 10 0v-1"/><circle cx="21" cy="12" r="2"/></>,
  sun: <><circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/></>,
  stamp: <path d="M8 21h8M5 17h14v-3a2 2 0 0 0-2-2h-2.5L14 8a2 2 0 1 0-4 0l-.5 4H7a2 2 0 0 0-2 2z"/>,
  sliders: <><path d="M4 7h9M17 7h3M4 17h3M11 17h9"/><circle cx="15" cy="7" r="2"/><circle cx="9" cy="17" r="2"/></>,
  link: <path d="M10 14a4 4 0 0 0 5.7 0l3-3a4 4 0 0 0-5.7-5.7l-1 1M14 10a4 4 0 0 0-5.7 0l-3 3a4 4 0 0 0 5.7 5.7l1-1"/>,
  tv: <><rect x="3" y="5" width="18" height="12" rx="2"/><path d="M8 21h8M12 17v4"/></>,
  send: <path d="M4 12l16-8-6 16-2.5-6.5zM11.5 13.5L20 4"/>,
  edit: <path d="M4 20h4L19 9l-4-4L4 16zM13 7l4 4"/>,
  hospital: <><path d="M4 21V7l8-4 8 4v14M2 21h20"/><path d="M12 8v6M9 11h6M10 21v-3h4v3"/></>,
  left: <path d="M15 6l-6 6 6 6"/>,
  chart: <path d="M4 20h16M7 16v-5M12 16V6M17 16v-8"/>,
  child: <><circle cx="12" cy="10" r="7"/><path d="M12 3c-1 1.2-.6 2.4.8 2.6M9.5 9.5v.6M14.5 9.5v.6M9.5 13a3.4 3.4 0 0 0 5 0"/><path d="M6 21c1.2-2 3-3 6-3s4.8 1 6 3"/></>,
  bone: <path d="M8.2 11.8L15 5a2.4 2.4 0 1 1 3.6 1.4A2.4 2.4 0 1 1 19 9.9l-7 7a2.4 2.4 0 1 1-3.6-1.3A2.4 2.4 0 1 1 8.2 11.8z" transform="translate(-1.2 .6)"/>,
  drop: <path d="M12 3c3.6 4.2 6 7.2 6 10.4a6 6 0 0 1-12 0C6 10.200 8.400 7.200 12 3zM9 14a3 3 0 0 0 2.600 2.900"/>,
  rupee: <path d="M7 4h11M7 9h11M8 4c7 0 7 9 0 9H7l8 8"/>,
  pill: <><path d="M10.500 20.200a4.700 4.700 0 0 1-6.700-6.700l9.700-9.700a4.700 4.700 0 0 1 6.700 6.700z"/><path d="M8.600 8.600l6.700 6.700"/></>,
  car: <><path d="M4 16v-4l2-5.500h12l2 5.500v4zM4 12h16M6 16v2.500M18 16v2.500"/><path d="M7.500 14h.5M16 14h.5"/></>,
  bellOff: <path d="M3 3l18 18M8.5 5.2A6 6 0 0 1 18 11v4M6 11v5l-2 2h13M10 21h4"/>,
}

export type IconName = keyof typeof paths

// The picture for each department, by the hospital's department code.
export const DEPT_ICON: Record<string, IconName> = {general: 'stetho', eye: 'eye', child: 'child', bone: 'bone', ent: 'ear', skin: 'drop'}

export function Icon({name, className}: {name: IconName, className?: string}) {
  return <svg className={className ? 'i ' + className : 'i'} viewBox="0 0 24 24" aria-hidden="true" focusable="false">{paths[name]}</svg>
}

// Voice bars form the V in Vocura.
export function Mark({size = 28}: {size?: number}) {
  return <svg className="mark" width={size} height={size} viewBox="0 0 32 32" aria-hidden="true" focusable="false">
    <rect width="32" height="32" rx="10" fill="#2b50d8"/>
    <path d="M6.5 13v4m4.75-7v11M16 15v10m4.75-14v10" stroke="#fff" strokeWidth="3.1" strokeLinecap="round"/>
    <path d="M25.5 7v7" stroke="#9fd0ff" strokeWidth="3.1" strokeLinecap="round"/>
  </svg>
}

export function Brand({sub}: {sub?: string}) {
  return <span className="brand"><Mark/><span className="brand-name">Vocura</span>{sub && <span className="brand-sub">{sub}</span>}</span>
}
