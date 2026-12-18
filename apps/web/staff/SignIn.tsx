import {FormEvent, useEffect, useState} from 'react'
import {Brand, Icon} from '../ui/Icons'
import {checkSession, signInOptions, type Operator, type SignInOptions} from '../lib/auth'

export default function SignIn({onSignedIn, notice, wall}: {onSignedIn: (user: Operator) => void, notice?: string, wall?: boolean}) {
  const [options, setOptions] = useState<SignInOptions | null>(null)
  const [error, setError] = useState(notice ?? '')
  const [busy, setBusy] = useState('')
  useEffect(() => { void signInOptions().then(setOptions) }, [])

  async function attempt(username: string, password: string) {
    setBusy(username || 'form'); setError('')
    try {
      const user = await checkSession({username, password})
      if (!user) { setError('That username and password did not match an active staff account.'); return }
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
      <Brand sub="Nivara Hospital"/>
      <div className="signin-copy">
        <p className="signin-quote">Hospital reception,<br/>all in one place.</p>
        <svg viewBox="0 0 600 170" className="signal-art" aria-hidden="true">
          {Array.from({length: 22}, (_, i) => <path key={i}
            d={'M-5 87 C90 ' + (85 - i * 2) + ' 120 ' + (135 + i * 2) + ' 215 85 S325 ' +
               (6 + i * 8) + ' 394 84 S530 ' + (30 + i * 5) + ' 605 85'}/>)}
        </svg>
      </div>
      <p className="signin-foot">For hospital staff. Administrative support only, not for clinical decisions.</p>
    </section>
    <main className="signin-main">
      <div className="signin-card">
        <h1>{wall ? 'Sign in to start the wall screen' : 'Sign in to the desk'}</h1>
        <p className="lede">{wall ? 'Any staff account works. The screen shows urgent callers only.' : 'Manage calls, visits and patient requests. Sign in separately in each tab.'}</p>
        {error && <p className="notice bad" role="alert"><Icon name="alert"/>{error}</p>}
        {!options ? <p className="muted" role="status">Loading sign-in options…</p>
          : !options.passwordRequired && options.accounts.length ? <>
          <p className="notice warn"><Icon name="key"/>Passwords are off on this machine. Pick who you are.</p>
          <ul className="desk-list">{options.accounts.map(account => <li key={account.username}>
            <button className="desk" disabled={Boolean(busy)} onClick={() => void attempt(account.username, '')}>
              <span className="desk-icon" aria-hidden="true">{account.username.slice(0, 1).toUpperCase()}</span>
              <span className="desk-text"><b>{account.username}</b><small>{busy === account.username ? 'Signing in…' : 'Hospital staff'}</small></span>
              <Icon name="right" className="desk-go"/>
            </button></li>)}</ul>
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
