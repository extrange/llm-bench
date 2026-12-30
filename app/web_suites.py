from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import models

BASE_MANIFEST = {
    "reasoning_effort": "high",
    "max_turns": 120,
    "context_window": 131072,
    "max_output_tokens": 32768,
}

SMOKE_TASKS = [
    {
        "slug": "coffee-roastery-landing",
        "name": "Ember & Oak coffee roastery landing",
        "timeout_seconds": 1200,
        "prompt": """Build a landing page for Ember & Oak, a small-batch coffee roastery in a converted timber warehouse.

Audience and goal: local coffee drinkers and cafe owners; motivate them to visit the roastery or join the subscription list.

Required content:
- Hero with name, short positioning line, address, opening hours, and primary CTA "Plan your visit".
- Three signature blends: Midnight Ember — $18, notes cocoa, cherry, cedar; Oak & Honey — $17, honey, almond, citrus; Daybreak — $16, jasmine, peach, vanilla.
- A short "Our roasting story" section.
- Upcoming cupping events: "Pour-over basics" on 10 Jan at 10:00; "Cupping lab" on 24 Jan at 11:00.
- Newsletter signup with email validation, inline error, and visible success state.
- Address: 14 Kiln Lane. Hours: Mon–Sat 07:00–17:00, Sun 08:00–14:00.

Required behavior:
- Responsive navigation (desktop links, accessible mobile menu).
- Newsletter form validation and keyboard operation.
- Must work well at 390px and 1440px widths; semantic landmarks, visible focus states, sufficient contrast.

Brand direction: warm, tactile, crafted, editorial typography, earthy palette. Use self-created CSS/SVG visuals; avoid generic SaaS gradients and stock-photo clichés. Use polished realistic copy, not lorem ipsum or placeholder images.""",
    },
    {
        "slug": "pomodoro-focus-timer",
        "name": "Quiet Hours focus timer",
        "timeout_seconds": 1200,
        "prompt": """Build a single-page focus timer app for Quiet Hours, a calm productivity tool.

Required content and behavior:
- Three modes: Focus 25 min, Short break 5 min, Long break 15 min.
- Start/pause, reset, and skip-to-next controls.
- A clear circular progress indicator showing remaining time; active mode is prominently labelled.
- Track completed focus sessions today and persist the count plus current mode/timer preferences in localStorage; restore them on reload.
- Update document.title with the remaining time while running; restore the normal title when paused or stopped.
- Keyboard-operable controls with visible focus, accessible names, and status announcements for mode/state changes.
- Respect prefers-reduced-motion for visual transitions.
- Responsive, centered layout usable at 390px and 1440px widths.

Brand direction: calm, minimal, soft light palette, subtle motion, no clutter or gamified pressure. Use polished realistic copy and no placeholders. No backend and no browser notification permission required.""",
    },
]

CORE_TASKS = [
    {
        "slug": "houseplant-shop-catalog",
        "name": "Foliage & Form plant shop catalog",
        "timeout_seconds": 1800,
        "prompt": """Build a small online storefront for Foliage & Form, a neighborhood houseplant shop.

Required content:
- A catalog of 12 plants. Use this exact data (id, name, category, price USD, light, petSafe):
  p1 Monstera Deliciosa, Statement Plants, 42, Bright indirect, false
  p2 Bird of Paradise, Statement Plants, 58, Bright direct, false
  p3 Snake Plant Laurentii, Low Light, 24, Low to bright, false
  p4 ZZ Plant, Low Light, 28, Low to bright, false
  p5 Parlor Palm, Pet Safe, 26, Medium indirect, true
  p6 Calathea Orbifolia, Pet Safe, 38, Medium indirect, true
  p7 Spider Plant, Pet Safe, 18, Bright indirect, true
  p8 String of Pearls, Succulents, 16, Bright direct, false
  p9 Echeveria Blue Atoll, Succulents, 14, Bright direct, false
  p10 Aloe Vera, Succulents, 19, Bright direct, false
  p11 Fiddle Leaf Fig, Statement Plants, 64, Bright indirect, false
  p12 Peperomia Watermelon, Pet Safe, 22, Medium indirect, true
- Include a short shop intro and a care-tips note.

Required behavior:
- Search by plant name; filter by category; sort by name or price.
- Product quick-view dialog with image/illustration, light and pet-safety details, and Add to cart.
- Cart drawer showing quantities, remove controls, subtotal and total; persist the cart in localStorage.
- Clear empty states for no search matches and an empty cart.
- Dialog/drawer focus management, Escape to close, accessible labels, keyboard operation.
- Responsive product grid and usable header/cart at 390px and 1440px.

Brand direction: fresh, friendly, botanical, warm cream and deep green; use self-created CSS/SVG plant illustrations. Avoid generic ecommerce template styling, lorem ipsum, or placeholder imagery. Client-side only; no backend or external runtime assets.""",
    },
    {
        "slug": "city-transit-dashboard",
        "name": "Metrolink transit operations dashboard",
        "timeout_seconds": 1800,
        "prompt": """Build an operations dashboard for the Metrolink Transit Authority.

Use this exact route dataset; each route has metrics for the last 7, 30, and 90 days as [ridership, onTimePercent, cancellations]:
- R1 Harbor Line, Rail: 7d [48200, 91.2, 14], 30d [201500, 89.8, 61], 90d [588000, 90.4, 172]
- R2 Riverside Loop, Bus: 7d [31100, 84.5, 27], 30d [132000, 85.1, 109], 90d [391000, 84.0, 332]
- R3 Northgate Express, Bus: 7d [22800, 94.0, 6], 30d [96300, 93.2, 24], 90d [280500, 92.7, 81]
- R4 Market Street Tram, Rail: 7d [39700, 88.4, 19], 30d [168200, 87.9, 74], 90d [498000, 88.1, 221]
- R5 Hilltop Connector, Bus: 7d [15400, 79.6, 33], 30d [65100, 80.2, 128], 90d [192000, 79.9, 384]
- R6 Airport Shuttle, Bus: 7d [18900, 96.1, 2], 30d [80100, 95.8, 8], 90d [238500, 95.4, 27]

Required content and behavior:
- Period selector (Last 7 / 30 / 90 days) and mode filter (All / Rail / Bus) that update everything below.
- KPI cards for total ridership, average on-time percentage, and total cancellations for the current filtered selection.
- Sortable route table (name, mode, ridership, on-time, cancellations) with accessible sort controls and a clear sort direction indicator.
- A bar chart comparing ridership by route for the selected period, updating with filters; include text labels or values so color is not the only encoding.
- Route detail drawer or panel showing the selected route's metrics across all three periods.
- Responsive layout usable at 390px and 1440px; keyboard operable controls; visible focus.

Brand direction: civic, calm, trustworthy, clear data hierarchy; avoid flashy startup-dashboard styling and decorative noise. Use polished realistic labels, no placeholders. Client-side only with the inline data; no backend or external runtime assets.""",
    },
    {
        "slug": "studio-class-booking",
        "name": "Juniper Movement Studio booking flow",
        "timeout_seconds": 1800,
        "prompt": """Build a multi-step class booking flow for Juniper Movement Studio.

Use these exact class options:
- Morning Flow — Mon 07:30, Maya Chen, 45 min, $18, All levels
- Strength Foundations — Mon 18:00, Theo Alvarez, 50 min, $22, Beginner
- Evening Restore — Wed 19:00, Priya Nair, 60 min, $20, All levels
- Core & Mobility — Thu 17:30, Maya Chen, 50 min, $22, Intermediate
- Weekend Stretch — Sat 09:00, Theo Alvarez, 45 min, $18, All levels

Required flow:
1. Choose a class from visual cards showing day/time, instructor, duration, price and level.
2. Choose a session date from three upcoming dates for that class (generate three sensible upcoming dates from the class day).
3. Enter full name and email (validate both; show a clear error summary and inline errors), plus optional phone.
4. Review all selections and details, then confirm.
5. Show a confirmation screen with a generated booking reference like JM-XXXXXX and a "Book another class" action that resets the flow.

Required behavior:
- Persistent step indicator; Back/Next controls with sensible disabled/validation states.
- Preserve selections when navigating back and forth between steps.
- Keyboard operable, visible focus, focus moved to step heading on step change, accessible error messages.
- Responsive usable layout at 390px and 1440px.

Brand direction: calm, airy, warm neutrals, gentle movement-inspired accents; avoid aggressive gym clichés. Use polished realistic copy. Client-side only; no backend or external runtime assets.""",
    },
    {
        "slug": "permit-application-form",
        "name": "City of Riverbend solar permit form",
        "timeout_seconds": 1800,
        "prompt": """Build a residential Solar & Battery Permit application for the fictional City of Riverbend.

Required content and flow:
1. Applicant: full name, email, phone.
2. Property: street address, postal code, dwelling type (Detached house, Semi-detached, Townhouse), owner confirmation checkbox.
3. Project: system size in kW (number 1–25), battery storage yes/no, installer licence number, preferred install date, and a document readiness checklist (site plan ready, electrical diagram ready, homeowner consent ready).
4. Review: summarize every answer with links to edit each section.
5. Confirmation: generate a receipt number like RB-2026-##### and offer "Start another application".

Required behavior:
- Inline validation and an accessible error summary at the top that links to invalid fields when attempting to continue/submit.
- Save draft answers to localStorage and restore them on reload; clear them after successful submission.
- Step progress, Back/Next controls, and focus management when changing steps.
- Plain-language guidance, no dark patterns, no fake legal claims.
- Responsive at 390px and 1440px; keyboard operable; visible focus; accessible labels and error messages.

Brand direction: civic, clear, calm and trustworthy; restrained color, readable typography, generous form spacing. Client-side only; submission is mocked. No external runtime assets.""",
    },
    {
        "slug": "architecture-studio-portfolio",
        "name": "Fable & Frame architecture portfolio",
        "timeout_seconds": 1800,
        "prompt": """Build a portfolio site for Fable & Frame, a five-person residential architecture studio.

Required content:
- Hero with a concise studio statement about thoughtful homes in difficult landscapes.
- Six selected projects: "Cedar Courtyard" (Portland, 2025, Residential), "Tide House" (Astoria, 2024, Residential), "Lantern Library" (Bend, 2024, Civic), "Old Mill Studios" (Eugene, 2023, Adaptive Reuse), "Ridge Cabin" (Mount Hood, 2025, Residential), "Moss School" (Salem, 2022, Civic).
- Filter projects by category (All, Residential, Civic, Adaptive Reuse).
- Project detail overlay or view showing location, year, category, a longer description you write, and a larger visual composition.
- About section with three team members (name, role, one-line bio) and a contact form (name, email, project location, message) with validation and a visible success state.

Required behavior:
- Strong typographic hierarchy and a distinctive editorial grid; responsive at 390px and 1440px.
- Accessible modal/detail view with focus management and Escape to close; keyboard-operable filters and form.
- Use self-created CSS/SVG architectural compositions or abstract visuals; no stock photos or external images.

Brand direction: refined, quiet, material, confident; generous whitespace; restrained earthy palette. Avoid generic portfolio templates and lorem ipsum. Use polished realistic copy. Client-side only; no external runtime assets.""",
    },
    {
        "slug": "team-expense-splitter",
        "name": "Rally team expense splitter",
        "timeout_seconds": 1800,
        "prompt": """Build a client-side expense splitter for Rally, a small running club planning a weekend trip.

Required content and behavior:
- Add an expense with description, amount, payer (select from 3–4 editable participant names), and which participants share it (checkboxes; all participants by default).
- List expenses with edit/delete actions; show total spent.
- Calculate each participant's net balance (paid minus share) and display who owes whom with a minimal set of settle-up transfers.
- Allow adding/removing participants (at least 2 must remain); removing a participant reconciles or removes their expenses with a clear confirmation.
- Persist participants and expenses in localStorage; load a sensible demo trip on first visit.
- Currency formatting, validation for positive amounts and required description, empty states, keyboard accessible controls.

Required behavior:
- Clear summary cards and a readable breakdown table; responsive at 390px and 1440px.
- No backend; all math client-side and correct (handle cent rounding consistently).

Brand direction: energetic but clean, friendly, outdoorsy, with bold numerals and a warm accent palette. Avoid spreadsheet-like clutter; make the settlement summary instantly understandable. Use polished copy and no placeholders. Client-side only.""",
    },
]

CREATIVE_TASKS = [
    {
        "slug": "synth-museum-editorial",
        "name": "Museum of Lost Synthesis editorial site",
        "timeout_seconds": 1800,
        "prompt": """Build an editorial microsite for the Museum of Lost Synthesis, a fictional museum of vintage electronic instruments.

Required content:
- Editorial hero and a short mission statement.
- Six exhibits with era, category and a one-line description you write: Moog Modular 55 (1969, Modular), EMS VCS3 (1969, Modular), Buchla 200 (1970, Modular), Korg MS-20 (1978, Analog), Fairlight CMI (1979, Sampler), Roland TB-303 (1981, Analog).
- Filter exhibits by era (1960s, 1970s, 1980s) and category (Modular, Analog, Sampler).
- Exhibit detail panel or modal expanding the description, with a visual generated in CSS/SVG.
- Visit information (hours, address, admission) and a simple ticket-interest form with email validation and success state.

Required behavior:
- Expressive typography, editorial composition, subtle motion; respect prefers-reduced-motion.
- Filter state clearly visible; keyboard-accessible cards/filters/detail view and form.
- Responsive at 390px and 1440px; semantic headings and sufficient contrast.

Brand direction: nostalgic, technical, playful, museum-quality; think printed synth manuals and laboratory instruments; avoid generic dark neon synthwave clichés. Use self-created CSS/SVG artwork; no external images or runtime assets. Polished copy, no placeholders. Client-side only.""",
    },
    {
        "slug": "localhost-conf-microsite",
        "name": "Localhost Conf 2026 microsite",
        "timeout_seconds": 1800,
        "prompt": """Build a single-page conference site for Localhost Conf 2026, a two-day, two-track community developer conference.

Required content:
- Hero with dates (14–15 May 2026), venue ("The Foundry, Portland"), and a prominent ticket CTA.
- Schedule with 8 sessions. Use this exact data:
  Day 1 — Frontend track: 09:30 "Rendering the Unrenderable" (Samira Okafor); 11:00 "CSS Is a Design Tool" (Lena Voss). Systems track: 09:30 "Boring Databases Win" (Marcus Li); 11:00 "Your Build Is Too Slow" (Priya Raman).
  Day 2 — Frontend track: 09:30 "Forms Without Fear" (Jonah Park); 11:00 "Accessibility as Craft" (Aisha Bello). Craft track: 09:30 "Designing for Trust" (Elena Márquez); 11:00 "The Thirty-Minute Prototype" (Tom Ito).
- Filter schedule by day (All, Day 1, Day 2), track (All, Frontend, Systems, Craft), and a text search across titles/speakers.
- Session detail modal with a short abstract you write.
- Speaker grid and a ticket section with two tiers (Community $120, Full $240) and a registration form (name, email, ticket type) with validation and success state.

Required behavior:
- Distinctive schedule layout that works at 390px and 1440px; clear empty state when filters match nothing.
- Accessible modal focus handling and Escape; keyboard accessible filters/form; visible focus.

Brand direction: bold editorial typography, warm off-white with one vivid accent, community-zine energy; avoid generic AI-startup gradients and stock photography. Use CSS/SVG decoration. Polished copy; no placeholders. Client-side only.""",
    },
    {
        "slug": "generative-art-toy",
        "name": "Tidal Loom generative art toy",
        "timeout_seconds": 1800,
        "prompt": """Build an interactive generative art toy called Tidal Loom.

Required content and behavior:
- Render abstract tidal line/flow artwork to a canvas or SVG that responds live to controls.
- Controls: palette (Tidepool, Ember, Mono, Aurora), density slider (1–10), symmetry (1, 2, 4, 6), motion toggle, pause/play, and "New seed".
- Each generation is deterministic from a visible seed value and the current parameters; display the seed and a brief textual description of the current configuration.
- Clicking or tapping the artwork generates a new seed; "Reset" restores default parameters and seed.
- Start paused when prefers-reduced-motion is set; pause when the tab is hidden.
- Keyboard operable controls with accessible labels and visible focus; responsive canvas/SVG that stays usable at 390px and 1440px.
- Keep the UI uncluttered and let the artwork dominate.

Brand direction: meditative, luminous, modern, slightly retro-digital; smooth flows and rhythmic symmetric patterns rather than noisy random particles. Avoid neon chaos and control-panel clutter. Use polished microcopy. Client-side only; no external runtime assets.""",
    },
    {
        "slug": "api-reference-docs",
        "name": "Tidewater API reference docs",
        "timeout_seconds": 1800,
        "prompt": """Build a documentation/reference site for the fictional Tidewater API, which exposes coastal sensor readings.

Required content:
- Sidebar sections: Overview, Authentication, Sensors, Readings, Alerts, Errors, with nested endpoint links.
- Overview explaining the base URL `https://api.tidewater.example/v1` and JSON responses.
- Authentication section describing bearer API keys (fictional example only).
- Endpoint sections with method badges, parameters, sample requests and responses in code blocks:
  - GET /sensors
  - GET /sensors/{id}/readings?from=&to=
  - POST /alerts
- Include realistic JSON examples and at least two curl examples you write.
- Errors section with a table for 400, 401, 404, 429, 503.
- Copy buttons on code blocks with visible "Copied" feedback.
- Search input that filters the visible endpoint/section list and highlights matches.
- Active section highlighted in the sidebar as the user scrolls; clicking navigates smoothly.

Required behavior:
- Responsive: sidebar becomes an accessible drawer on narrow screens; readable at 390px and 1440px.
- Keyboard accessible nav, search, copy buttons; visible focus; semantic landmarks.

Brand direction: technical, maritime, precise, calm; crisp typography, subtle blue/teal accents, dashboards-of-the-sea vibe without being decorative. Use polished documentation copy; no lorem ipsum. Client-side only; no external runtime assets.""",
    },
    {
        "slug": "bike-configurator",
        "name": "Northwind Cycles Wanderer configurator",
        "timeout_seconds": 1800,
        "prompt": """Build a bike configurator for Northwind Cycles' commuter model, the Wanderer.

Required options and prices (USD):
- Frame size: S, M, L, XL — $0 each.
- Frame colour: Moss Green, Dusk Blue, Clay, Graphite — $0 each.
- Drivetrain: 1x9 — $0; 1x11 — $250; Internal gear hub — $400.
- Wheels: Alloy 700c — $0; Carbon 700c — $600.
- Accessories (checkboxes): Fenders $65; Rear rack $85; Front light $35; Kickstand $25; Belt drive $120.

Required behavior:
- A live SVG/CSS bicycle preview that reflects frame colour, wheel upgrade, and selected accessories (fenders, rack, light, kickstand visible at least); belt drive can be shown via a badge or drivetrain detail.
- Itemized price summary and running total that update live.
- Compatibility rule: Belt drive requires the Internal gear hub drivetrain. If selected with another drivetrain, show a clear warning, mark the configuration invalid, and disable the "Save configuration" action until fixed; changing drivetrain to Internal gear hub resolves it.
- Save the configuration to localStorage and restore it on reload; Reset returns to default options.
- A "Summary" view/panel listing all selections and the total, ready for handoff to a shop.
- Keyboard accessible controls, visible focus, responsive at 390px and 1440px.

Brand direction: practical, crafted, outdoors, warm; clear product UI with mechanical details, not a car-salesman upsell. Use polished copy; no placeholders. Client-side only; no external runtime assets.""",
    },
]


SUITES: list[dict[str, Any]] = [
    {
        "name": "web-design-smoke",
        "version": 1,
        "description": "Two fast agentic web tasks for smoke-testing a new model/recipe and the artifact/rating pipeline.",
        "manifest": {**BASE_MANIFEST},
        "tasks": SMOKE_TASKS,
    },
    {
        "name": "web-design-core",
        "version": 1,
        "description": "Balanced six-task agentic web design suite: landing, catalog, data dashboard, booking flow, public form, portfolio.",
        "manifest": {**BASE_MANIFEST},
        "tasks": CORE_TASKS,
    },
    {
        "name": "web-design-creative",
        "version": 1,
        "description": "Five-task agentic suite emphasising expressive editorial design, creative coding, docs IA, and configurator UX.",
        "manifest": {**BASE_MANIFEST},
        "tasks": CREATIVE_TASKS,
    },
]


def seed_builtin_web_suites(session: Session) -> None:
    changed = False
    for spec in SUITES:
        suite = session.scalar(
            select(models.Suite).where(
                models.Suite.name == spec["name"], models.Suite.version == spec["version"]
            )
        )
        if suite is None:
            suite = models.Suite(
                name=spec["name"],
                version=spec["version"],
                runner_type="agentic",
                description=spec["description"],
                manifest=spec["manifest"],
            )
            session.add(suite)
            session.flush()
            changed = True
        existing_ids = set(
            session.scalars(
                select(models.SuiteTask.task_id).where(models.SuiteTask.suite_id == suite.id)
            )
        )
        for position, task_spec in enumerate(spec["tasks"]):
            task = session.scalar(
                select(models.Task).where(
                    models.Task.task_key == task_spec["slug"], models.Task.revision == 1
                )
            )
            if task is None:
                task = models.Task(
                    task_key=task_spec["slug"],
                    revision=1,
                    slug=task_spec["slug"],
                    name=task_spec["name"],
                    prompt=task_spec["prompt"],
                    config={
                        "timeout_seconds": task_spec.get("timeout_seconds", 1800),
                        "max_turns": 120,
                    },
                )
                session.add(task)
                session.flush()
                changed = True
            if task.id not in existing_ids:
                session.add(
                    models.SuiteTask(suite_id=suite.id, task_id=task.id, position=position)
                )
                existing_ids.add(task.id)
                changed = True
    if changed:
        session.commit()
