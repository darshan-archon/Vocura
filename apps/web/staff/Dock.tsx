import {Icon} from '../ui/Icons'
import {useLive} from './data'


// Keep the controls in a dedicated row across page changes. Only this tab can confirm its own attempt.
export default function Dock({onLive,inactive}: {onLive: boolean, inactive: boolean}) {
  const {report, connection, joining, error, clearError, clearConnection, toggleMicrophone, leave, handback, calls, handoffs, callerOf} = useLive()
  const show = connection.state || connection.joined || joining
  const lost = connection.state !== 'You left the call' && connection.call && handoffs?.some(item => item.call === connection.call && item.state === 'Connection lost')
  const trouble = /failed|Disconnected/i.test(connection.state) || lost
  const resolved = connection.call && calls?.some(c => c.call === connection.call && c.resolved)
  const claim = connection.joined && connection.attempt && handoffs?.find(i => i.call === connection.call && i.attempt === connection.attempt && !i.ended)
  const brief = (calls?.find(c => c.call === connection.call) ?? handoffs?.find(c => c.call === connection.call))?.brief
  const name = callerOf(connection.call)?.name ?? 'Caller not identified'
  const title = joining ? 'Connecting'
    : connection.mode === 'listen' ? 'Listening' : connection.mode === 'join' ? 'You joined the call' : 'Your call'
  const replaced = connection.joined && connection.attempt && handoffs?.some(item =>
    item.call === connection.call && !item.ended && item.attempt && item.attempt !== connection.attempt)
  const status = replaced ? 'Someone else has this call now. Leave the call.' : lost ? 'Staff connection lost' : joining ? 'Opening audio…'
    : connection.state === 'Reconnecting' ? 'Reconnecting…'
    : claim && claim.confirmed ? 'You can hear each other'
    : claim && !connection.microphone ? 'Unmute so they can hear you'
    : claim && !connection.playback ? 'Waiting for the caller’s sound'
    : claim ? 'Ask if the caller can hear you' : resolved && connection.joined ? 'Outcome saved' : connection.state
  const settled = !connection.joined && !joining
  return <div className="dock" inert={inactive}>
    <p className="sr" role="status">{show && status}</p>
    {error && <div className="dock-error"><Icon name="alert"/><p role="alert">{error}</p><button className="btn sm" onClick={clearError}>Dismiss</button></div>}
    {show && <div className={'dock-bar' + ((trouble || replaced) ? ' bad' : connection.mode === 'listen' ? ' listen' : '')} role="region" aria-label="Your call connection">
      <span className={'dock-dot' + (connection.joined ? ' on' : joining ? ' wait' : '')} aria-hidden="true"></span>
      <div className="dock-what">
        <b>{settled ? status : title + ': ' + name}</b>
        {!settled && <small>{status}</small>}
        {!settled && brief && <small className="dock-want">{brief.wanted}</small>}
        {claim && !onLive && <a className="return-request" href="#live">See their request</a>}
      </div>
      <div className="dock-acts">
        {claim && !claim.confirmed && <button className="btn sm go" disabled={!!lost || connection.state === 'Reconnecting' || !connection.playback || !connection.microphone || (claim.state !== 'Staff joined' && claim.state !== 'Staff microphone connected')} onClick={() => void report('confirmed')}>We can hear each other</button>}
        {claim && <button className="btn sm warnish" onClick={() => void report('failed')}>No sound: put them back in the queue</button>}
        {connection.joined && connection.microphone !== null && <button className={'btn sm' + (connection.microphone ? '' : ' warnish')} aria-label={connection.microphone ? 'Mute my microphone' : 'Unmute my microphone'} onClick={() => void toggleMicrophone()}>
          <Icon name={connection.microphone ? 'mic' : 'micoff'}/>{connection.microphone ? 'Mute' : 'Unmute'}</button>}
        {resolved && connection.call && <button className="btn sm go" onClick={() => void handback(connection.call!)}><Icon name="back"/>Hand back to the receptionist</button>}
        {connection.joined && <button className="btn sm danger" onClick={leave}><Icon name="end"/>Leave<span className="sr"> the call</span></button>}
        {settled && <button className="btn sm quiet" onClick={clearConnection}>Close</button>}
      </div>
    </div>}
  </div>
}
