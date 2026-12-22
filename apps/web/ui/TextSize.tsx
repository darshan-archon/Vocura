import {useState} from 'react'

// Larger text for the whole site. Every size on the page is relative to the root, so this scales all of it, and the
// choice stays on this device.
const KEY = 'vocura.text'

export function savedTextSize(): number {
  try { return Math.min(2, Math.max(0, Number(localStorage.getItem(KEY)) || 0)) } catch { return 0 }
}

export function applyTextSize(size: number) {
  document.documentElement.dataset.text = String(size)
}

export default function TextSize({label, sizes}: {label: string, sizes: string[]}) {
  const [size, setSize] = useState(savedTextSize)
  const choose = (next: number) => {
    setSize(next)
    applyTextSize(next)
    try { localStorage.setItem(KEY, String(next)) } catch { /* it still applies to this visit */ }
  }
  return <div className="lang text-size" role="radiogroup" aria-label={label}>
    {sizes.map((name, i) => <label key={name} className={size === i ? 'on' : ''} title={label + ': ' + name}>
      <input type="radio" name="text-size" checked={size === i} onChange={() => choose(i)} aria-label={name}/>
      <span aria-hidden="true" style={{fontSize: 0.9 + i * 0.2 + 'em'}}>A</span></label>)}
  </div>
}
