# 03: World and cast (use these exact facts everywhere)

The project is fictional. It is built from real equipment types and the team's existing demo data in `data/projects/alpha/` in the repo, especially `project.json`, `planned/` and `truth/scenarios.md`. Read `truth/scenarios.md` for the full 10-day story. **Do not edit anything in `data/`.**

## The project

- **Project Alpha: Hyperscale Data Center, Building 1.** A fictional site in the US Eastern time zone.
- The film's dates are in **March 2027**. The Site Call happens on **Thursday 4 March**; the site check on **Monday 8 March**.
- Levels:
  - Basement: chiller hall and pumps
  - Ground: generators and essential electrical
  - L1: data halls and electrical
  - L2: UPS and battery mezzanine
  - L3: mechanical
  - L4: chiller plant
  - Roof: air handlers

## Equipment and rooms used in the film

| Tag (always in mono) | What it is (say it plainly) | Planned room | Notes |
|---|---|---|---|
| `CH-4B` | Chiller: a 1,000-ton cooling plant, a "big Trane unit" | `L4-MECH-402`, level 4 chiller plant | Hero of the **Site Call**. Its L4 dunnage (the steel frame it sits on) isn't released yet, which is why the supers want to move it. |
| `CH-4A` | Twin chiller | `L4-MECH-401` | Already set. |
| `L3-MECH-302` | Level 3 mechanical room | n/a | Where the supers want to put CH-4B on the call. |
| `CRAH-101-03` | Cooling unit for a server hall | `L1-DH-101`, Data Hall 101 | Hero of the **Site check**. A photo shows it in **Data Hall 102**. |
| `PDU-2A` / `PDU-2B` | Power distribution units, side by side | `L1-DH-102` | Look-alikes; a glare photo can't tell them apart, so Strata asks for a better photo. |
| `UPS-2B` | Battery backup unit | `L2-UPS-202` | Has a dependency chain in the console. |
| `TX-2` | Transformer | Site yard | Nameplate says 2,500 kVA but the order says 3,000 kVA. Its energising gate stays human. |

## Why the call decision breaks the plan (fictional project facts; use them consistently)

- **The call decision:** set CH-4B in `L3-MECH-302` this Friday instead of `L4-MECH-402`, because the L4 dunnage isn't released (**RFI-0147**).
- **What the agent knows from the plan** (show all three as facts it cites; pick the clearest one or two for the voice):
  1. **Structure:** drawing note **S-301/4** limits `L3-MECH-302` to 250 psf. CH-4B's operating weight needs a slab rated well above that (fictional figure; label it "per drawing S-301").
  2. **Piping:** chilled-water risers are designed to L4. Setting the unit on L3 means re-routing pipe (shown as a **change to drawing M-401**).
  3. **Dependency:** the crane pick for CH-4B is booked to L4 on **Friday 5 March, 6:00 am**, and the rigging crew is planned around that.
- **The resolution** reached on the call with the PM:
  - **Keep CH-4B on L4.**
  - The PM pushes the structural engineer to release the L4 dunnage by **Friday 5 March, 5:00 pm**, a new need-by.
  - The crane pick moves to **Monday 8 March, 6:00 am**.
  - The rigging foreman gets the change with a short checklist.
  - Nothing is set on L3.

  This outcome is the point: **the bad decision never reaches the field.** Optionally, a 3-second epilogue shows the alternative world in the problem section, where the chiller was set on L3 and has to come out.

## Cast (fictional people; never use real faces, use initials avatars)

| Name | Role | Voice (see `11_VOICES_MUSIC_CAPTIONS.md`) | Device |
|---|---|---|---|
| **Marcus Reyes** | General superintendent ("Super A") | warm, mid-low male | iPhone |
| **Priya Nair** | MEP superintendent ("Super B") | clear, brisk female | iPhone |
| **Dana Whitfield** | Project manager, joins the call when asked | calm, decisive | iPhone on the call; desktop console in scene 4 |
| **Luis Ortega** | Rigging foreman, gets the forwarded change | n/a (no lines; we see his phone) | iPhone |
| **Hannah Cole** | Owner's facilities manager, **the non-specialist** who uses Ask | friendly, curious | iPhone |
| **Tom Becker** | Mechanical foreman, sends the CRAH photo | n/a | iPhone |
| **Strata** | The agent's voice on the call (used sparingly) and the film narrator | neutral, warm, unhurried (the team's existing voice) | n/a |

Avatars are circles with initials (MR, PN, DW, LO, HC, TB) on `--raised` with `--ink-2` text. No stock photos of people.

## Words and labels used in the app

- Severity words: "Critical", "Needs a decision", "Heads up", "Verified".
- Status chips: "On hold", "Do not connect", "Pre-check passed", "Waiting on proof", "Done".
- Strata's in-call label: **"Strata is listening"**, with a small amber dot, plus a one-line privacy note: "Runs on this phone. Only decisions are saved."
- Ticket ids look like `T-0412`; RFIs like `RFI-0147`; POs like `PO-30119`.
