import {Icon} from '../ui/Icons'
import {shortCall} from '../lib/time'
import {useLive} from './data'

// Fixed at the bottom of every view while this tab is on, or just left, a call. It is the one place to mute, leave or
// hand the caller back to Vocura, so those controls never depend on which view is open.
export default function Dock() {
  const {connection, joining, error, clearError, clearConnection, toggleMicrophone, leave, handback, calls, handoffs, user} = useLive()
  const show = connection.state || connection.joined || joining
  const lost = connection.state !== 'You left the call' && connection.call && handoffs?.some(item => item.call === connection.call && item.state === 'Connection lost')
  const trouble = /failed|Disconnected/i.test(connection.state) || lost
  const resolved = connection.call && calls?.some(c => c.call === connection.call && c.resolved)
  const settled = !connection.joined && !joining
  return <div className="dock" aria-live="polite">
    {error && <div className="dock-error"><Icon name="alert"/><p role="alert">{error}</p><button className="btn sm" onClick={clearError}>Dismiss</button></div>}
    {show && <div className={'dock-bar' + (trouble ? ' bad' : connection.mode === 'listen' ? ' listen' : '')} role="region" aria-label="Your call connection">
      <span className={'dock-dot' + (connection.joined ? ' on' : joining ? ' wait' : '')} aria-hidden="true"></span>
      <div className="dock-what">
        <b>{connection.mode === 'listen' ? 'Listening in' : 'Staff call'}{connection.call && <span className="num"> · {shortCall(connection.call)}</span>}</b>
        <small role="status">{lost ? 'Staff connection lost' : joining ? 'Connecting…' : connection.state}</small>
      </div>
      <div className="dock-acts">
        {connection.joined && connection.microphone !== null && <button className={'btn sm' + (connection.microphone ? '' : ' warnish')} onClick={() => void toggleMicrophone()}>
          <Icon name={connection.microphone ? 'mic' : 'micoff'}/>{connection.microphone ? 'Mute staff microphone' : 'Enable staff microphone'}</button>}
        {user.role === 'supervisor' && resolved && connection.call && <button className="btn sm go" onClick={() => void handback(connection.call!)}><Icon name="back"/>Hand back to AI</button>}
        {connection.joined && <button className="btn sm danger" onClick={leave}><Icon name="end"/>Leave staff call</button>}
        {settled && <button className="btn sm quiet" onClick={clearConnection}>Clear status</button>}
      </div>
    </div>}
  </div>
}
