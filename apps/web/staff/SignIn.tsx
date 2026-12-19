import {FormEvent, useEffect, useState} from 'react'
import {Brand, Icon} from '../ui/Icons'
import {checkSession, signInOptions, type Operator, type SignInOptions} from '../lib/auth'

export default function SignIn({onSignedIn, notice, wall}: {onSignedIn: (user: Operator) => void, notice?: string, wall?: boolean}) {
  const [options, setOptions] = useState<SignInOptions | null>(null)
  const [error, setError] = useState(notice ?? '')
  const [reveal, setReveal] = useState(false)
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
    <section className="signin-art">
      <Brand/>
      <div className="signin-copy">
        <p className="signin-quote">{wall ? 'Wall screen' : 'Hospital reception'}</p>
        <p className="signin-foot">For hospital staff. Use for administrative support only.</p>
      </div>
      <img src="/courtyard.svg" alt="" width="760" height="420"/>
    </section>
    <main className="signin-main">
      <div className="signin-card">
        <h1>{wall ? 'Sign in to start the wall screen' : 'Sign in to the desk'}</h1>
        <p className="lede">{wall ? 'Any staff account works. The screen shows urgent callers only.' : 'Manage calls, visits and patient requests. Sign in separately in each tab.'}</p>
        {error && <p className="notice bad" role="alert"><Icon name="alert"/>{error}</p>}
        {!options ? <p className="muted" role="status">Loading sign-in options…</p>
          : !options.passwordRequired && options.accounts.length ? <>
          <p className="notice warn"><Icon name="key"/>Demo access · Passwords are off. Choose your staff account.</p>
          <ul className="desk-list">{options.accounts.map(account => <li key={account.username}>
            <button className="desk" disabled={Boolean(busy)} onClick={() => void attempt(account.username, '')}>
              <span className="desk-icon" aria-hidden="true">{account.username.slice(0, 1).toUpperCase()}</span>
              <span className="desk-text"><b>{account.username}</b><small>{busy === account.username ? 'Signing in…' : 'Hospital staff'}</small></span>
              <Icon name="right" className="desk-go"/>
            </button></li>)}</ul>
        </> : <form className="stack" onSubmit={submit}>
          <label className="field"><span>Username</span><input name="username" autoComplete="username" required autoFocus/></label>
          <div className="field"><label htmlFor="desk-password">Password</label>
            <div className="password-field">
              <input id="desk-password" name="password" type={reveal ? 'text' : 'password'} autoComplete="current-password" required/>
              <button type="button" className="btn quiet sm" onClick={() => setReveal(v => !v)} aria-controls="desk-password">{reveal ? 'Hide' : 'Show'}</button>
            </div>
          </div>
          <button className="btn primary lg" disabled={Boolean(busy)}>{busy ? 'Signing in…' : 'Sign in'}</button>
          <p className="fine">Need access? Contact your hospital administrator.</p>
        </form>}
        <a className="back-link" href="/"><Icon name="phone"/>Open the patient call page</a>
      </div>
    </main>
  </div>
}
