# 01: Master brief

## The one sentence

**Strata is the memory of a construction site.** It hears the decisions people make on calls, reads the photos and paperwork the site already produces, notices when any of it disagrees with the plan, and gets the right person to fix it, with proof.

The close line, already used by the team, must stay: **"The site moved on. Now the records can too."**

## Who is in the room

The audience is Kaya AI's leadership. Confirm the current titles on usekaya.ai's team page before you name anyone on a slide; as of December 2026:
- **Ojonimi Bako**, Co-founder and CEO. More than 20 years in Fortune 500 companies, over 50 construction projects, and earlier involvement with Indus.AI, which Procore acquired.
  - Cares about whether a superintendent would actually use this, and whether owners and GCs pay.
- **Nick Selz**, President and Co-founder, in the COO-type seat. 11 years at Google and YouTube.
  - Cares about adoption, rollout and the size of the business.
- **Mukesh Jain**, CTO. Led science and engineering for Amazon's Rufus assistant, and scaled Amazon's knowledge graph from 10M to over 10B entities.
  - Cares about whether it's credible, how it avoids making things up, and what stays a human decision.
  - He will not want tech slides in the pitch, but every claim must survive his questions afterwards.

About Kaya: supply chain and procurement for mission-critical infrastructure, with **data centres** as the lead vertical. Its AI agent is **Amber**. Its modules include supply chain, last-mile delivery, OFCI (owner-furnished equipment, order to install) and a Voice Agent for AI calling. Customers include Suffolk and Turner.

The pitch should make Kaya think: *"This is the on-site half of what Amber does off-site. Amber gets the equipment to the gate. Strata makes sure it ends up in the right room, installed right, and that everyone knows when the plan changes."*

## The 12-minute arc

| Part | Time | Job |
|---|---|---|
| Cold open | 0:00–0:30 | One concrete, painful moment, no logo yet. A 1,000-ton chiller set on the wrong floor because of a decision made on a phone call that never reached the plan. |
| The problem | 0:30–3:00 | Make it felt. Show 3–4 problems, each with a use case and one sourced number. See `04_PROBLEM_STORY.md`. |
| The turn | 3:00–3:20 | "What if the site remembered?" Introduce Strata in one sentence. |
| Concept film | 3:20–7:20 | Play the 3:30–4:00 film. The speakers stay silent; the film carries its own voices and captions. |
| What it removes | 7:20–9:20 | Pain point to Strata feature to who benefits (superintendent, PM, crew, owner). Point out that three of the four features already run in the team's product today. |
| Fit with Kaya | 9:20–10:30 | Amber gets equipment to site; Strata closes the last 50 metres. Strata exposes 20 MCP tools Amber can call. Safety gates always stay human. |
| Proof, honestly | 10:30–11:15 | One slide of real numbers from the working product (see below). Be clear about what's built today and what the film shows as next. |
| Close | 11:15–12:00 | The ask, plus "The site moved on. Now the records can too." |

Keep a 30-second buffer; never plan to the exact 12:00.

## What's real today vs what the film shows

This matters for trust. The CTO will ask.

| Feature in the film | Status in the repo | How to frame it |
|---|---|---|
| Site Call with a listening agent | **Not built.** The product already turns *recorded* meetings and voice notes into decisions and catches contradicting decisions, but there are no live calls. | "This is where we're taking it." The film can look finished. The speaker says it's the product vision in one honest line, without apologising. |
| Ask | **Built.** `/ask` takes voice, photo or text, gives answers that cite proof, and removes unsupported sentences. | "This runs today." |
| Site check (photo to finding to ticket to notification) | **Built.** Photos, slips and drone video are read, mismatches raised, tickets opened, crews put on hold. | "This runs today." |
| PM console (tickets, checklist, crew, notifications) | **Built.** `/app` has Today, Decide, Records, Checklist, Crew, Steps and Site Fly. | "This runs today." |

Real numbers you may use (from the team's evaluation; never round them up):
- On a project the system had never seen, F1 went from **0.67 to 0.95** after general fixes, with **zero made-up facts**.
- Ask grounding is **1.000**: every sentence cites a record, or it is removed.
- **20 MCP tools**, so Amber can use Strata the way people do, with the same rules.
- **Never** say "100% accurate", never give user or customer numbers, and never quote time or money saved by Strata itself. Industry statistics with sources are fine.

## Hard rules (must and never)

1. **Must** match the brand in `02_BRAND_BIBLE.md`: the same colours, fonts, calm tone and signature visual. It should look like the same company made the deck, the film and the existing app.
2. **Must** use the exact world in `03_WORLD_AND_CAST.md`: the same tags, rooms and names. Never invent a second project.
3. **Never** use real company logos other than Kaya's in a neutral "with Kaya" mention. Never imitate Procore, Autodesk or any other brand's UI. Never use real people's faces.
4. **Never** invent customer quotes, testimonials, pilot results or partnerships.
5. **Never** show SMS or email as the notification channel; notifications appear **in the app**.
6. **Never** show software releasing a safety gate (energising, sign-off) on its own. A human always taps the final approval. This is a product principle.
7. **Never** put model names, graph diagrams, JSON or code in the film or the main deck. The appendix can hold one optional "how it works" slide for Q&A.
8. **No AI attribution anywhere.** No "made with Claude" or "generated by AI" credit in files, slides, video credits, metadata or commit messages. Credits read "Team Strata, IIT Roorkee".
9. Sentence case throughout. No emoji. No exclamation marks in UI copy.
10. Captions **must** be burned into the film. The room may be loud and the sound may fail.

## Success test

A Kaya executive who saw only the film, with the sound off, should be able to say afterwards:
- "Two supers agreed on something on a call, the app caught it during the call, pulled in the PM, fixed the plan and told the crew."
- "Anyone can ask it a question."
- "Photos get checked automatically and the right person gets a ticket."
- "The PM sees it all in one place."
