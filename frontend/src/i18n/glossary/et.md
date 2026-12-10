# Estonian glossary

Fixes the Estonian of the terms listed in `terms.md` for the fork texts.
Register: sina, as the Estonian of the site already uses it (`settings.subtitle`: "Halda oma eksemplari ja kontot").
A term marked "own knowledge" has no Estonian in the site's other texts to follow: the translator chose it from their own knowledge of the language, and no native speaker has checked it.
Track and lane: staadion for the athletics track, as in `activities.types.trackRun` (Staadionijooks); rada for a lane.
Resting pulse follows `health.rhr.title` (Puhkeoleku pulss), not the shorter Puhke-pulss of the health dashboard.
Max heart rate in a column: Maks. pulss, short for the site's Maksimaalne pulss (`activities.metrics.maxHr`).
VMA stays VMA, as in the English text.
A word the code puts into a sentence stays in its base form: it comes after a colon, in brackets, or as a plain subject or object that takes no case ending.
A number without plural forms is followed by an abbreviation (p), by a genitive and a postposition that hold for every number (päeva jooksul, päeva eest), or comes after the noun (kordusi ≈ {n}).

| English term                     | Estonian                                   | Where the Estonian comes from                                                 |
| -------------------------------- | ------------------------------------------ | ----------------------------------------------------------------------------- |
| Training status                  | Treeningu olek                             | own knowledge; "olek" as in `health.sleep.detail.hrv` (HRV olek)              |
| Training status, short nav label | Treening                                   | `activities.types.workout`                                                    |
| Load                             | Koormus                                    | `trainingStatus.load.weekly` already read Nädala koormus                      |
| Fitness                          | Vorm                                       | own knowledge                                                                 |
| Predicted times                  | Ajaprognoosid; tab: Prognoosid             | own knowledge                                                                 |
| Recovery                         | Taastumine                                 | own knowledge                                                                 |
| Session                          | Treening; strength session: jõutreening    | `activities.types.workout`, `activities.types.strengthTraining`               |
| Easy run                         | Kerge jooks                                | Jooks: `activities.types.run`; Kerge: own knowledge                           |
| Long run                         | Pikk jooks                                 | Jooks: `activities.types.run`; Pikk: own knowledge                            |
| Rest                             | Puhkus                                     | own knowledge                                                                 |
| Race                             | Võistlus                                   | own knowledge                                                                 |
| Race day                         | Võistluspäev                               | own knowledge                                                                 |
| Threshold                        | Lävi                                       | own knowledge                                                                 |
| VO2max                           | VO2max                                     | own knowledge                                                                 |
| Hills                            | Tõusud                                     | Tõus: `activities.metrics.elevationGain`; plural for a session: own knowledge |
| Pace                             | Tempo                                      | `activities.list.columns.pace`                                                |
| Aerobic base pace                | Põhivastupidavuse tempo                    | own knowledge, built on Tempo                                                 |
| HRV                              | HRV                                        | `health.sleep.detail.hrv` (HRV olek)                                          |
| Resting pulse                    | Puhkeoleku pulss                           | `health.rhr.title`                                                            |
| Sleep                            | Uni                                        | `health.sleep.title`                                                          |
| How you feel                     | enesetunne; rated fatigue: tajutud väsimus | own knowledge                                                                 |
| Easy, Sustained, Fast            | Kerge, Reibas, Kiire                       | own knowledge                                                                 |
| Warm-up, Cool-down               | Soojendus, Lõdvestus                       | own knowledge                                                                 |
| Light week                       | Kerge nädal; lighter week: kergem nädal    | own knowledge                                                                 |
| Break                            | Paus                                       | own knowledge                                                                 |
| Taper                            | koormuse vähendamine                       | own knowledge                                                                 |
| Half marathon                    | Poolmaraton; short: Pool                   | own knowledge                                                                 |
| State of mind                    | Meelestatus                                | own knowledge                                                                 |
| Strength                         | Jõud; strength session: jõutreening        | Jõutreening: `activities.types.strengthTraining`                              |
| Reps in reserve                  | kordust varuks                             | own knowledge                                                                 |
| Strides, surges                  | Kiirendused                                | own knowledge                                                                 |
