# Croatian glossary

Fixes the Croatian of the terms listed in `terms.md` for the fork texts.
Register: vi, as the Croatian of the site uses it (`settings.subtitle`: "Upravljajte svojom instancom i računom", `health.subtitle`: "Pogledajte sve svoje zdravstvene podatke na jednom mjestu"); the possessive stays lower case inside a sentence ("moguće i vaš"), capital only where a sentence starts. Buttons take the short imperative the site uses ("Spremi", "Odustani", "Pokušaj ponovno").
A term marked "own knowledge" has no Croatian in the site's other texts to follow: the translator chose it from their own knowledge of the language, and no native speaker has checked it.
Gender: the past tense and the conditional carry a participle, and an adjective about the runner carries a gender; the texts speak to the runner in the present tense ("Vraćate se nakon pauze"), with a noun, an adverb ("Umorno") or a passive that agrees with a thing ("Pauza je prijavljena"), never with a participle or an adjective whose subject is the runner.
Words the code inserts (`{block}`, `{phase}`, `{race}`, `{signals}`, `{name}`, `{load}`) stay in the nominative: after a colon or in apposition, never after a preposition.
A number outside a plural message stands after a colon ("Dana bez aktivnosti: {days}"), before an abbreviation (`d`, `h`, `min`, `ponav.`), before ×, or in the genitive after "prije" or "nakon", where dan is "dana" for every number ("prije {days} dana").
Plurals have three forms, one, few and other, in that order: 1 krug, 2 kruga, 5 krugova; 1 tjedan, 2 tjedna, 5 tjedana.
Reps: ponavljanje is "ponavljanja" from 2 up, so the few and other forms of `strength.reserve` are the same and the server takes them; a count with no plural message is written "ponav.".
Session: trening for any session; intenzivni trening for the hard session that the English also calls Session, Hard session or sustained session (`intensity.sessions`, `predictions.referenceBadge`, `predictions.keyNone`); trening snage for a strength session, as in `activities.types.strengthTraining`.
Intent: the three settings of `intent.options` are Održavanje, Normalno and Izvedba, own knowledge; Napredak is kept for the status Improving (`status.productive.label`), so the performance setting never says it.
Track and lane: staza for the athletics track, as the site says it (`activities.types.trackRun`: "Trčanje na stazi"); traka for a lane ("u traci 4"), own knowledge, chosen so that staza keeps one sense; never "traka za trčanje", the treadmill. A course of any kind is trasa, and a resistance band is guma, so that traka keeps one sense too.
Heart rate: puls, as the site writes it short (`activities.list.columns.avgHr`: "Prosj. puls"); the unit stays bpm, as the site writes it (`units.bpm`).
Data: podaci, as the site says it (`health.subtitle`: "zdravstvene podatke").

| English term                     | Croatian                                      | Where the Croatian comes from                                                |
| -------------------------------- | --------------------------------------------- | ---------------------------------------------------------------------------- |
| Training status                  | Status treninga                               | Status: `health.sleep.detail.hrv` (HRV status); treninga: `summary.subtitle` |
| Training status, short nav label | Trening                                       | `activities.types.workout`                                                   |
| Load                             | Opterećenje                                   | own knowledge                                                                |
| Fitness                          | Forma                                         | own knowledge                                                                |
| Predicted times                  | Predviđena vremena; tab: Predviđanja          | own knowledge                                                                |
| Recovery                         | Oporavak                                      | own knowledge                                                                |
| Session                          | Trening; the hard session: Intenzivni trening | Trening: `activities.types.workout`; Intenzivni: own knowledge               |
| Easy run                         | Lagano trčanje                                | Trčanje: `activities.types.run`; Lagano: own knowledge                       |
| Long run                         | Dugo trčanje                                  | Trčanje: `activities.types.run`; Dugo: own knowledge                         |
| Rest                             | Odmor                                         | own knowledge                                                                |
| Race                             | Utrka                                         | own knowledge                                                                |
| Race day                         | Dan utrke                                     | own knowledge                                                                |
| Threshold                        | Prag                                          | own knowledge                                                                |
| VO2max                           | VO2max                                        | own knowledge                                                                |
| Hills                            | Uzbrdice                                      | own knowledge                                                                |
| Pace                             | Tempo                                         | `activities.list.columns.pace`                                               |
| Aerobic base pace                | Aerobni tempo                                 | own knowledge, built on Tempo                                                |
| HRV                              | HRV                                           | `health.sleep.detail.hrv` (HRV status)                                       |
| Resting pulse                    | Puls u mirovanju                              | `health.rhr.title` (Broj otkucaja srca u mirovanju), shortened to puls       |
| Sleep                            | San                                           | `health.sleep.title`                                                         |
| How you feel                     | Osjećaj; the fatigue rated: umor              | own knowledge                                                                |
| Easy, Sustained, Fast            | Lagano, Intenzivno, Brzo                      | own knowledge                                                                |
| Warm-up, Cool-down               | Zagrijavanje, Hlađenje                        | own knowledge                                                                |
| Light week                       | Lakši tjedan                                  | Tjedan: `summary.viewType.week`; Lakši: own knowledge                        |
| Break                            | Pauza                                         | own knowledge                                                                |
| Taper                            | Rasterećenje                                  | own knowledge                                                                |
| Half marathon                    | Polumaraton; short: Polumar.                  | own knowledge                                                                |
| State of mind                    | Usmjerenje                                    | own knowledge                                                                |
| Strength                         | Jačanje; strength training: Trening snage     | Trening snage: `activities.types.strengthTraining`; Jačanje: own knowledge   |
| Reps in reserve                  | Ponavljanja u rezervi                         | own knowledge                                                                |
| Strides, surges                  | Ubrzanja                                      | own knowledge                                                                |
