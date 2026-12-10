# Hungarian glossary

Fixes the Hungarian of the terms listed in `terms.md` for the fork texts.
Register: te (tegezés), as the Hungarian of the site already uses it (`settings.subtitle`: "Kezeld a példányodat és a fiókodat").
A term marked "own knowledge" has no Hungarian in the site's other texts to follow: the translator chose it from their own knowledge of the language, and no native speaker has checked it.
Track and lane: pálya for the athletics track, as in `activities.types.trackRun` (Pályafutás); sáv for a lane (own knowledge), so that the two never share a word.
Resting pulse: nyugalmi pulzus, the short form of `health.rhr.title` (Nyugalmi pulzusszám), as `activities.list.columns.avgHr` shortens to Átl. pulzus.
Max heart rate in a column: Max. pulzus, short for the site's Max. pulzusszám (`activities.metrics.maxHr`).
Strength training follows `activities.types.strengthTraining` (Erőnléti edzés), in `trainingStatus.strengthSettings.enabled` too; Erősítés names the sport and the two sessions (Erősítés A, Erősítés B).
VMA stays VMA, as in the English text.
A word or number the code puts into a sentence takes no case ending and no article: it comes after a colon, in brackets, before a postposition (alatt, felett, óta, között), or as a plain subject.
A date the code writes ends with a full stop (dec. 9.): it is never followed by the full stop of a sentence.
A noun after a number stays singular in Hungarian, so the two plural forms of a message are often the same.

| English term                     | Hungarian                                  | Where the Hungarian comes from                                                            |
| -------------------------------- | ------------------------------------------ | ----------------------------------------------------------------------------------------- |
| Training status                  | Edzési állapot                             | own knowledge; "állapot" as in `health.sleep.detail.hrv` (HRV-állapot)                    |
| Training status, short nav label | Edzés                                      | `activities.types.workout`                                                                |
| Load                             | Terhelés                                   | `trainingStatus.load.weekly` already read A hét terhelése                                 |
| Fitness                          | Forma                                      | own knowledge                                                                             |
| Predicted times                  | Becsült idők; tab: Becslések               | own knowledge                                                                             |
| Recovery                         | Regeneráció                                | own knowledge                                                                             |
| Session                          | Edzés; strength session: erőnléti edzés    | `activities.types.workout`, `activities.types.strengthTraining`                           |
| Easy run                         | Könnyű futás                               | Futás: `activities.types.run`; Könnyű: own knowledge                                      |
| Long run                         | Hosszú futás                               | Futás: `activities.types.run`; Hosszú: own knowledge                                      |
| Rest                             | Pihenő                                     | own knowledge                                                                             |
| Race                             | Verseny                                    | own knowledge                                                                             |
| Race day                         | Versenynap                                 | own knowledge                                                                             |
| Threshold                        | Küszöb                                     | own knowledge                                                                             |
| VO2max                           | VO2max                                     | own knowledge                                                                             |
| Hills                            | Emelkedők                                  | own knowledge; Szintemelkedés of `activities.metrics.elevationGain` is the metres climbed |
| Pace                             | Tempó                                      | `activities.list.columns.pace`                                                            |
| Aerobic base pace                | Alapállóképességi tempó                    | own knowledge, built on Tempó                                                             |
| HRV                              | HRV                                        | `health.sleep.detail.hrv` (HRV-állapot)                                                   |
| Resting pulse                    | Nyugalmi pulzus                            | `health.rhr.title` (Nyugalmi pulzusszám), shortened                                       |
| Sleep                            | Alvás                                      | `health.sleep.title`                                                                      |
| How you feel                     | közérzet; rated fatigue: érzett fáradtság  | own knowledge                                                                             |
| Easy, Sustained, Fast            | Könnyű, Iramos, Gyors                      | own knowledge                                                                             |
| Warm-up, Cool-down               | Bemelegítés, Levezetés                     | own knowledge                                                                             |
| Light week                       | Könnyített hét; lighter week: könnyebb hét | own knowledge                                                                             |
| Break                            | Szünet                                     | own knowledge                                                                             |
| Taper                            | ráhangolódás                               | own knowledge                                                                             |
| Half marathon                    | Félmaraton; short: Félmar.                 | own knowledge                                                                             |
| State of mind                    | Hozzáállás                                 | own knowledge                                                                             |
| Strength                         | Erősítés; strength session: erőnléti edzés | Erőnléti edzés: `activities.types.strengthTraining`; Erősítés: own knowledge              |
| Reps in reserve                  | ismétlés tartalékban                       | own knowledge                                                                             |
| Strides, surges                  | Gyorsítások                                | own knowledge                                                                             |
