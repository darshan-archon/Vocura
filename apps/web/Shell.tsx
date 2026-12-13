import React, {createContext, useState} from 'react'

// Per-screen shells. Each screen owns its own chrome; there is no global header. Content slots in as children.
export function Brand() {
  return <div className="brand"><i aria-hidden="true"></i>Vocura</div>
}

// Patient: soft pastel canvas, top bar with the brand (language control joins it in the patient-screen task).
export function PatientShell({lang, children}: {lang: string, children: React.ReactNode}) {
  return <div className="screen screen-patient" lang={lang}>
    <header className="p-top"><Brand/><div id="p-top-actions"></div></header>
    <main className="p-main">{children}</main>
  </div>
}

// Staff: Midnight sidebar (brand, section nav, signed-in user and role) and content. `top` is the title bar; `view`
// is the current section, which the CSS in staff.css uses to show only the panels tagged with it (nothing unmounts).
export function StaffShell({username, role, signedOut, nav, top, view, children}: {username: string, role: string, signedOut?: boolean, nav?: React.ReactNode, top?: React.ReactNode, view?: string, children: React.ReactNode}) {
  return <div className="screen screen-staff">
    <aside className="rail" aria-label="Staff sidebar">
      <Brand/>
      {nav}
      <div className="me"><b>{username || (signedOut ? 'Not signed in' : 'Signing in…')}</b>{role.replace(/_/g, ' ')}</div>
    </aside>
    <main className="s-body">
      {top && <div className="s-top">{top}</div>}
      <div className="s-content" data-view={view}>{children}</div>
    </main>
  </div>
}

// Triage nurse: focused single-column screen. The header's actions area is a portal target the page content can use
// (NurseHeaderSlot) for its own controls without knowing the shell's markup.
export const NurseHeaderSlot = createContext<Element | null>(null)
export function NurseShell({children}: {children: React.ReactNode}) {
  const [slot, setSlot] = useState<HTMLDivElement | null>(null)
  return <div className="screen screen-nurse">
    <header className="n-top"><Brand/><div className="n-actions" ref={setSlot}></div></header>
    <NurseHeaderSlot.Provider value={slot}><main className="n-main">{children}</main></NurseHeaderSlot.Provider>
  </div>
}

export function NotFound() {
  return <div className="screen screen-notfound"><main className="notfound">
    <Brand/>
    <h1>Page not found</h1>
    <p>That address does not lead anywhere in Vocura.</p>
    <a className="btn btn-primary" href="/">Return to reception</a>
  </main></div>
}
