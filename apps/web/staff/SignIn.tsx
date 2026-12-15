import {FormEvent, useEffect, useState} from 'react'
import {Brand, Icon, type IconName} from '../ui/Icons'
import {checkSession, ROLE_LABEL, signInOptions, storeCredentials, type Operator, type SignInOptions} from '../lib/auth'

const ROLE_HELP: Record<string, [IconName, string]> = {
  receptionist: ['desk', 'Live calls, bookings, caller verification and the visit desk.'],
  supervisor: ['shield', 'Everything at reception, plus listening in, takeover, nurse coverage and guides.'],
  triage_nurse: ['alert', 'Only the urgent callers assigned to you, with one-tap join.'],
}

export default function SignIn({onSignedIn, notice}: {onSignedIn: (user: Operator) => void, notice?: string}) {
  const [options, setOptions] = useState<SignInOptions | null>(null)
  const [error, setError] = useState(notice ?? '')
  const [busy, setBusy] = useState('')
  useEffect(() => { void signInOptions().then(setOptions) }, [])

  async function attempt(username: string, password: string) {
    setBusy(username || 'form'); setError('')
    try {
      const user = await checkSession({username, password})
      if (!user) { setError('That username and password did not match an active staff account.'); return }
      storeCredentials({username, password})
      onSignedIn(user)
    } catch (e) { setError((e as Error).message) } finally { setBusy('') }
  }
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const data = new FormData(event.currentTarget)
    void attempt(String(data.get('username')).trim(), String(data.get('password')))
  }

  return <div className="signin">
    <section className="signin-art" aria-hidden="true">
      <Brand/>
      <p className="signin-quote">Every caller gets an answer. Every urgent caller gets a person.</p>
      <p className="signin-foot">For hospital staff. Administrative support only, not for clinical decisions.</p>
    </section>
    <main className="signin-main">
      <div className="signin-card">
        <h1>Sign in to the staff console</h1>
        <p className="lede">Choose your desk. Each browser tab keeps its own sign-in, so a nurse and a supervisor can work side by side.</p>
        {error && <p className="notice bad" role="alert"><Icon name="alert"/>{error}</p>}
        {!options ? <p className="muted" role="status">Loading sign-in options…</p>
          : !options.passwordRequired && options.accounts.length ? <>
          <p className="notice warn"><Icon name="key"/>Passwords are switched off on this machine. Pick an account to continue.</p>
          <ul className="desk-list">{options.accounts.map(account => {
            const [icon, help] = ROLE_HELP[account.role] ?? ['person', '']
            return <li key={account.username}><button className="desk" disabled={Boolean(busy)} onClick={() => void attempt(account.username, '')}>
              <span className={'desk-icon r-' + account.role}><Icon name={icon}/></span>
              <span className="desk-text"><b>{ROLE_LABEL[account.role] ?? account.role}</b><span className="desk-user">{account.username}</span><small>{help}</small></span>
              <Icon name="right" className="desk-go"/>
            </button></li>})}</ul>
        </> : <form className="stack" onSubmit={submit}>
          <label className="field"><span>Username</span><input name="username" autoComplete="username" required autoFocus/></label>
          <label className="field"><span>Password</span><input name="password" type="password" autoComplete="current-password" required/></label>
          <button className="btn primary lg" disabled={Boolean(busy)}>{busy ? 'Signing in…' : 'Sign in'}</button>
          <p className="fine">Staff accounts are created by an administrator with <code>accounts.py</code>.</p>
        </form>}
        <a className="back-link" href="/"><Icon name="phone"/>Open the patient call page</a>
      </div>
    </main>
  </div>
}
