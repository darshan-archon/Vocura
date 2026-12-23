// The hospital, drawn. Its sky and windows follow the time of day in India: the page sets data-sky on the hero and the
// colours below come from styles/patient.css (--sun-*, --glass-*, --cloud). Decoration only, so it is hidden from screen readers.
export type Sky = 'morning' | 'day' | 'evening' | 'night'

export function skyNow(date = new Date()): Sky {
  const hour = Number(new Intl.DateTimeFormat('en-GB', {timeZone: 'Asia/Kolkata', hour: '2-digit', hourCycle: 'h23'}).format(date))
  return hour >= 5 && hour < 11 ? 'morning' : hour >= 11 && hour < 16 ? 'day' : hour >= 16 && hour < 19 ? 'evening' : 'night'
}

export default function Scene() {
  return <svg className="scene" viewBox="0 0 760 420" fill="none" aria-hidden="true" focusable="false">
  <defs>
    <linearGradient id="hs-glass" x2=".9" y2=".85"><stop stopColor="var(--glass-1)"/><stop offset=".58" stopColor="var(--glass-2)"/><stop offset="1" stopColor="var(--glass-3)"/></linearGradient>
    <linearGradient id="hs-shade" x2=".1" y2="1"><stop stopColor="#a4bfeb"/><stop offset="1" stopColor="#688ac7"/></linearGradient>
    <linearGradient id="hs-sun" x2=".3" y2="1"><stop stopColor="var(--sun-1)"/><stop offset="1" stopColor="var(--sun-2)"/></linearGradient>
    <linearGradient id="hs-lawn"><stop stopColor="#c9eddc"/><stop offset="1" stopColor="#80cec1"/></linearGradient>
    <linearGradient id="hs-fade"><stop stopColor="white" stopOpacity="0"/><stop offset=".22" stopColor="white"/></linearGradient>
    <mask id="hs-left"><path fill="url(#hs-fade)" d="M0 0h760v420H0z"/></mask>
    <pattern id="hs-panes" width="30" height="34" patternUnits="userSpaceOnUse"><path d="M0 34V0h30" stroke="#e0f5ff" strokeWidth="3"/></pattern>
    <pattern id="hs-windows" width="33" height="45" patternUnits="userSpaceOnUse"><path fill="#e2efff" d="M0 0h33v45H0z"/><path fill="url(#hs-glass)" d="M3 4h24v30H3z"/><path d="M3 4h24L3 20" fill="#335693" opacity=".35"/><path d="M0 34h33" stroke="#aac4e9" strokeWidth="2"/><path d="M0 39h33" stroke="white" strokeWidth="7"/></pattern>
    <g id="hs-tree">
      <path d="M-12 97q-32-8-23-39-2-20 9-26 2-31 25-32 18-1 24 21 16 15 12 38 9 25-13 37-11 7-34 1" fill="currentColor"/>
      <path d="M4 0Q-15 26 3 46q-8 33-33 41-11-16-5-29-2-20 9-26 2-33 30-32" fill="#fffbd2" opacity=".42"/>
      <path d="M1 136 0 40m1 48 19-25M1 73-15 55" stroke="#265972" strokeWidth="3.2" strokeLinecap="round"/>
    </g>
    <g id="hs-bush"><path d="M0 42Q0 16 23 21 33-4 58 8q22-21 39 4 29-1 30 30z" fill="currentColor"/><path d="M0 41q23-22 48-8 16-29 43-14 14-5 36 23z" fill="#124a80" opacity=".16"/></g>
    <g id="hs-light"><path d="M0 0v-83q0-12 13-12h8" stroke="#3a5f91" strokeWidth="2.4"/><path d="M12-94h15" stroke="#3a5f91" strokeWidth="5" strokeLinecap="round"/></g>
    <g id="hs-visitor">
      <path d="M2 9q-3-8 3-8t4 10L7 14H3z" fill="#b46f53"/><path d="M1 8Q-2 1 4 0q8-1 6 6H7L4 9z" fill="#203761"/>
      <path d="m2 28 6 24m0-24-10 23" stroke="#284573" strokeWidth="4" strokeLinecap="round"/>
      <path d="M-2 33 0 17q0-5 6-5t6 10l-1 11z" fill="currentColor"/>
      <path d="m4 18 7 9 7-4" stroke="#c38261" strokeWidth="2.5" strokeLinecap="round"/>
    </g>
  </defs>
  <g mask="url(#hs-left)">
    <circle cx="565" cy="132" r="100" fill="url(#hs-sun)"/>
    <g fill="#fff" style={{opacity: 'var(--cloud)'}}>
      <path d="M44 118q10-22 39-20 12-24 43-11 28-40 68 11 23-3 37 20z"/>
      <path d="M514 105q4-16 32-13 17-32 41-20 15-9 24 11 31-6 49 22zM696 174q-12-13-29-12-25-28-56 0-29-4-45 12z"/>
    </g>
    <path d="M0 285Q132 239 264 265T524 257Q667 224 760 221V369H0" fill="#c9e2fc"/>
    <path d="M41 324v-95h19v16h18v-43h37v54h17v-81h31v26h9v12h26v50h54v45h298v-85h50v21h31v-64h17v-21h32v58h12v-26h55v140z" fill="#b6d4f5"/>
    <path d="M0 313q49-39 66-28 49-50 105-7 62-24 103 19l269-22q49-54 99-36 26-30 60-13 28-28 58-23v168H0" fill="#96d1ce"/>
    <g stroke="#456590" strokeLinecap="round" strokeWidth="2.3">
      <path d="M199 54q8-1 12 7 4-10 13-11M244 75q7-1 11 5 1-7 8-9M168 74q6 0 9 5 4-7 11-8"/>
    </g>
    <path d="M0 327H760V420H0" fill="url(#hs-lawn)"/>
    <path d="M397 328q-39 27-180 38-75 4-126 54h489q52-25-68-50-52-12-74-42" fill="#f8f4ed"/>
    <path d="M337 343q-6 8-65 15h218l-19-12zM157 385q99 19 291 5l-82 25H111z" fill="#c6d9e8"/>
    
    <path d="M425 176l139-23 94 22v147l-104 15-129-7z" fill="#aac3e7"/>
    <path d="m554 148 106 23v153l-106 10z" fill="url(#hs-shade)"/>
    <path d="M434 171l120-23v186H434z" fill="#edf5ff"/>
    <g transform="matrix(1 .15 0 1 560 170)">
      <path fill="#4576ae" d="M0 0h93v125H0z"/>
      <path d="M0 19h93M0 55h93M0 92h93" stroke="#aec4e5" strokeWidth="17"/>
      <path d="M13 0v125m26-125v125m27-125v125" stroke="#d4e5fa" strokeWidth="4"/>
    </g>
    <path d="m553 139 114 25v12l-114-23z" fill="#6e96cf"/>
    <path d="m443 152 110-13v14l-110 15z" fill="white"/>
    <path d="M148 224l125-29 59 22v111l-175 5z" fill="#91b4e5"/>
    <path d="M148 221l129-25v137l-129-4" fill="#f9fbff"/>
    <path fill="url(#hs-windows)" d="M161 227h116v91H161z"/>
    <path d="M142 211l133-28 9 13-142 29z" fill="white"/>
    
    <path d="M344 63v-20l70-11 49 11v31" fill="#a0bfe6"/>
    <path d="m344 43 70-11v25l-70 10" fill="white"/>
    <path d="m260 87 152-34 119 34v250H260z" fill="#fffcf5"/>
    <path d="M412 53l119 34v250H412z" fill="#abc5ec"/>
    <path d="m252 78 160-37 127 36v15L412 58 252 94z" fill="#92b4e3"/>
    <path d="M252 78l160-37v17L252 94z" fill="#ffffff"/>
    <path d="M274 103l87-17v211h-87z" fill="url(#hs-glass)"/>
    <path d="m274 130 87-18v26l-87 92zM295 296l66-75v28l-47 47z" fill="#def6ff" opacity=".45"/>
    <path d="M274 103l87-17v211h-87z" fill="url(#hs-panes)"/>
    <path d="M258 148l112-18m-112 72 112-15m-112 66 112-6" stroke="#f8fcff" strokeWidth="9"/>
    <path d="M426 90l92 22v184h-92z" fill="#547eb7"/>
    <g fill="url(#hs-shade)"><path d="M415 124l111 19v18l-111-17zM415 180l111 13v19l-111-13zM415 236l111 7v16l-111-5z"/></g>
    <path d="M440 83v201M475 92v190M507 98v186" stroke="#c1d9f5" strokeWidth="7"/>
    <path d="M362 72l49-10v250h-49z" fill="#fafcff"/>
    <path d="M375 152h20v144h-20z" fill="#c0d9f4"/>
    <path d="M383 155v139" stroke="#90b8ea" strokeWidth="3"/>
    <path d="M387 91v34m-16-17 32-4" stroke="#304ed2" strokeWidth="11"/>
    <path d="M248 296h297v41H248z" fill="#33558b"/>
    <path d="M276 284h227v55H276z" fill="url(#hs-glass)"/>
    <path d="M301 284v51m27-51v51m28-51v51m28-51v51m28-51v51m28-51v51m28-51v51" stroke="#d2eafa" strokeWidth="4"/>
    <path d="M366 288h67v52h-67z" fill="#274275"/><path d="M371 298h57v42h-57z" fill="url(#hs-glass)"/><path d="M399 298v42" stroke="white" strokeWidth="3"/>
    <path d="m233 272 155-13 163 8-36 25H252z" fill="#7094c5"/>
    <path d="M233 272l155-13 163 8v17l-164-7-154 11z" fill="white"/>
    <path d="m387 277 164 7v-17l-163-8" fill="#dae9f9"/>
    <path d="M264 286v57m74-60v60m130-61v61m57-56v56" stroke="#fdfaff" strokeWidth="11"/>
    <path d="M240 343h302" stroke="#809fca" strokeWidth="7"/>
    <path d="M231 348h316m-317 6h327" stroke="#eef5fc" strokeWidth="5"/>
    <use href="#hs-tree" transform="translate(82 195) scale(1.12)" color="#48a2a1"/>
    <use href="#hs-tree" transform="translate(166 207) scale(1.08)" color="#5abea0"/>
    <use href="#hs-tree" transform="translate(204 248) scale(.78)" color="#238999"/>
    <use href="#hs-tree" transform="translate(571 182) scale(1.22)" color="#51aea3"/>
    <use href="#hs-tree" transform="translate(629 246) scale(.81)" color="#8dcb8f"/>
    <use href="#hs-tree" transform="translate(713 100) scale(1.98)" color="#368f93"/>
    <use href="#hs-bush" transform="translate(109 318)" color="#45a9a4"/>
    <use href="#hs-bush" transform="translate(493 307)" color="#5bb4a1"/>
    <use href="#hs-bush" transform="translate(587 304) scale(1.4)" color="#338993"/>
    <use href="#hs-light" transform="translate(245 352) scale(.85)"/>
    <use href="#hs-light" transform="translate(552 363) scale(-.94 .94)"/>
    <ellipse cx="326" cy="374" rx="47" ry="5" fill="#83a4c1" opacity=".5"/>
    <use href="#hs-visitor" transform="translate(332 319)" color="#ed8557"/>
    <use href="#hs-visitor" transform="translate(315 327) scale(-.85 .85)" color="#4264cc"/>
    <use href="#hs-visitor" transform="translate(461 301) scale(.87)" color="#fffdf4"/>
    <use href="#hs-bush" transform="translate(0 328) scale(1.65)" color="#347b89"/>
    <use href="#hs-bush" transform="translate(114 369) scale(1.4)" color="#379a91"/>
    <use href="#hs-bush" transform="translate(450 371) scale(1.5)" color="#6abe99"/>
    <use href="#hs-bush" transform="translate(555 344) scale(2)" color="#227981"/>
    <path d="M0 412q126-79 244 8H0M509 420q93-58 147-25 54-58 104-33v58" fill="#206979"/>
  </g>
  </svg>
}
