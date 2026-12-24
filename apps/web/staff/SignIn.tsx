import {FormEvent, useEffect, useState} from 'react'
import {Brand, Icon} from '../ui/Icons'
import {checkSession, personName, signInOptions, type Operator, type SignInOptions} from '../lib/auth'

export default function SignIn({onSignedIn, notice, wall}: {onSignedIn: (user: Operator) => void, notice?: string, wall?: boolean}) {
  const [options, setOptions] = useState<SignInOptions | null>(null)
  const [error, setError] = useState(notice ?? '')
  const [reveal, setReveal] = useState(false)
  const [busy, setBusy] = useState('')
  useEffect(() => { document.title = (wall ? 'Wall screen' : 'Sign in') + ' · Vocura' }, [wall])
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

  return <main className="signin">
    <div className="signin-card">
      <Brand/>
      <h1>{wall ? 'Start the wall screen' : 'Who’s at the desk?'}</h1>
      {error && <p className="notice bad" role="alert"><Icon name="alert"/>{error}</p>}
      {!options ? <p className="muted" role="status">Loading…</p>
        : !options.passwordRequired && options.accounts.length ? <>
        <p className="lede">{wall ? 'Choose any name. The screen shows urgent callers only.' : 'Choose your name to open the reception desk.'}</p>
        <ul className="desk-list">{options.accounts.map(account => <li key={account.username}>
          <button className="desk" disabled={Boolean(busy)} onClick={() => void attempt(account.username, '')}>
            <span className="who-avatar" aria-hidden="true">{personName(account.username).slice(0, 1)}</span>
            <span className="desk-text"><b>{personName(account.username)}</b><small>{busy === account.username ? 'Signing in…' : account.username}</small></span>
            <Icon name="right"/>
          </button></li>)}</ul>
        <p className="muted hint">This is a demo, so no password is needed.</p>
      </> : <form className="stack" onSubmit={submit}>
        <label className="field"><span>Username</span><input name="username" autoComplete="username" required autoFocus/></label>
        <div className="field"><label htmlFor="desk-password">Password</label>
          <div className="password-field">
            <input id="desk-password" name="password" type={reveal ? 'text' : 'password'} autoComplete="current-password" required/>
            <button type="button" className="btn quiet sm" onClick={() => setReveal(v => !v)} aria-controls="desk-password">{reveal ? 'Hide' : 'Show'}</button>
          </div>
        </div>
        <button className="btn primary lg" disabled={Boolean(busy)}>{busy ? 'Signing in…' : 'Sign in'}</button>
        <p className="muted hint">Need an account? Ask your hospital administrator.</p>
      </form>}
      <a className="back-link" href="/"><Icon name="phone"/>I’m a patient: go to the call page</a>
    </div>
  </main>
}
