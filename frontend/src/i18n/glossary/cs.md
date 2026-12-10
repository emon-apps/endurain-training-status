# Czech glossary

Fixes the Czech of the terms listed in `terms.md` for the fork texts.
Register: vy, as the Czech of the site already uses it (`settings.subtitle`: "Spravujte svou instanci a účet"); the possessive stays lower case inside a sentence ("Nepodařilo se načíst vaše zdravotní data"), capital only where a sentence starts.
A term marked "own knowledge" has no Czech in the site's other texts to follow: the translator chose it from their own knowledge of the language, and no native speaker has checked it.
Gender: a past tense or an adjective about the runner would have to pick a gender; the texts say it with a noun, a present tense or a passive form instead ("Máte ohlášenou pauzu", "Přesunuto vámi").
Words the code inserts (`{block}`, `{phase}`, `{race}`, `{signals}`, `{name}`, `{load}`) stay in the nominative: after a colon or in apposition, never after a preposition.
A number outside a plural message stands after a colon, before an abbreviation (`d`, `h`, `min`, `opak.`), or in an oblique case that is the same from 2 up ("po {days} dnech", "před {days} dny", "po dobu {days} dnů").
Reps: opakování, which keeps one form for any number, so `strength.reserve` and `strength.about_reps` are right whatever the count.
Session: trénink for any session; tvrdý trénink for the hard session that the English also calls Session.
Track and lane: ovál for the athletics track, dráha for a lane, because Czech says "dráha" for both (`activities.types.trackRun`: "Běh na dráze") and the track texts need the two apart.
Recovery: regenerace for the body between days; a recovery stretch between reps is meziklus in a run and zotavení in a lap of any sport.
Warm-up and cool-down: rozklus and výklus in a run; rozcvičení for the strength block and for a lap of any sport, with zklidnění for its cool-down.

| English term                     | Czech                                             | Where the Czech comes from                                                     |
| -------------------------------- | ------------------------------------------------- | ------------------------------------------------------------------------------ |
| Training status                  | Stav tréninku                                     | own knowledge                                                                  |
| Training status, short nav label | Trénink                                           | `activities.types.workout`                                                     |
| Load                             | Zátěž                                             | own knowledge                                                                  |
| Fitness                          | Forma                                             | own knowledge                                                                  |
| Predicted times                  | Předpovědi časů; tab: Předpovědi                  | own knowledge                                                                  |
| Recovery                         | Regenerace                                        | own knowledge                                                                  |
| Session                          | Trénink; the hard session: Tvrdý trénink          | Trénink: `activities.types.workout`; Tvrdý trénink: own knowledge              |
| Easy run                         | Lehký běh                                         | Běh: `activities.types.run`; Lehký: own knowledge                              |
| Long run                         | Dlouhý běh                                        | Běh: `activities.types.run`; Dlouhý: own knowledge                             |
| Rest                             | Odpočinek                                         | own knowledge                                                                  |
| Race                             | Závod                                             | own knowledge                                                                  |
| Race day                         | Den závodu                                        | own knowledge                                                                  |
| Threshold                        | Práh                                              | own knowledge                                                                  |
| VO2max                           | VO2max                                            | own knowledge                                                                  |
| Hills                            | Kopce                                             | own knowledge                                                                  |
| Pace                             | Tempo                                             | `activities.list.columns.pace`                                                 |
| Aerobic base pace                | Aerobní tempo                                     | own knowledge, built on Tempo                                                  |
| HRV                              | HRV                                               | `health.sleep.detail.hrv` (Stav HRV)                                           |
| Resting pulse                    | Klidová tepová frekvence                          | `health.rhr.title`                                                             |
| Sleep                            | Spánek                                            | `health.sleep.title`                                                           |
| How you feel                     | Pocit únavy; the fatigue rated: únava             | own knowledge                                                                  |
| Easy, Sustained, Fast            | Lehce, Svižně, Rychle                             | own knowledge                                                                  |
| Warm-up, Cool-down               | Rozklus, Výklus; any sport: Rozcvičení, Zklidnění | own knowledge                                                                  |
| Light week                       | Odlehčený týden                                   | Týden: `summary.viewType.week`; Odlehčený: own knowledge                       |
| Break                            | Pauza                                             | own knowledge                                                                  |
| Taper                            | Ladění formy                                      | own knowledge                                                                  |
| Half marathon                    | Půlmaraton; short: Půlka                          | own knowledge                                                                  |
| State of mind                    | Přístup                                           | own knowledge                                                                  |
| Strength                         | Posilování; strength training: Silový trénink     | Silový trénink: `activities.types.strengthTraining`; Posilování: own knowledge |
| Reps in reserve                  | Opakování v rezervě                               | own knowledge                                                                  |
| Strides, surges                  | Zrychlení                                         | own knowledge                                                                  |
