// The hospital's floor lines: six coloured lines that run together from the entrance and turn off, one by one, to
// their departments. They never cross. Drawn once when the page opens; decorative, so hidden from screen readers.
const LINES = [
  {code: 'general', name: 'General Medicine'},
  {code: 'eye', name: 'Ophthalmology'},
  {code: 'child', name: 'Paediatrics'},
  {code: 'bone', name: 'Orthopaedics'},
  {code: 'ent', name: 'ENT'},
  {code: 'skin', name: 'Dermatology'},
]

export default function Wayfinding({labels = false, className = ''}: {labels?: boolean, className?: string}) {
  const width = 520, r = 22
  return <svg className={'wayfinding ' + className} viewBox={`0 0 ${width} 360`} preserveAspectRatio="xMinYMax meet" aria-hidden="true" focusable="false">
    {LINES.map((line, i) => {
      const start = 262 + i * 14, turn = 70 + i * 62, end = 34 + i * 40
      const d = `M -10 ${start} H ${turn - r} Q ${turn} ${start} ${turn} ${start - r} V ${end + r} Q ${turn} ${end} ${turn + r} ${end} H ${width + 10}`
      return <g key={line.code} className={'wf d-' + line.code} style={{'--i': i} as React.CSSProperties}>
        <path d={d} pathLength={1}/>
        {labels && <text x={turn + r + 12} y={end - 9}>{line.name}</text>}
      </g>
    })}
  </svg>
}
