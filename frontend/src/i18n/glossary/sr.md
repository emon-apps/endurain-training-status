# Serbian glossary

Fixes the Serbian of the terms listed in `terms.md` for the fork texts.
Script and variant: Latin script, ekavian, as the Serbian of the site writes it (`nav.home`: "Početna", `summary.viewType.week`: "Nedelja"); no Cyrillic letter in the fork texts.
Register: vi, as the Serbian of the site uses it (`settings.subtitle`: "Upravljajte svojom instancom i nalogom", `health.subtitle`: "Pogledajte sve svoje zdravstvene podatke na jednom mestu"); the possessive stays lower case inside a sentence, capital only where a sentence starts. Buttons take the short imperative the site uses ("Sačuvaj", "Otkaži", "Pokušaj ponovo", "Izaberi").
Quotes: „…”, the pair the site uses (`search.json`: „{term}”).
A term marked "own knowledge" has no Serbian in the site's other texts to follow: the translator chose it from their own knowledge of the language, and no native speaker has checked it.
Gender: the past tense and the conditional carry a participle, and an adjective about the runner carries a gender; the texts speak to the runner in the present tense ("Vraćate se posle pauze"), with a noun, an adverb ("Umorno") or a passive that agrees with a thing ("Pauza je prijavljena"), never with a participle or an adjective whose subject is the runner.
Words the code inserts (`{block}`, `{phase}`, `{race}`, `{signals}`, `{name}`, `{load}`) stay in the nominative: after a colon or in apposition, never after a preposition.
A number outside a plural message stands after a colon ("Dana bez aktivnosti: {days}"), before an abbreviation (`d`, `h`, `min`, `ponav.`), before ×, or in the genitive after "pre", "posle" or "od", where dan is "dana" for every number ("pre {days} dana").
Plurals have three forms, one, few and other, in that order: 1 krug, 2 kruga, 5 krugova; 1 nedelja, 2 nedelje, 5 nedelja.
Reps: ponavljanje is "ponavljanja" from 2 up, so the few and other forms of `strength.reserve` are the same and the server takes them; a count with no plural message is written "ponav.".
Session: trening for any session; intenzivni trening for the hard session that the English also calls Session, Hard session or sustained session (`intensity.sessions`, `predictions.referenceBadge`, `predictions.keyNone`); trening snage for a strength session, as in `activities.types.strengthTraining`.
Intent: the three settings of `intent.options` are Održavanje, Normalno and Učinak, own knowledge; Napredak is kept for the status Improving (`status.productive.label`), so the performance setting never says it.
Week and Sunday: the site says nedelja for the week (`summary.viewType.week`), and the same word names Sunday; a text that names Sunday says "u nedelju" (on Sunday), never "nedelja" alone.
Track and lane: staza for the athletics track, as the site says it (`activities.types.trackRun`: "Trčanje na stazi"); koridor for a lane ("u koridoru 4"), own knowledge, chosen so that staza keeps one sense; traka is the treadmill, as the site says it (`activities.types.treadmillRun`: "Trčanje na traci"), so a resistance band is guma and a course of any kind is trasa.
Almost and done: skoro for "almost"; gotovo is not used, since it also reads "done"; a session done is odrađen, and the button that closes a form is Završi.
Heart rate: puls, as the site writes it (`activities.streams.heartRate`: "Puls", `activities.list.columns.avgHr`: "Pros. puls"); the unit stays bpm, as the site writes it (`units.bpm`).
Data: podaci, as the site says it (`health.subtitle`: "zdravstvene podatke").
Distance: udaljenost, as the site says it (`activities.metrics.distance`), also for "over distance".

| English term                     | Serbian                                       | Where the Serbian comes from                                                 |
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
| Race                             | Trka                                          | own knowledge                                                                |
| Race day                         | Dan trke                                      | own knowledge                                                                |
| Threshold                        | Prag                                          | own knowledge                                                                |
| VO2max                           | VO2max                                        | own knowledge                                                                |
| Hills                            | Uzbrdice                                      | own knowledge                                                                |
| Pace                             | Tempo                                         | `activities.list.columns.pace`                                               |
| Aerobic base pace                | Aerobni tempo                                 | own knowledge, built on Tempo                                                |
| HRV                              | HRV                                           | `health.sleep.detail.hrv` (HRV status)                                       |
| Resting pulse                    | Puls u mirovanju                              | `health.rhr.title`                                                           |
| Sleep                            | San                                           | `health.sleep.title`                                                         |
| How you feel                     | Osećaj; the fatigue rated: umor               | own knowledge                                                                |
| Easy, Sustained, Fast            | Lagano, Intenzivno, Brzo                      | own knowledge                                                                |
| Warm-up, Cool-down               | Zagrevanje, Hlađenje                          | own knowledge                                                                |
| Light week                       | Lakša nedelja                                 | Nedelja: `summary.viewType.week`; Lakša: own knowledge                       |
| Break                            | Pauza                                         | own knowledge                                                                |
| Taper                            | Rasterećenje                                  | own knowledge                                                                |
| Half marathon                    | Polumaraton; short: Polumar.                  | own knowledge                                                                |
| State of mind                    | Usmerenje                                     | own knowledge                                                                |
| Strength                         | Jačanje; strength training: Trening snage     | Trening snage: `activities.types.strengthTraining`; Jačanje: own knowledge   |
| Reps in reserve                  | Ponavljanja u rezervi                         | own knowledge                                                                |
| Strides, surges                  | Ubrzanja                                      | own knowledge                                                                |
