# Group 3 Presentation Guide

**Deck:** `Group3_Presentation.pptx` (12 slides, speaker notes on every slide)
**Brief:** Task 5 — 10-minute presentation with a demonstration of a clickable prototype or working demo, **in which every member speaks** (8 marks).
**Audience:** Lecturer, the rest of the class, and a panel if one is present.
**Group:** Rutto Kiprop Caleb (M1) · John Victor (M2) · Victor Anasi (M3) · Richard Mugo Njuguna (M4)

**Registration numbers (as shown on slide 1):** John Victor — CT206/124736/25 (to be confirmed) · Richard Mugo Njuguna — Not supplied — to be provided by the lecturer.

---

## 1. Running order (10 minutes exactly)

| Time | Slide | Speaker | Content |
| --- | --- | --- | --- |
| 0:00 – 0:30 | 1 | **Caleb** | Title, team introductions, roadmap |
| 0:30 – 1:15 | 2 | **Caleb** | Problem, solution, stakeholders, module scope |
| 1:15 – 1:45 | 3 | **Caleb** | Functional and measurable non-functional requirements |
| 1:45 – 2:30 | 4 | **John** | Why Scrum, backlog, three sprints, risk register |
| 2:30 – 3:15 | 5 | **John** | Layered architecture, Facade pattern |
| 3:15 – 4:00 | 6 | **Victor** | Use case and domain class models |
| 4:00 – 4:45 | 7 | **Victor** | Sequence diagram and order lifecycle state diagram |
| 4:45 – 5:15 | 8 | **Richard** | Test plan, 12 unit cases + ST-01..ST-03 |
| 5:15 – 5:45 | 9 | **Richard** | Effort estimate, configuration management, assumptions |
| 5:45 – 8:30 | 10 | **Caleb** leads; **John** steps 3–4, **Victor** steps 5–6, **Richard** step 7 | **Live demo** |
| 8:30 – 9:15 | 11 | **All** | One contribution sentence each, status, next step |
| 9:15 – 10:00 | 12 | **All** | Questions |

**Every member speaks:** Caleb (slides 1–3 + demo lead and steps 1–2), John (4–5 + demo steps 3–4), Victor (6–7 + demo steps 5–6), Richard (8–9 + demo step 7), all on slides 11–12.

> The **speaker notes** are short prompts timed at roughly 100–130 wpm, not a word-for-word script. Print the notes pages if you want hard copies.

---

## 2. Five-minute rehearsal checklist

- [ ] Open the deck in **PresenterView / Notes** so the speaker notes are visible.
- [ ] Practise the first 45 seconds until it is smooth — that sets the tone.
- [ ] Time the demo separately; it must fit in **2 min 45 sec**. If running late, skip **step 7 only** — Victor must speak in steps 5–6.
- [ ] Agree who advances slides. One person only (Caleb), so there is no overlap.
- [ ] Agree the hand-off cue: each speaker ends with "...and that leads me to John / Victor / Richard."
- [ ] Decide who answers which Q&A area (see §5) — but **anyone must be able to answer anything**.
- [ ] Check that the contribution-log hours are filled in; the log is attached for signature and individual marks depend on it. Blank signature cells are completed on the printed copy.

---

## 3. Technical setup for the demo

1. Start VS Code Live Server in `prototype/` → it serves `http://127.0.0.1:5500`.
2. Open Chrome at that URL, full-screen, zoom 100%, notifications off.
3. **Clear/reset prototype data FIRST** (Profile → Reset prototype data) so the seed orders match the slides. If no student session is reachable, clear site data for `127.0.0.1:5500` and reload, then reset.
4. **Then** sign in with **"Use demo student account"** — Amina Jelimo Kipchoge / CT202/128904/25 / demo1234 — so the dashboard is ready.
5. Have `presentation/backup-screenshots/` (19 images: 15 student + 4 admin) open in a second window as a fallback.
6. Bring the deck on a USB as well as emailing it to yourselves — never rely on one device.
7. If a panel is present, face the panel for the intro and conclusion, and the class for the demo.

### Demo click path (slide 10)

| # | Speaker | Action | What to say |
| --- | --- | --- | --- |
| 1 | Caleb | Submit the empty login form, then click **Use demo student account** (Amina Jelimo Kipchoge / CT202/128904/25 / demo1234) | "Field-level errors come from the same validation functions the unit tests cover." |
| 2 | Caleb | Dashboard → Menu → search `pilau` → filter **Lunch** | "Live search and category filtering over real menu data from `data.js`." |
| 3 | John | Add **Ugali, Sukuma & Beef** and **Passion Juice**; open cart; use `+` once | "Cart badge, line totals and the 20-per-item cap — all calculated client-side." |
| 4 | John | Checkout: slot **13:00**, payment **M-Pesa**, phone `0712345678`, **Place order** | "Invalid Kenyan numbers are rejected here before an order is created." |
| 5 | Victor | Watch the STK-push spinner resolve into the success modal with order code | "The mock gateway confirms in ~1.5 s; in production this is the Daraja callback." |
| 6 | Victor | Open the order → **Demo: mark Preparing** → check Cancel disappears | "M-Pesa success already made the order **Paid**, so the button advances to Preparing. Cancellation is legal only from Placed or Paid." |
| 7 | Richard | My Orders → **Reorder** → Profile → Privacy notice | "Order history, reordering, notification switches and the data-protection notice." |

**Admin aside (only if asked):** the catering-manager console is reached by typing the admin credentials in the normal sign-in form — there is no admin button or credential hint on screen. Access is role-based; server-side 403 enforcement is pending in Member 2's backend. See `ADMIN_GUIDE.md` and API contract §8.

**Closing line for the demo:** "That is a complete order, from login to collection, running in the browser with no backend — which is why the published API contract matters for Member 2's integration."

---

## 4. Handling the room

- **To the lecturer:** signal that you are aware of the marking criteria — mention correctness, traceability and the contribution log explicitly on slide 11.
- **To the class:** keep the demo concrete. Students relate to the lunch queue, so start there, not with UML.
- **To a panel:** they will likely ask *why* choices were made, not *what* you built. Have the justifications ready (Scrum because of evolving requirements; Facade because of three gateways; layered architecture for testability).
- **If someone interrupts with a question mid-talk:** "Good question — I'll cover that in two slides, and we'll come back to it in Q&A." Then actually come back to it.
- **If you lose your place:** glance at the slide title, then say "So the key point here is..." and use the first bullet. Never apologise or narrate your confusion.
- **Never read the notes as a script** — they are short prompts and a safety net, not text to recite.

---

## 5. Anticipated questions and short answers

| Question | Short answer |
| --- | --- |
| Why Scrum instead of incremental development? | The catering manager needed to see and correct working software every two weeks. Sprint reviews give that loop; the results domain of Group 2 is better specified upfront. |
| Why the Facade pattern? | Required by our brief, and we genuinely have three payment backends behind one operation. A new provider means a new adapter, not a UI change. |
| Where is the real M-Pesa code? | The gateways are mocks; `PaymentFacade` is the intentional seam. The API contract and sequence diagram specify where the Daraja callback lands. No credentials are hard-coded. |
| How do you stop a student cancelling a meal already being cooked? | `canTransition()` in `core.js` allows cancellation only from `Placed` or `Paid`; the UI hides the button and the server must enforce the same rule. |
| Who calculates prices? | The server. The cart sends only `meal_id` and `quantity`, so totals cannot be tampered with. |
| What if status polling times out? | Clear failure/timeout message, cart preserved, student can retry or pay at the counter. |
| How do you know it works? | 12 unit test cases pass in Node, plus system checks ST-01..ST-03; the demo showed the same rules in the browser. |
| What about data protection? | Browser-only in the prototype; production needs hashed passwords, TLS, role-based access and the data-subject rights in the Kenya Data Protection Act, 2019 — all in the SRS and the privacy notice in the profile. |
| Is every member represented in the work? | Yes — the contribution log is attached for signature (blank signature cells to be completed on the printed copy); each member also owns a defined Q&A area. |
| Can the catering manager monitor or change the data? | Yes. The console has four tabs — **Overview, Registered users, Menu catalogue and All orders** — and is reached by typing the admin credentials in the normal sign-in form, not a hidden shortcut. `ADMIN_GUIDE.md` documents it; API contract §8 defines the endpoints for Member 2. |
| Is there a developer backdoor into student accounts? | No UI shortcut exists. The demo credentials are demo-only and seeded in the browser prototype (`localStorage`); there is no admin button or credential hint on screen. Production requires server-side role checks returning `403 Forbidden` for non-admins (API contract §8) — that enforcement is pending in Member 2's backend. |
| What is still outstanding? | The backend and server-side role enforcement. The API contract is published so Member 2 can integrate it without changing the finished interface. |

**Q&A rule:** whoever is asked answers in under 30 seconds, then passes to the owner of that section if more detail is needed. If you do not know, say "that's in the SRS / API contract" and point to it — never guess.

---

## 6. Files supporting the presentation

| File | Purpose |
| --- | --- |
| `presentation/Group3_Presentation.pptx` | The 12-slide deck with speaker notes |
| `presentation/PRESENTATION_GUIDE.md` | This guide |
| `presentation/backup-screenshots/` | 19 fallback screenshots (15 student + 4 admin) if the demo fails |
| `API_CONTRACT.md` | Evidence of integration planning (share with Member 2 and the panel) |
| `ADMIN_GUIDE.md` | Admin access instructions, capabilities and storage keys |
| `prototype/` | The working demo (student interface + catering-manager console) |
| `diagrams/rendered/` | The seven UML diagrams used in slides 5–7 |
| `testing/unit/order-core.test.js` | The 12 passing unit test cases (plus system checks ST-01..ST-03) |
| `report/` | SRS, backlog, risk register, test plan, effort estimate (contribution log attached for signature; blank signature cells to be completed on the printed copy) |
