# Vocura interface

## Claim and handoff

On `charan's-branch`, the UI pass covers `apps/web`, front office templates and static files in `services/hospital`, Chrome checks in `tests/browser` and this evidence. No change to the API, call protocol, model choices, authentication rules or database. Use synthetic data for verification.

## Design and behavior

- Patients need a direct starting point. One large call button, a short example call and lines a caller can tap introduce the phone service. Opening hours, departments, doctors and their next free time come from the same hospital records the receptionist uses. The emergency notice, automation disclosure and option to reach staff stay visible. Text size and language are chosen at the top and remembered. In the call, the example gives way to the live indicator, transcript, text fallback and call controls. The visit slip keeps its status and reference in normal flow, including at large text sizes.
- Reception staff need to identify the caller, the reason for contact and who owns the next step. The desktop navigation groups work by urgency and location. Compact navigation gives the call controls room on a phone. Keep one primary acceptance action per request. Listening and consultation remain available for other eligible calls. Acceptance, joining audio, confirming two-way communication and saving the outcome have distinct states.
- The queue and daily report refresh independently. Show the report update time and only include ended calls in recent outcomes. An active call can arrive before the daily count. In that case show that the totals are pending. Never estimate a total from the queue.
- The appointment book keeps time visible while stepping through doctors. Phones open to the list. The separate front office uses labelled rows at narrow widths and preserves the schedule scroll position on live refreshes. Tables and the schedule can scroll inside their own panes.
- Use `styles/tokens.css` for shared colors, `base.css` for controls, `patient.css` for the caller, and `staff.css` and `desk.css` for the console. The hospital has its own Docker build context. It keeps its own local DM Sans variable font and license in `services/hospital/static`. The browser app uses Anek Latin and Anek Devanagari, one family drawn for both scripts, so English and Hindi match in size and weight.
- Keep urgent states legible using text and color. Respect reduced motion. Use the keyboard to move between tabs, close overlays with Escape, and check focus returns to the triggering control. Check a long name and an unavailable feed before approving a new layout.

Design references included [NHS typography](https://service-manual.nhs.uk/design-system/styles/typography) for legibility, [Linear's interface redesign](https://linear.app/now/how-we-redesigned-the-linear-ui) for navigation hierarchy and [Carbon data tables](https://carbondesignsystem.com/components/data-table/usage/) for scanning dense records.

## Reproduce the interface checks

Use a separate local Docker Compose project and no existing databases. Install Chrome and run `npm ci` in `tests/browser`. Set `VOCURA_TEST_SECRET` to a fresh, long random test value and `VOCURA_MEDIA_IP` to a reachable private test adapter. Supply an empty env file to Compose. The disposable stack uses tmpfs PostgreSQL, synthetic logins, and passwordless demo access on loopback. Never apply these compose files to an existing environment.

```sh
docker compose -p vocura-ui-test --env-file <empty-file> -f tests/browser/recovery.compose.yaml -f tests/browser/interface.compose.yaml up -d --build --wait web
VOCURA_ISOLATED_URL=http://127.0.0.1:15173 VOCURA_ISOLATED_HOSPITAL=http://127.0.0.1:18100 node tests/browser/interface.mjs
docker compose -p vocura-ui-test --env-file <empty-file> -f tests/browser/recovery.compose.yaml -f tests/browser/interface.compose.yaml down
```

Replace `<empty-file>` with the path before running. The test expects seeded clinic sessions with multiple doctors, a patient visit and an open slot. A closed day triggers a search across the next eight dates. Missing coverage should fail visibly. The password form is a one-request UI fixture with synthetic input. Demo sign-in, navigation and queries use the running services. The test opens a new appointment form without submitting it.

## Verification and limits

- Chrome checked 24 screens or states at 320, 390, 768, 1024 and 1440 CSS pixels. The axe-core checks at 390 and 1440 reported zero violations for the selected WCAG A and AA rules. The suite also exercises the password reveal button, account menu return focus, appointment paging, patient drawer and keyboard navigation. An initial scan found low contrast, link naming, overflow and keyboard scrolling problems. The final run covered the actual built UI.
- The production web build, `desk.mjs`, `timeline.mjs`, `patient-orb.mjs` and 38 hospital tests passed locally. These include fixtures and simulated data. The web build retains a large JavaScript chunk warning. The registry failed while resolving the Node base image, so the local release build used the previously installed service images and the pinned font package. A clean Docker pull remains unverified.
- Isolated `recovery.mjs`, `paired-media.mjs`, `takeover-binding.mjs` and `live-supervision.mjs` used Chrome, LiveKit and synthetic audio. These covered microphone denial, text escalation, caller selection, real two-way test tones, monitoring, takeover, mute, requeue, reconnection and resolution. The supervision run also used the local worker and text turns. Human confirmation was simulated. The last visual reporting adjustment received a separate compiled-browser handoff check.
- This pass did not measure recognition, patient comprehension, network performance or clinical outcomes. Before rollout test on physical phones, Safari and Firefox, with screen readers, different zoom levels, native Hindi speakers and reception staff during simulated busy shifts. Automated checks alone cannot establish accessibility or clinical readiness.
