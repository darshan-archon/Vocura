import {useEffect, useRef} from 'react'
import {Icon} from '../ui/Icons'
import {useLive} from './data'
import {CallStory} from './Calls'

// One call, opened from a live, waiting or ended call card: the same summary and conversation as the Calls page.
export default function Timeline({inactive}: {inactive: boolean}) {
  const {timeline: open, setTimeline} = useLive()
  const close = useRef<HTMLButtonElement>(null)
  useEffect(() => {
    if (!open) return
    const opener = document.activeElement as HTMLElement | null
    close.current?.focus()
    const onKey = (event: KeyboardEvent) => { if (event.key === 'Escape' && !(event.target as HTMLElement | null)?.closest('input,select,textarea')) setTimeline('') }
    document.addEventListener('keydown', onKey)
    return () => { document.removeEventListener('keydown', onKey); if (opener?.isConnected) opener.focus() }
  }, [!open])
  if (!open) return null
  return <aside inert={inactive} className="drawer" aria-label="This call">
    <header><h2>This call</h2><button ref={close} className="icon-btn" aria-label="Close this call" onClick={() => setTimeline('')}><Icon name="x"/></button></header>
    <div className="drawer-body" tabIndex={0}><CallStory key={open} call={open} words/></div>
  </aside>
}
