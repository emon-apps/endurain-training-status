# Lithuanian glossary

Fixes the Lithuanian of the terms listed in `terms.md` for the fork texts.
Register: jūs, as the Lithuanian of the site already uses it (`settings.subtitle`: "Tvarkykite savo instanciją ir paskyrą").
A term marked "own knowledge" has no Lithuanian in the site's other texts to follow: the translator chose it from their own knowledge of the language, and no native speaker has checked it.
Track and lane: stadionas for the athletics track, takelis for a lane (own knowledge). The site's `activities.types.trackRun` (Bėgimas takelyje) and `activities.types.treadmillRun` (Bėgimas bėgimo takeliu) already use takelis for a track and a treadmill, so the fork texts never call the track takelis.
Resting pulse follows `health.rhr.title` (Ramybės pulsas); in a column, Maks. pulsas and Vid. pulsas as in `activities.metrics.maxHr` and `activities.list.columns.avgHr`.
VMA stays VMA, as in the English text.
Varžybos (race) has no singular: it takes plural verbs and adjectives even for one race.
A word the code puts into a sentence stays in the nominative: it comes after a colon, in brackets, or as a plain subject. A date the code writes reads 12-09 and takes no ending.
A plural message has three forms, one | few | other: 1, 21, 31 take the singular (ratas), 2 to 9 and 22 to 29 the plural (ratai), 0 and 10 to 20 the genitive plural (ratų); an object takes the accusative (pakartojimą, pakartojimus, pakartojimų).
A number in a message without plural forms is followed by an abbreviation that holds for every number: d. (days), sav. (weeks), min., val. (hours), pak. (repetitions).

| English term                     | Lithuanian                                      | Where the Lithuanian comes from                                                                     |
| -------------------------------- | ----------------------------------------------- | --------------------------------------------------------------------------------------------------- |
| Training status                  | Treniruočių būsena                              | own knowledge; "būsena" as in `health.sleep.detail.hrv` (HRV būsena)                                |
| Training status, short nav label | Treniruotės                                     | `activities.types.workout` (Treniruotė), in the plural                                              |
| Load                             | Krūvis                                          | `trainingStatus.load.weekly` already read Savaitės krūvis                                           |
| Fitness                          | Forma                                           | own knowledge                                                                                       |
| Predicted times                  | Prognozuojami laikai; tab: Prognozės            | own knowledge; Laikas: `activities.metrics.time`                                                    |
| Recovery                         | Atsigavimas                                     | own knowledge                                                                                       |
| Session                          | Treniruotė; strength session: jėgos treniruotė  | `activities.types.workout`, `activities.types.strengthTraining`                                     |
| Easy run                         | Lengvas bėgimas                                 | Bėgimas: `activities.types.run`; Lengvas: own knowledge                                             |
| Long run                         | Ilgas bėgimas                                   | Bėgimas: `activities.types.run`; Ilgas: own knowledge                                               |
| Rest                             | Poilsis                                         | own knowledge                                                                                       |
| Race                             | Varžybos (plural only)                          | own knowledge                                                                                       |
| Race day                         | Varžybų diena                                   | own knowledge                                                                                       |
| Threshold                        | Slenkstis                                       | own knowledge                                                                                       |
| VO2max                           | VO2max                                          | own knowledge                                                                                       |
| Hills                            | Įkalnės                                         | own knowledge; Aukščio prieaugis of `activities.metrics.elevationGain` is the metres climbed        |
| Pace                             | Tempas                                          | `activities.list.columns.pace`                                                                      |
| Aerobic base pace                | Aerobinis tempas                                | own knowledge, built on Tempas                                                                      |
| HRV                              | HRV                                             | `health.sleep.detail.hrv` (HRV būsena)                                                              |
| Resting pulse                    | Ramybės pulsas                                  | `health.rhr.title`                                                                                  |
| Sleep                            | Miegas                                          | `health.sleep.title`                                                                                |
| How you feel                     | savijauta; rated fatigue: jaučiamas nuovargis   | own knowledge                                                                                       |
| Easy, Sustained, Fast            | Lengvas, Spartus, Greitas                       | own knowledge                                                                                       |
| Warm-up, Cool-down               | Apšilimas, Atvėsimas                            | own knowledge                                                                                       |
| Light week                       | Lengva savaitė; lighter week: lengvesnė savaitė | Savaitė: `summary.viewType.week`; Lengva: own knowledge                                             |
| Break                            | Pertrauka                                       | own knowledge                                                                                       |
| Taper                            | krūvio mažinimas                                | own knowledge, built on Krūvis                                                                      |
| Half marathon                    | Pusmaratonis; short: Pusmar.                    | own knowledge                                                                                       |
| State of mind                    | Nusiteikimas                                    | own knowledge                                                                                       |
| Strength                         | Jėga; strength session: jėgos treniruotė        | Jėga: `settings.goals.activityType.strength`; Jėgos treniruotė: `activities.types.strengthTraining` |
| Reps in reserve                  | pakartojimai atsargoje                          | own knowledge                                                                                       |
| Strides, surges                  | Pagreitėjimai                                   | own knowledge                                                                                       |
