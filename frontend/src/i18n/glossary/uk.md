# Ukrainian glossary

Fixes the Ukrainian of the terms listed in `terms.md` for the fork texts.
Register: the polite plural (ви), as the Ukrainian of the site already uses it (`settings.subtitle`: "Керуйте своїм екземпляром та обліковим записом"); buttons keep the infinitive the site's buttons use (`activities.gear.save`: "Зберегти").
A term marked "own knowledge" has no Ukrainian in the site's other texts to follow: the translator chose it from their own knowledge of the language, and no native speaker has checked it.
Units stay in Latin letters as the code writes them (`km`, `min`, `bpm`), as the site's other Ukrainian texts do (`units.json`).
Plural: three forms, `one | few | many` (1, 21… / 2–4, 22–24… / 5–20, 25…); the `one` form serves 21 and 31 too, so it carries the number. A number in a sentence with no plural forms is followed by an abbreviation that does not change (дн., тиж., год, повт.) or comes after a colon.
Track and lane: стадіон for the athletics track, доріжка for a lane, own knowledge.
Lap: коло, as the site's other texts do (`activities.laps.lap`); a repetition: повторення (повт. when short).
Block of the cycle: блок. A word the code inserts stays in the nominative: the sentence names it in quotes («…») or after a colon.
The two strength sessions: А and Б, Cyrillic letters.
VMA: МАШ (максимальна аеробна швидкість), own knowledge.

| English term                     | Ukrainian                                                     | Where the Ukrainian comes from                                                                                              |
| -------------------------------- | ------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------- |
| Training status                  | Статус тренувань                                              | own knowledge, built on `activities.types.workout` (Тренування) and `health.sleep.detail.hrv` (Статус HRV)                  |
| Training status, short nav label | Тренування                                                    | `activities.types.workout`                                                                                                  |
| Load                             | Навантаження                                                  | own knowledge                                                                                                               |
| Fitness                          | Форма                                                         | own knowledge                                                                                                               |
| Predicted times                  | Прогноз часу                                                  | own knowledge                                                                                                               |
| Recovery                         | Відновлення                                                   | own knowledge                                                                                                               |
| Session                          | Інтенсивне тренування; any session: тренування                | own knowledge; тренування: `activities.types.workout`                                                                       |
| Easy run                         | Легкий біг                                                    | own knowledge; біг: `activities.types.run`                                                                                  |
| Long run                         | Довгий біг                                                    | own knowledge; біг: `activities.types.run`                                                                                  |
| Rest                             | Відпочинок                                                    | own knowledge                                                                                                               |
| Race                             | Змагання                                                      | own knowledge                                                                                                               |
| Race day                         | День змагань                                                  | own knowledge                                                                                                               |
| Threshold                        | Поріг                                                         | own knowledge                                                                                                               |
| VO2max                           | VO2max                                                        | own knowledge                                                                                                               |
| Hills                            | Підйоми                                                       | own knowledge                                                                                                               |
| Pace                             | Темп                                                          | `activities.list.columns.pace`                                                                                              |
| Aerobic base pace                | Темп аеробної бази                                            | own knowledge, built on Темп                                                                                                |
| HRV                              | HRV                                                           | `health.sleep.detail.hrv` (Статус HRV)                                                                                      |
| Resting pulse                    | Пульс у спокої                                                | `health.rhr.title`                                                                                                          |
| Sleep                            | Сон                                                           | `health.sleep.title`                                                                                                        |
| How you feel                     | Самопочуття                                                   | own knowledge                                                                                                               |
| Easy, Sustained, Fast            | Легко, Інтенсивно, Швидко                                     | own knowledge                                                                                                               |
| Warm-up, Cool-down               | Розминка, Заминка                                             | own knowledge                                                                                                               |
| Light week                       | Легкий тиждень                                                | own knowledge; тиждень: `summary.viewType.week`                                                                             |
| Break                            | Перерва                                                       | own knowledge                                                                                                               |
| Taper                            | Підведення                                                    | own knowledge                                                                                                               |
| Half marathon                    | Напівмарафон; short: Напівмар.                                | own knowledge                                                                                                               |
| State of mind                    | Режим                                                         | own knowledge                                                                                                               |
| Strength                         | Сила; strength training: Силове тренування; the sport: Силові | Силове тренування: `activities.types.strengthTraining`; Силові: `settings.goals.activityType.strength`; Сила: own knowledge |
| Reps in reserve                  | Повторення в запасі                                           | own knowledge                                                                                                               |
| Strides, surges                  | Прискорення                                                   | own knowledge                                                                                                               |
| Split times                      | Проміжні часи                                                 | own knowledge                                                                                                               |
