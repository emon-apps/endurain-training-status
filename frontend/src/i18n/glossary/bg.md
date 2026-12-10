# Bulgarian glossary

Fixes the Bulgarian of the terms listed in `terms.md` for the fork texts.
Register: the polite plural (Вие), as the Bulgarian of the site already uses it (`settings.subtitle`: "Управлявайте инстанцията и акаунта си"); buttons keep the short imperative the site's buttons use (`activities.gear.save`: "Запази").
A term marked "own knowledge" has no Bulgarian in the site's other texts to follow: the translator chose it from their own knowledge of the language, and no native speaker has checked it.
Units stay in Latin letters as the code writes them (`km`, `min`, `bpm`), as the site's other Bulgarian texts do (`units.json`).
Track and lane: писта for the athletics track, коридор for a lane.
Lap: обиколка, as the site's other texts do (`activities.laps.lap`); a repetition: повторение (повт. when short).
Block of the cycle: блок. A word the code inserts carries no article: the sentence names it in quotes („…“) or after a colon.
VMA: МАС (максимална аеробна скорост), own knowledge.

| English term                     | Bulgarian                                      | Where the Bulgarian comes from                                                                                |
| -------------------------------- | ---------------------------------------------- | ------------------------------------------------------------------------------------------------------------- |
| Training status                  | Тренировъчен статус                            | own knowledge, built on `activities.types.workout` (Тренировка) and `health.sleep.detail.hrv` (Статус на HRV) |
| Training status, short nav label | Тренировки                                     | plural of `activities.types.workout` (Тренировка)                                                             |
| Load                             | Натоварване                                    | own knowledge                                                                                                 |
| Fitness                          | Форма                                          | own knowledge                                                                                                 |
| Predicted times                  | Прогнозни времена                              | own knowledge; time: Време, `activities.laps.time`                                                            |
| Recovery                         | Възстановяване                                 | own knowledge                                                                                                 |
| Session                          | Интензивна тренировка; any session: тренировка | own knowledge; тренировка: `activities.types.workout`                                                         |
| Easy run                         | Леко бягане                                    | own knowledge; бягане: `activities.types.run`                                                                 |
| Long run                         | Дълго бягане                                   | own knowledge; бягане: `activities.types.run`                                                                 |
| Rest                             | Почивка                                        | own knowledge                                                                                                 |
| Race                             | Състезание                                     | own knowledge                                                                                                 |
| Race day                         | Ден на състезанието                            | own knowledge                                                                                                 |
| Threshold                        | Праг                                           | own knowledge                                                                                                 |
| VO2max                           | VO2max                                         | own knowledge                                                                                                 |
| Hills                            | Баири                                          | own knowledge                                                                                                 |
| Pace                             | Темпо                                          | `activities.list.columns.pace`                                                                                |
| Aerobic base pace                | Темпо на аеробната база                        | own knowledge, built on Темпо                                                                                 |
| HRV                              | HRV                                            | `health.sleep.detail.hrv` (Статус на HRV)                                                                     |
| Resting pulse                    | Пулс в покой                                   | `health.rhr.title`                                                                                            |
| Sleep                            | Сън                                            | `health.sleep.title`                                                                                          |
| How you feel                     | Самочувствие                                   | own knowledge                                                                                                 |
| Easy, Sustained, Fast            | Леко, Усилено, Бързо                           | own knowledge                                                                                                 |
| Warm-up, Cool-down               | Загрявка, Разпускане                           | own knowledge                                                                                                 |
| Light week                       | Лека седмица                                   | own knowledge; седмица: `summary.viewType.week`                                                               |
| Break                            | Пауза                                          | own knowledge                                                                                                 |
| Taper                            | Разтоварване                                   | own knowledge                                                                                                 |
| Half marathon                    | Полумаратон; short: Полумар.                   | own knowledge                                                                                                 |
| State of mind                    | Нагласа                                        | own knowledge                                                                                                 |
| Strength                         | Сила; strength training: Силова тренировка     | Сила: `settings.goals.activityType.strength`; Силова тренировка: `activities.types.strengthTraining`          |
| Reps in reserve                  | Повторения в резерв                            | own knowledge                                                                                                 |
| Strides, surges                  | Ускорения                                      | own knowledge                                                                                                 |
| Split times                      | Междинни времена                               | own knowledge                                                                                                 |
