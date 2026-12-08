# Glossary terms

This file lists the terms to fix in every language.
The branch that translates a language writes its `<code>.md` in this folder; that file fixes the terms of the language.
Each language gets its own file so that two branches never collide.
Columns: the English term, its French, and a key whose text carries the term.

| English term                     | French                          | Reference key (`trainingStatus.` unless stated)         |
| -------------------------------- | ------------------------------- | ------------------------------------------------------- |
| Training status                  | Statut d'entraînement           | `title`                                                 |
| Training status, short nav label | Entraînement                    | `nav.trainingStatus` (file `nav.json`)                  |
| Load                             | Charge                          | `nav.load`                                              |
| Fitness                          | Forme                           | `nav.fitness`                                           |
| Predicted times                  | Prédictions de chronos          | `predictions.title`                                     |
| Recovery                         | Récupération                    | `recovery.title`                                        |
| Session                          | Séance                          | `today.titles.quality`                                  |
| Easy run                         | Footing facile                  | `today.titles.easy`                                     |
| Long run                         | Sortie longue                   | `today.titles.long`                                     |
| Rest                             | Repos                           | `today.titles.rest`                                     |
| Race                             | Course, compétition             | `week.legend.race`, `predictions.confirmed`             |
| Race day                         | Jour de course                  | `today.titles.race`                                     |
| Threshold                        | Seuil                           | `today.week.blocks.threshold`                           |
| VO2max                           | VMA                             | `today.week.blocks.vo2max`                              |
| Hills                            | Côtes                           | `today.week.blocks.hills`                               |
| Pace                             | Allure                          | `fitness.threshold30`                                   |
| Aerobic base pace                | Allure d'endurance fondamentale | `fitness.series`                                        |
| HRV                              | VFC                             | `recovery.names.hrv`                                    |
| Resting pulse                    | Pouls au repos                  | `recovery.names.resting_hr`                             |
| Sleep                            | Sommeil                         | `recovery.names.sleep`                                  |
| How you feel                     | Fatigue ressentie               | `recovery.names.fatigue`                                |
| Easy, Sustained, Fast            | Facile, Soutenu, Rapide         | `activity.low`, `activity.high`, `activity.fast`        |
| Warm-up, Cool-down               | Échauffement, Retour au calme   | `session.warmup`, `session.cooldown`                    |
| Light week                       | Semaine allégée                 | `status.recovery.label`                                 |
| Break                            | Pause                           | `today.titles.pause`                                    |
| Taper                            | Affûtage                        | `raceGoal.phases.taper`                                 |
| Half marathon                    | Semi                            | `raceGoal.kinds.half`                                   |
| State of mind                    | État d'esprit                   | `intent.title`                                          |
| Strength                         | Renfo                           | `strength.titles.a`                                     |
| Reps in reserve                  | Répétitions en réserve          | `strength.reserve`                                      |
| Strides, surges                  | Lignes droites, accélérations   | `today.titles.surges`, server catalogue `titles.surges` |
