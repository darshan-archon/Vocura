# VOCURA UI redesign: proposal

Branch `feature/vocura-ui-redesign` (worktree `G:\work\vocura-ui`, based on `main` at `cada874`). Frontend only: `apps/web`. No backend, API or other-branch changes.

## 1. What exists today

| Area | Today | Problem |
|---|---|---|
| Shell | One `app.tsx` (324 lines) + 12 components, one 13-line `style.css`, Georgia headings, teal accents | Reads as a form, not a product. No design tokens, no layout system. |
| Patient (`/`) | Heading, a collapsed intake form, a language select, a long instruction paragraph, a status line, a mic level `<meter>`, a Start/End button, last caption in a blockquote, transcript in `<details>`, patient identification panel below | Voice is the product but nothing visual represents the call. Handoff status is a plain sentence. |
| Staff (`/staff`, HTTP Basic auth) | Every module stacked in one long page: duty roster, reminder guides, handoffs, registry desk, active calls, call timeline, waitlist offers, confirmed visits table, verification, visit desk, record status | No prioritisation. An urgent handoff sits among admin forms. |
| Triage nurse (`/staff` as `triage_nurse`) | Heading, username, the handoff list | Urgency is the word "Urgent" in bold. No elapsed time, no connection state beyond "Leave staff call". |

Real signals already available to drive the UI (no backend change):
- Local microphone level (`MicrophoneInput` analyser).
- Agent audio and speaking state from LiveKit: participant `isSpeaking`/`audioLevel`, and the `lk.agent.state` attribute (`initializing`, `listening`, `thinking`, `speaking`) that livekit-agents 1.x publishes for the agent participant. I'll confirm the attribute on a live call. If it's missing, the orb falls back to audio levels alone.
- Captions (`TranscriptionReceived`), transfer status (`/api/calls/{id}/transfer`, every 2 s), `registry_mode`.
- Staff: handoffs with history and timestamps, active calls, SSE bookings, call events, triage duty.

## 2. Visual identity

Inspiration only: soft pastel healthcare surfaces (reference 1) and a luminous voice ring (reference 2). Original layout, no mascot, no copied components.

**Tokens** (`tokens.css`, CSS custom properties):

| Token | Value | Use |
|---|---|---|
| `--ivory` | `#F7F6F2` | Page background |
| `--mint` | `#D9F0E5` | Success and "staff connected" surfaces |
| `--lavender` | `#DCD6FA` | AI and orb surfaces, selected states |
| `--ice` | `#D8EAF7` | Info surfaces, patient bubbles |
| `--midnight` | `#182236` | Text, primary buttons, staff sidebar |
| `--accent` | `#5146C8` (deep lavender, to be contrast-checked) | Links, focus, active nav |
| `--urgent` / `--urgent-bg` | `#B42318` / `#FDECEA` | Urgent only, always with icon and text |
| `--warn` / `--warn-bg` | `#8A5300` / `#FFF4DB` | Fallback, timeouts |
| `--ok` | `#1D6B47` | Joined, live |

- Body text is always Midnight or a darker variant on light surfaces, at WCAG AA (4.5:1). The pastels are backgrounds, never text colours.
- Gradients are page backgrounds only: a large blurred ivory-to-lavender-to-mint wash on the patient screen, and much subtler on staff screens.
- Type uses the system UI stack (no font download): 600 weight for headings, `tabular-nums` for times and counts. Radius scale 12/20/28 px, soft shadows, 8 px spacing grid.

## 3. The voice orb

An original component, `VoiceOrb`: an SVG or canvas ring with a soft inner glow, sized about 240 px on mobile and 320 px on desktop. Its state comes only from real events:

| State | Source | Visual |
|---|---|---|
| Idle | No call | Still ring, faint lavender glow. Label "Tap to start". |
| Connecting | `start()` until the room connects | Slow travelling highlight around the ring |
| Listening | Agent state `listening`; ring follows the **caller's** mic level | Ring breathes with the input level, cool ice-blue tint |
| Processing | Agent state `thinking` | Gentle inner swirl, no pulsing |
| Speaking | Agent state `speaking`; ring follows the **agent's** audio level | Lavender ring expands with the voice level |
| Connecting to staff | Transfer status "Waiting for triage nurse", "Nurse accepted", "Fallback open" | Ring shifts to mint with a slow orbit; label names who is coming |
| Staff on the call | "Triage nurse joined", "Supervisor joined", "Staff microphone connected" | Solid mint ring, small person badge |
| Ended / error | Disconnected, or failed start | Ring fades to grey; a message explains what happened |

- A visible text label under the orb always names the state (English or Hindi), and `aria-live` announces state changes. Colour and motion are never the only signal.
- **Reduced motion** (`prefers-reduced-motion`): no animation. The ring changes only colour and thickness in steps, and the label carries the state.
- **Performance:** one `requestAnimationFrame` loop with no re-render per frame. Levels go into CSS variables, and the loop pauses when the tab is hidden.

## 4. Screens

### Patient (`/`), mobile-first
```
[Vocura]                          [EN | हिन्दी]
          ( luminous orb )
          Listening…
 ┌ caption card: large text, live ─────────────┐
 └ "show full transcript" opens a bottom sheet ┘
 [● Identity: not verified] [● Registration] [● Staff: —]
 [ mic ▾ ]   [  Start call / End call  ]   [ ⓘ ]
 "Before you call" sheet: synthetic name, visit type, clinic, date, time
```
- One large primary button, with the language switch before the call starts (locked during the call, as today).
- The status chips show only what the APIs return: the identification panel's state, `registry_mode` and transfer status. No invented verification state.
- The long instruction paragraph becomes three short "You can say…" suggestion chips that **display** phrases. They don't send anything.
- On desktop, the orb stays centred, and the patient identification panel (`PatientRegistry`, with its verification code flow) moves to a right-hand card.

### Staff and supervisor (`/staff`), desktop
```
┌ Midnight sidebar ─┐┌ top bar: user · role · stream: ● Live ────────┐
│ Overview          ││ Overview: [Active calls n] [Open handoffs n]   │
│ Calls & handoffs  ││          [Urgent n] [Today's visits n]          │
│ Appointments      ││ ┌ Escalation queue (priority) ┐┌ Active calls ┐│
│ Visit desk        ││ │ urgent cards first           ││ stage, lang  ││
│ Registry          ││ └──────────────────────────────┘└──────────────┘│
│ Verification      ││ Selected call → timeline drawer (right side)    │
│ Records           │└─────────────────────────────────────────────────┘
│ Coverage*  Guides*│  * supervisor only, as today
└───────────────────┘
```
- The existing modules move unchanged into views selected by the sidebar (hash routes, so no server routing change). Each module keeps its own fetching and role checks.
- The overview counts come from data already on screen: handoffs, active calls and SSE rows. Nothing is mocked.
- **Each call card has an action area** that holds `Accept and join` today and leaves room for `Listen live`, `Join call` and `Takeover` later. Those buttons appear only when their capability exists; no inactive placeholder buttons.
- Tables get sticky headers, compact density and status pills. The visit status buttons stay inline.

### Triage nurse (`/staff`, role `triage_nurse`)
- One focused column, no sidebar.
- Each card shows:
  - an **Urgent** banner: red band, icon and the word, never colour alone;
  - a live time-since-request counter, taken from the handoff's own history timestamp;
  - the reason, the summary and the context lines;
  - the takeover stage as a stepper: Queued → Alert delivered → Accepted → Joining → Joined (or Failed or timed out);
  - an extra-large `Accept and join` button.
- When connected, a sticky "On call with caller" bar shows the mic state and `Leave staff call`.
- Optional, off by default: a browser title flash or tone when a new urgent card arrives. It's new behaviour, so it needs your decision.

## 5. Accessibility and responsiveness
- WCAG 2.1 AA contrast. Visible 3 px focus rings. Targets at least 44 px. Landmarks and skip link. `lang="hi"` on Hindi text.
- Every status is text plus an icon. `aria-live` covers captions, orb state and queue changes.
- Breakpoints: patient at 360, 768 and 1200 px. On staff screens below 1024 px, the sidebar becomes a top menu and the panels stack.
- Reduced motion is respected everywhere, including the orb, shimmer and drawer transitions.

## 6. Engineering approach
- **No new runtime dependencies.** React 19, TypeScript, livekit-client and Vite stay. The icons are a small inline SVG set.
- **Logic stays as it is:**
  - `Patient()` and `Handoffs()` are split into files: call logic in a `useReceptionCall` hook (the existing code, moved), presentation in new components.
  - `takeoverStage`, `grantRoom`, queue hold and the SSE cursor handling stay byte-for-byte where possible.
- **The browser tests rely on these, so they're kept:** accessible names `Start voice call`, `End call`, `Accept and join`, `Resolve fallback`, `Leave staff call`, `Timeline <id>`; the heading `My triage queue`; the `Call language` label (the segmented control keeps that accessible name); the label texts of all forms; `role=status` and `role=alert` usage; `#patient-identity`; and `data-stage`/`data-call`.
- **Verification on every step:**
  - `npm run build` (tsc and vite).
  - The browser scripts that run without LiveKit: `timeline.mjs`, `check_registry.mjs`, `takeover-binding.mjs` with synthetic responses.
  - Screenshots at 360, 768 and 1440 px, plus reduced-motion and keyboard-only passes.
  - The live voice browser check (`check.mjs`) needs the LiveKit stack, which this machine can't run. It will be labelled NOT RUN.

## 7. Delivery plan
1. **Prototype (after this proposal is approved):** static, clickable HTML mockups of the patient screen (with every orb state), the staff overview and the nurse queue, using synthetic data that's clearly labelled. Iterate there.
2. **Tokens, shell and orb** in the app: `tokens.css`, layout shell, `VoiceOrb` wired to real LiveKit events.
3. **Patient screen.**
4. **Staff shell, overview, and the other modules restyled.**
5. **Nurse view.**
6. **Regression and accessibility pass**, then a handoff note so Astra can merge with `integrate/pro-iron-consolidation`. No merge to `main` until it's reviewed and integrated.

Each step is a small commit on the feature branch, with a review per step.

## 8. Decisions needed
1. Approve the palette additions: the deep-lavender accent and the urgent, warning and OK colours.
2. A new-urgent alert for nurses (title flash or tone): yes or no.
3. Are the HTML prototypes from step 1 enough for approval, or do you also want rendered images for a pitch deck?
