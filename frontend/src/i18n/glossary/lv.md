# Latvian glossary

Fixes the Latvian of the terms listed in `terms.md` for the fork texts.
Register: jūs, as the Latvian of the site already uses it (`settings.subtitle`: "Pārvaldiet savu instanci un kontu").
A term marked "own knowledge" has no Latvian in the site's other texts to follow: the translator chose it from their own knowledge of the language, and no native speaker has checked it.
Track and lane: trase for the athletics track, following the site's `activities.types.trackRun` (Skrējiens trasē), and celiņš for a lane (own knowledge). Skrejceļš is the treadmill of `activities.types.treadmillRun`, so the fork texts never use it; a race course is maršruts, never trase.
Resting pulse follows `health.rhr.title` (Miera sirdsdarbība); in a column, Maks. pulss and Vid. pulss as in `activities.list.columns.avgHr` (Vid. pulss).
Jump rope: the site's `activities.types.jumpRope` (Ložu trauciens) is not the rope; the fork texts say Lecamaukla for the rope and Lēkšana ar auklu for the exercise (own knowledge).
VMA stays VMA, as in the English text.
Sacensības (race) has no singular: it takes plural verbs and adjectives even for one race.
A word the code puts into a sentence stays in the nominative: it comes after a colon, in brackets, in quotes, or as a plain subject. A date the code writes is abbreviated by the browser and takes no ending.
A plural message has three forms, zero | one | other, in that order: 1, 21, 31 (not 11) take the singular (aplis), every other number the plural (apļi); 0, 10 to 20, 30, 40 use the zero form, written the same as the other form, as the site's `settings.goals.count` does. An object takes the accusative (atkārtojumu, atkārtojumus).
A number in a message without plural forms is followed by an abbreviation that holds for every number: d. (days), ned. (weeks), min, h, atk. (repetitions).

| English term                     | Latvian                                        | Where the Latvian comes from                                                                      |
| -------------------------------- | ---------------------------------------------- | ------------------------------------------------------------------------------------------------- |
| Training status                  | Treniņu statuss                                | Treniņš: `activities.types.workout`; statuss as in `health.sleep.detail.hrv` (HRV statuss)        |
| Training status, short nav label | Treniņi                                        | `activities.types.workout` (Treniņš), in the plural                                               |
| Load                             | Slodze                                         | `trainingStatus.load.weekly` already read Nedēļas slodze                                          |
| Fitness                          | Forma                                          | own knowledge                                                                                     |
| Predicted times                  | Prognozētie laiki; tab: Prognozes              | own knowledge; Laiks: `activities.metrics.time`                                                   |
| Recovery                         | Atjaunošanās                                   | own knowledge                                                                                     |
| Session                          | Treniņš; strength session: spēka treniņš       | `activities.types.workout`, `activities.types.strengthTraining`                                   |
| Easy run                         | Viegls skrējiens                               | Skrējiens: `activities.types.run`; Viegls: own knowledge                                          |
| Long run                         | Garais skrējiens                               | Skrējiens: `activities.types.run`; Garais: own knowledge                                          |
| Rest                             | Atpūta                                         | own knowledge                                                                                     |
| Race                             | Sacensības (plural only)                       | own knowledge                                                                                     |
| Race day                         | Sacensību diena                                | own knowledge                                                                                     |
| Threshold                        | Slieksnis                                      | own knowledge                                                                                     |
| VO2max                           | VO2max                                         | own knowledge                                                                                     |
| Hills                            | Kāpumi                                         | own knowledge; Augstuma ieguvums of `activities.metrics.elevationGain` is the metres climbed      |
| Pace                             | Temps                                          | `activities.list.columns.pace`                                                                    |
| Aerobic base pace                | Aerobais temps                                 | own knowledge, built on Temps                                                                     |
| HRV                              | HRV                                            | `health.sleep.detail.hrv` (HRV statuss)                                                           |
| Resting pulse                    | Miera sirdsdarbība                             | `health.rhr.title`                                                                                |
| Sleep                            | Miegs                                          | `health.sleep.title`                                                                              |
| How you feel                     | pašsajūta; rated fatigue: novērtētais nogurums | own knowledge                                                                                     |
| Easy, Sustained, Fast            | Viegli, Spraigi, Ātri                          | own knowledge                                                                                     |
| Warm-up, Cool-down               | Iesildīšanās, Atsildīšanās                     | own knowledge                                                                                     |
| Light week                       | Viegla nedēļa; lighter week: vieglāka nedēļa   | Nedēļa: `summary.viewType.week`; Viegla: own knowledge                                            |
| Break                            | Pārtraukums                                    | own knowledge                                                                                     |
| Taper                            | slodzes samazināšana                           | own knowledge, built on Slodze                                                                    |
| Half marathon                    | Pusmaratons; short: Pusmar.                    | own knowledge                                                                                     |
| State of mind                    | Noskaņojums                                    | own knowledge                                                                                     |
| Strength                         | Spēks; strength session: spēka treniņš         | Spēks: `settings.goals.activityType.strength`; Spēka treniņš: `activities.types.strengthTraining` |
| Reps in reserve                  | atkārtojumi rezervē                            | own knowledge                                                                                     |
| Strides, surges                  | Paātrinājumi                                   | own knowledge                                                                                     |
