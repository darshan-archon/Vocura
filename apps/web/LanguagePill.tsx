import React from 'react'

// Call language control: a native <select> (so assistive technology and tests treat it as one) dressed as a pill with
// a globe, the current language and a chevron. The label text is for screen readers only.
export default function LanguagePill({value, disabled, onChange}: {value: string, disabled: boolean, onChange: (value: string) => void}) {
  return <label className="lang-pill" data-disabled={disabled || undefined}>
    <span className="sr">Call language / <span lang="hi">कॉल की भाषा</span></span>
    <svg className="i lang-globe" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3c2.6 2.6 3.8 5.6 3.8 9s-1.2 6.4-3.8 9c-2.6-2.6-3.8-5.6-3.8-9S9.4 5.6 12 3"/></svg>
    <select value={value} disabled={disabled} onChange={e => onChange(e.target.value)}>
      <option value="en-IN">English</option><option value="hi-IN" lang="hi">हिन्दी</option>
    </select>
    <svg className="i lang-chevron" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M6 9l6 6 6-6"/></svg>
  </label>
}
