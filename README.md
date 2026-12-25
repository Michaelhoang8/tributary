# tributary

<p align="center"><img src="docs/media/share.webp" alt="A hospital message is pasted in. A copy appears beside it with the patient's details changed, and coloured pills say what every line means" width="100%"></p>

In a hospital, the front desk, the lab and the pharmacy all have their own computers, and each one gives you a different
number. tributary reads the messages they send each other, sends back the broken ones, works out which records are the same
person, and puts everything together as one chart.

It's tested on 2,364 messages about made-up patients whose real story is known, so every answer can be marked.

**[See it working](https://michaelhoang8.github.io/tributary/)**

## Is it safe to send?

When a message goes wrong, somebody has to show it to the people who can fix it. But it's full of the patient. This page
tells you what a message says in plain words, and gives you a copy without the person in it.

**[Try it](https://michaelhoang8.github.io/tributary/share.html)**. It has examples, and nothing you paste leaves the page.

| | Messages | Still gave the person away |
| --- | --- | --- |
| Straight from the hospital | 2,351 | 0 |
| With a note added that gave them away | 2,103 | 0 |

Crossing out the patient's line isn't enough, because people type things like "Mrs White will ring back" in the notes. So it
goes through every part that's meant to be about a person, then looks for everything it found there in the rest of the
message, however it's written. My first go missed somebody called An, because it's also a word.

The same person always gets the same made-up name, and the gaps between days stay right, so you can still follow the problem.
Mr White's white blood cells are still white blood cells. Anything it doesn't recognise is marked in red for you to read.

I wrote those notes myself, so real ones will be stranger. It can't know a nickname, or a relative who isn't in the message.
Read the copy before you send it.

## How well the engine does

One run over two years of messages (December 2024 to November 2026):

| | |
|---|---|
| Messages | 2,364 HL7 v2.5.1 messages: 946 from registration (ADT), 1,115 from the lab (ORU), 303 from a pharmacy (VXU) |
| Broken messages | 65 of 65 sent back with the right reason (impossible dates, missing patient segment, empty final results, unreadable headers, unsupported events); 0 good messages wrongly rejected |
| Resends | 74 of 74 recognised and acknowledged without being applied twice |
| Patient matching | 291 records from three systems describe 107 people: 278 of 278 record pairs linked correctly, no wrong merges. 3 look-alike cases were held for human review, and 8 merge requests went back to registration for its own duplicate records |
| Lab results | 5,949 of the 6,029 delivered results fully correct (code, value, unit, time, patient, visit), with 1,580 converted from SI units. The other 80 use two local codes the lab introduced without notice, and are flagged as a terminology gap |
| Visits and vaccinations | 828 of 835 visits fully correct; all 290 delivered vaccinations correct |
| FHIR | 8,295 resources. HL7's official FHIR Validator (7.0.10) reports **0 errors**, with LOINC, SNOMED CT and UCUM codes checked against HL7's terminology server on every build |

Results that never arrived (248 lab results, 15 visits, 2 vaccinations) were in messages the engine rightly sent back.

![The map: three source systems, the engine, and what came out](docs/media/overview.png)

## What the engine does

For every message, in the order it arrived:

1. **Reads and checks it.** It reads the delimiters and segments, then checks the rules for that message type: a patient segment with a record number, real dates, a visit number, and results that have values. A message that fails is answered with a negative acknowledgement (`AE` or `AR`) and kept in a dead-letter queue with plain-language reasons.
2. **Drops resends.** The same sender and control ID seen twice gets an `AA` so the sender stops retrying, and nothing is applied a second time.
3. **Works out who the patient is.** A master patient index scores each new record against everything known about each person: SSN, surname, first name (with a nickname table), birth date (including day and month swapped), sex, postal code, street and phone. Above 10.5 it links automatically. Between 5 and 10.5 it creates a new person and puts the pair on a review list, because a wrong merge puts one person's results in another's chart.
4. **Translates codes and units.** Local lab codes map to LOINC through a mapping table. The lab reports chemistry in SI units (mmol/L, µmol/L), so values are converted to match the LOINC code's mass-per-volume units, and both the local and LOINC codes are kept. Unknown codes are kept with the lab's own code and flagged, never dropped.
5. **Builds FHIR R4.** Patient, Encounter, DiagnosticReport, Observation and Immunization. Patient details come from the best source for each field: registration over pharmacy over lab, and within one record the latest update wins, so an `A08` corrects a typo. Every value carries a trace back to the HL7 field it came from.

![One lab panel: the raw message, where each value went, and the unit conversions](docs/media/inspector.png)

![Why the engine decided a lab record with a swapped birth date belongs to this person](docs/media/matching-evidence.png)

## How it is tested

- **Ground truth.** 98 synthetic people from Synthea's published FHIR R4 sample data, plus 9 generated look-alikes to make matching hard: twins, a son with his father's name at the same address, and strangers who share a name and birthday.
- **A simulated feed.** Three fictional systems report on those people with realistic habits: upper-case names and SI units at the lab, nicknames and old addresses at the pharmacy, duplicate registrations with typos at the front desk, a registration outage that delivers a day's messages late, and lab codes that change mid-stream. A seeded fault injector adds resends and broken messages. Every quirk and fault goes into an answer key.
- **A scorer the engine can't see.** After the run, the scorer compares the FHIR output with the Synthea records, using the answer key, and replays patient matching at thresholds from 5 to 16 to show where wrong merges and missed links begin.
- **HL7's official validator on every build.** CI runs the HL7 FHIR Validator over every resource, bundled per patient, with codes checked against tx.fhir.org. The lab's local codes are supplied as a FHIR CodeSystem, marked as a fragment because the lab has added codes it never announced. The first run found 2 real errors: two coded lab answers were LOINC answer codes that my simulator had labelled SNOMED CT. It also flagged missing narratives and performers on 22,578 resources. All of those are fixed. The 1,019 warnings that remain describe the source data: a discouraged eGFR code, inconsistent units and annotated UCUM units, plus the 80 results that use the lab's unannounced codes.
- **19 unit tests** cover the parser, the matching rules, the message checks, unit conversion and record assembly. A CI quality gate fails the build if any broken message gets through, any good message is rejected, any wrong merge appears, or the validator reports an error.

![Where wrong merges and missed links start as the link threshold moves](docs/media/who-is-who.png)

![Every number measured against the source records](docs/media/scorecard.png)

![A patient's chart rebuilt entirely from the FHIR output](docs/media/rebuilt-chart.png)

## Run it

```bash
python -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
tools/fetch-data.sh                 # Synthea sample data at a pinned commit, checksum verified
python -m pytest -q tests
python -m tributary all             # simulate the feed, run the engine, score it, build the console data
python tools/check.py               # the quality gate
python -m http.server -d site 8000  # open http://localhost:8000
```

Outputs land in `build/`: the feed and its answer key, the FHIR NDJSON, ACKs, the dead-letter queue, the review list, merge requests and the score. `examples/` has the first messages of the feed and one patient's FHIR output.

## Good to know

- **I wrote the simulator and the engine.** The feed's quirks and faults are ones I designed, so the engine is tested against problems I knew to expect. Real feeds have stranger ones. The value is in the method: an answer key the engine never sees, and a score for every field.
- **The matching threshold was tuned on the same data.** The threshold sweep showed 10 to 11 as the error-free band, and 10.5 sits in the middle. On a real population you would tune on labelled pairs held out from the evaluation, so treat the perfect matching score as optimistic. The sweep is published for exactly this reason.
- **The nickname table covers the simulator's nicknames.** It is a general list of 116 common pairs, but it was written alongside the simulator.
- **Validated against base FHIR R4, not a profile.** The validator checks the base R4 specification and its terminology, not an implementation guide such as US Core or the Canadian baseline. Checking a profile would be the next step.
- **No transport layer.** Messages are read from a file in arrival order. There is no MLLP listener, so no real-time ACK timing and no FHIR server.
- **Small and synthetic.** 107 people over two years, US addresses (Synthea's Massachusetts population). Everyone here is synthetic, and the hospital system names are fictional.

## Credits

Synthea sample data © The MITRE Corporation, Apache License 2.0, fetched at test time and not stored in this repo. LOINC codes appear as published by Regenstrief in the Synthea data. The console uses Literata, Public Sans and JetBrains Mono, and the sharing page uses Gabarito, all under the SIL Open Font License.
