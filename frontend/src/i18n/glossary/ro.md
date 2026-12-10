# Romanian glossary

Fixes the Romanian (`ro`) of the terms listed in `terms.md` for the fork texts.
Register: tu, as the Romanian of the site already uses it (`settings.subtitle`: "Gestionează instanța și contul tău").
Letters: ș and ț with the comma below (U+0219, U+021B), as every Romanian file of the site writes them; never ş or ţ with the cedilla.
A term marked "own knowledge" has no Romanian in the site's other texts to follow: the translator chose it from their own knowledge of the language, and no native speaker has checked it.
Plurals: three forms, `one | few | other`. The other form, used from 20 on, puts de between the number and the noun, as the site writes it (`activities.list.resultCount`: "{count} de activități"). A sentence without plural forms puts a number the app inserts right before a noun only when that number stays under 20 (the days a status must hold, the days after a race, the weeks of a rising level, the hours of sleep); otherwise the count goes after a colon, or the noun is abbreviated (min, rep.).
Run and race: the site reads Alergare for a run (`activities.types.run`) and Tură for a lap (`activities.laps.lap`), so a run is an alergare, never a tură, and a race is always a cursă.
Long run: alergare lungă; an easy run is an alergare ușoară.
Load and target: încărcare, as the site's own Romanian already reads it (`trainingStatus.load.weekly`); the load the week aims at is the încărcare țintă. The time a runner sets for a race is the timp propus, never țintă.
Predictions: a prediction is a predicție and a predicted time a timp prezis; the outlook of a week is a prognoză. Estimat is kept for a load worked out without a heart rate (`data.estimatedShare`).
Planned: planificat for what the plan puts on a day.
Session: ședință, for a running or strength session; antrenament stays the word for training as a whole.
Kept: a week whose plan was not kept (`week.notKept`) has no plan stored, so păstrat, never respectat.
Return and cool-down: coming back after a break is a revenire; cool-down is răcire, so the two never share a word.
Light week and taper: a lighter week is a săptămână mai ușoară, the taper before a race a descărcare; the two never share a word.
VMA (the speed of a declared test, `declaredLevel.vma`): VAM, viteză aerobă maximă, own knowledge.
Trend: tendință, as the site reads it (`health.rhr.chartTitle`: "Tendința pulsului în repaus").
Units: bpm and spm unchanged, as `units.bpm` and `units.spm` read.
Track and lane: pistă for the athletics track, culoar for a lane (own knowledge); locking a run on a track is a fixa, the lock a fixare.
Dates: a date the app inserts follows din, pe, de la or până la, which read right before any day number.

| English term                     | Romanian                                             | Where the Romanian comes from                                                                                  |
| -------------------------------- | ---------------------------------------------------- | -------------------------------------------------------------------------------------------------------------- |
| Training status                  | Stare de antrenament                                 | own knowledge; Stare as in `health.sleep.detail.hrv` (Stare HRV), antrenament as in `activities.types.workout` |
| Training status, short nav label | Antrenament                                          | `activities.types.workout`                                                                                     |
| Load                             | Încărcare                                            | `trainingStatus.load.weekly` of the site's Romanian                                                            |
| Fitness                          | Formă                                                | own knowledge                                                                                                  |
| Predicted times                  | Predicții de timp; tab: Predicții                    | own knowledge                                                                                                  |
| Recovery                         | Recuperare                                           | own knowledge                                                                                                  |
| Session                          | Ședință                                              | own knowledge                                                                                                  |
| Easy run                         | Alergare ușoară                                      | own knowledge, built on Alergare (`activities.types.run`)                                                      |
| Long run                         | Alergare lungă                                       | own knowledge, built on Alergare (`activities.types.run`)                                                      |
| Rest                             | Odihnă                                               | own knowledge; repaus is kept for the resting heart rate (`health.rhr.title`)                                  |
| Race                             | Cursă                                                | own knowledge; Alergare is kept for a run (`activities.types.run`)                                             |
| Race day                         | Ziua cursei                                          | own knowledge                                                                                                  |
| Threshold                        | Prag                                                 | own knowledge                                                                                                  |
| VO2max                           | VO2max                                               | own knowledge                                                                                                  |
| Hills                            | Pante; a climb: urcare                               | own knowledge                                                                                                  |
| Pace                             | Ritm                                                 | `activities.list.columns.pace`                                                                                 |
| Aerobic base pace                | Ritm aerob de bază                                   | own knowledge, built on Ritm                                                                                   |
| HRV                              | HRV                                                  | `health.sleep.detail.hrv` (Stare HRV)                                                                          |
| Resting pulse                    | Puls în repaus                                       | `health.rhr.title`                                                                                             |
| Sleep                            | Somn                                                 | `health.sleep.title`                                                                                           |
| How you feel                     | Cum te simți                                         | own knowledge                                                                                                  |
| Easy, Sustained, Fast            | Ușor, Susținut, Rapid                                | own knowledge                                                                                                  |
| Warm-up, Cool-down               | Încălzire, Răcire                                    | own knowledge                                                                                                  |
| Light week                       | Săptămână ușoară; lighter week: Săptămână mai ușoară | own knowledge                                                                                                  |
| Break                            | Pauză                                                | own knowledge                                                                                                  |
| Taper                            | Descărcare                                           | own knowledge                                                                                                  |
| Half marathon                    | Semimaraton; short: Semi                             | own knowledge                                                                                                  |
| State of mind                    | Stare de spirit                                      | own knowledge                                                                                                  |
| Strength                         | Forță; strength training: Antrenament de forță       | `activities.types.strengthTraining`                                                                            |
| Reps in reserve                  | Repetări în rezervă                                  | own knowledge                                                                                                  |
| Strides, surges                  | Accelerări                                           | own knowledge                                                                                                  |
