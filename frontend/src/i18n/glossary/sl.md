# Slovenian glossary

Fixes the Slovenian of the terms listed in `terms.md` for the fork texts.
Register: ti, as the Slovenian of the site mostly uses it (`settings.subtitle`: "Upravljaj svojo instanco in račun", `health.subtitle`: "Vsi tvoji zdravstveni podatki na enem mestu"); the possessive stays lower case inside a sentence, capital only where a sentence starts.
A term marked "own knowledge" has no Slovenian in the site's other texts to follow: the translator chose it from their own knowledge of the language, and no native speaker has checked it.
Gender: in Slovenian the past tense, the future and the conditional all carry the gender of their subject ("si tekel", "si tekla"), and so does an adjective about the runner; the texts speak to the runner in the present tense ("Vračaš se po premoru"), with a noun, or with a passive that agrees with a thing ("Premor je prijavljen"), never with a past tense, a future or an adjective whose subject is the runner.
Words the code inserts (`{block}`, `{phase}`, `{race}`, `{signals}`, `{name}`, `{load}`) stay in the nominative: after a colon or in apposition, never after a preposition.
A number outside a plural message stands after a colon ("Dni brez aktivnosti: {days}"), before an abbreviation (`d`, `h`, `min`, `ponov.`), before ×, or in the locative after "po" or "v", which is the same from 2 up ("po {days} dneh").
Plurals have four forms, one, two, few and other, in that order: 1 dan, 2 dneva, 3 dnevi, 5 dni; a duration is in the accusative ("že {weeks} tedne" for 3 and 4).
Reps: ponovitev changes with the count (1 ponovitev, 2 ponovitvi, 3 and 4 ponovitve, 5 and more ponovitev), so `strength.reserve` puts the number after a colon in its two and few forms ("obdrži rezervo ponovitev: {n}"), and the server takes that form; a count with no plural message is written "ponov.".
Session: trening for any session; intenzivni trening for the hard session that the English also calls Session; vadba for a strength session, as in Vadba za moč.
Track and lane: steza for the athletics track (atletska steza) and proga for a lane ("v 4. progi"), as Slovenian athletics says them; this comes from athletics usage, not from the site, whose `activities.types.trackRun` says "Tek na progi", where proga may mean a course. A course of any kind is trasa, so that steza and proga keep one sense each.
Heart rate unit: utrip/min, as the site writes it (`units.bpm`), never bpm.
Data: podatki, as the site says it (`health.subtitle`: "Vsi tvoji zdravstveni podatki").

| English term                     | Slovenian                                      | Where the Slovenian comes from                                             |
| -------------------------------- | ---------------------------------------------- | -------------------------------------------------------------------------- |
| Training status                  | Stanje treninga                                | Treninga: `summary.subtitle` ("trende treninga"); Stanje: own knowledge    |
| Training status, short nav label | Trening                                        | `activities.types.cardioTraining` (Kardio trening)                         |
| Load                             | Obremenitev                                    | own knowledge                                                              |
| Fitness                          | Forma                                          | own knowledge                                                              |
| Predicted times                  | Napovedani časi; tab: Napovedi                 | own knowledge                                                              |
| Recovery                         | Regeneracija; in a lap of any sport: Okrevanje | own knowledge                                                              |
| Session                          | Trening; the hard session: Intenzivni trening  | Trening: `activities.types.cardioTraining`; Intenzivni: own knowledge      |
| Easy run                         | Lahkoten tek                                   | Tek: `activities.types.run`; Lahkoten: own knowledge                       |
| Long run                         | Dolgi tek                                      | Tek: `activities.types.run`; Dolgi: own knowledge                          |
| Rest                             | Počitek; between sets or reps: odmor           | own knowledge                                                              |
| Race                             | Tekma                                          | own knowledge                                                              |
| Race day                         | Dan tekme                                      | own knowledge                                                              |
| Threshold                        | Prag                                           | own knowledge                                                              |
| VO2max                           | VO2max                                         | own knowledge                                                              |
| Hills                            | Klanci                                         | own knowledge                                                              |
| Pace                             | Tempo                                          | `activities.list.columns.pace`                                             |
| Aerobic base pace                | Aerobni tempo                                  | own knowledge, built on Tempo                                              |
| HRV                              | HRV                                            | `health.sleep.detail.hrv` (Status HRV)                                     |
| Resting pulse                    | Srčni utrip v mirovanju                        | `health.rhr.title`                                                         |
| Sleep                            | Spanje                                         | `health.sleep.title`                                                       |
| How you feel                     | Počutje; the fatigue rated: utrujenost         | Počutje: `health.dashboard.subtitle`; utrujenost: own knowledge            |
| Easy, Sustained, Fast            | Lahkotno, Intenzivno, Hitro                    | own knowledge                                                              |
| Warm-up, Cool-down               | Ogrevanje, Ohlajanje                           | own knowledge                                                              |
| Light week                       | Lažji teden                                    | Teden: `summary.viewType.week`; Lažji: own knowledge                       |
| Break                            | Premor                                         | own knowledge                                                              |
| Taper                            | Razbremenitev                                  | own knowledge                                                              |
| Half marathon                    | Polmaraton; short: Polmar.                     | own knowledge                                                              |
| State of mind                    | Naravnanost                                    | own knowledge                                                              |
| Strength                         | Krepitev; strength training: Vadba za moč      | Vadba za moč: `activities.types.strengthTraining`; Krepitev: own knowledge |
| Reps in reserve                  | Rezerva ponovitev                              | own knowledge                                                              |
| Strides, surges                  | Pospeški                                       | own knowledge                                                              |
