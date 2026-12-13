import React from 'react'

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

// Staff: Midnight sidebar (brand + signed-in user and role; section nav is added with the staff screens) and content.
export function StaffShell({username, role, signedOut, children}: {username: string, role: string, signedOut?: boolean, children: React.ReactNode}) {
  return <div className="screen screen-staff">
    <aside className="rail" aria-label="Staff sidebar">
      <Brand/>
      <div className="me"><b>{username || (signedOut ? 'Not signed in' : 'Signing in…')}</b>{role.replace(/_/g, ' ')}</div>
    </aside>
    <main className="s-body"><div className="s-content">{children}</div></main>
  </div>
}

// Triage nurse: focused single-column screen.
export function NurseShell({children}: {children: React.ReactNode}) {
  return <div className="screen screen-nurse">
    <header className="n-top"><Brand/></header>
    <main className="n-main">{children}</main>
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
