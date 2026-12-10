# Slovak glossary

Fixes the Slovak of the terms listed in `terms.md` for the fork texts.
Register: vy, as the Slovak of the site already uses it (`settings.subtitle`: "Spravujte svoju inštanciu a účet"); the possessive stays lower case inside a sentence ("Vašu históriu spánku sa nepodarilo načítať" starts a sentence, "Pri načítavaní vašich záznamov spánku" does not), capital only where a sentence starts.
A term marked "own knowledge" has no Slovak in the site's other texts to follow: the translator chose it from their own knowledge of the language, and no native speaker has checked it.
Gender: an adjective or a passive participle about the runner would have to pick a gender; the texts use the past tense with "ste", which is plural whoever reads it ("Ohlásili ste pauzu"), a noun, or an impersonal form ("Presunuté vami").
Words the code inserts (`{block}`, `{phase}`, `{race}`, `{signals}`, `{name}`, `{load}`) stay in the nominative: after a colon or in apposition, never after a preposition.
A number outside a plural message stands after a colon ("Dni bez aktivity: {days}"), before an abbreviation (`d`, `h`, `min`, `opak.`), before "-krát", or in an oblique case that is the same from 2 up ("po {days} dňoch").
Race: preteky, a plural-only noun, so every word that agrees with it is plural ("Vaše preteky", "Preteky sa neuložili"); never závod, which in Slovak is a factory.
Reps: opakovanie changes with the count (1 opakovanie, 2 to 4 opakovania, 5 and more opakovaní), so `strength.reserve` has three forms and the server takes the 2-to-4 form; a count with no plural message is written "opak.".
Session: tréning for any session; tvrdý tréning for the hard session that the English also calls Session.
Track and lane: ovál for the athletics track, dráha for a lane, because Slovak says "dráha" for both (`activities.types.trackRun`: "Beh na dráhe") and the track texts need the two apart.
Recovery: regenerácia for the body between days; a recovery stretch between reps is medziklus in a run and zotavenie in a lap of any sport.
Warm-up and cool-down: rozklusanie and vyklusanie in a run; rozcvička for the strength block and for a lap of any sport, with upokojenie for its cool-down.
Data: údaje, as the site says it (`health.errorTitle`: "Vaše zdravotné údaje sa nepodarilo načítať").

| English term                     | Slovak                                                    | Where the Slovak comes from                                                      |
| -------------------------------- | --------------------------------------------------------- | -------------------------------------------------------------------------------- |
| Training status                  | Stav tréningu                                             | own knowledge                                                                    |
| Training status, short nav label | Tréning                                                   | `activities.types.workout`                                                       |
| Load                             | Záťaž                                                     | own knowledge                                                                    |
| Fitness                          | Forma                                                     | own knowledge                                                                    |
| Predicted times                  | Predpovede časov; tab: Predpovede                         | own knowledge                                                                    |
| Recovery                         | Regenerácia                                               | own knowledge                                                                    |
| Session                          | Tréning; the hard session: Tvrdý tréning                  | Tréning: `activities.types.workout`; Tvrdý tréning: own knowledge                |
| Easy run                         | Ľahký beh                                                 | Beh: `activities.types.run`; Ľahký: own knowledge                                |
| Long run                         | Dlhý beh                                                  | Beh: `activities.types.run`; Dlhý: own knowledge                                 |
| Rest                             | Odpočinok                                                 | `health.sleep.empty.description` ("svoj odpočinok")                              |
| Race                             | Preteky                                                   | own knowledge                                                                    |
| Race day                         | Deň pretekov                                              | own knowledge                                                                    |
| Threshold                        | Prah                                                      | own knowledge                                                                    |
| VO2max                           | VO2max                                                    | own knowledge                                                                    |
| Hills                            | Kopce                                                     | own knowledge                                                                    |
| Pace                             | Tempo                                                     | `activities.list.columns.pace`                                                   |
| Aerobic base pace                | Aeróbne tempo                                             | own knowledge, built on Tempo                                                    |
| HRV                              | HRV                                                       | `health.sleep.detail.hrv` (Stav HRV)                                             |
| Resting pulse                    | Pokojová tepová frekvencia                                | `health.rhr.title`                                                               |
| Sleep                            | Spánok                                                    | `health.sleep.title`                                                             |
| How you feel                     | Pocit únavy; the fatigue rated: únava                     | own knowledge                                                                    |
| Easy, Sustained, Fast            | Ľahko, Svižne, Rýchlo                                     | own knowledge                                                                    |
| Warm-up, Cool-down               | Rozklusanie, Vyklusanie; any sport: Rozcvička, Upokojenie | own knowledge                                                                    |
| Light week                       | Odľahčený týždeň                                          | Týždeň: `summary.viewType.week`; Odľahčený: own knowledge                        |
| Break                            | Pauza                                                     | own knowledge                                                                    |
| Taper                            | Ladenie formy                                             | own knowledge                                                                    |
| Half marathon                    | Polmaratón; short: Polmar.                                | own knowledge                                                                    |
| State of mind                    | Prístup                                                   | own knowledge                                                                    |
| Strength                         | Posilňovanie; strength training: Silový tréning           | Silový tréning: `activities.types.strengthTraining`; Posilňovanie: own knowledge |
| Reps in reserve                  | Opakovania v rezerve                                      | own knowledge                                                                    |
| Strides, surges                  | Zrýchlenia                                                | own knowledge                                                                    |
