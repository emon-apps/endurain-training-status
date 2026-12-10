# Turkish glossary

Fixes the Turkish of the terms listed in `terms.md` for the fork texts.
Register: siz, as the Turkish of the site already uses it (`settings.subtitle`: "Örneğinizi ve hesabınızı yönetin"); a sentence asks with the -in ending (tekrar deneyin), a button keeps the bare verb (Kaydet, Tekrar dene), as the site does.
A term marked "own knowledge" has no Turkish in the site's other texts to follow: the translator chose it from their own knowledge of the language, and no native speaker has checked it.
Track and lane: pist for the athletics track, following the site's `activities.types.trackRun` (Pist koşusu), and kulvar for a lane (own knowledge). Koşu bandı is the treadmill of `activities.types.treadmillRun`, so the fork texts never use it; a race course is parkur, never pist.
Heart rate in full is kalp atış hızı, as the site writes it; in a column, Ort. nabız as `activities.list.columns.avgHr` and Maks. nabız beside it, not the Maks. KAH of `health.sleep.detail.maxHeartRate`.
A race time shown as a result, predicted, run or planned, is a derece (own knowledge); a length of time, and the field where a time is typed, is a süre, as in `activities.list.columns.duration`.
Jump rope: Atlama ipi for the rope, as `activities.types.jumpRope`; İp atlama for the exercise (own knowledge).
VMA stays VMA, as in the English text.
A word the code puts into a sentence takes no suffix: it comes after a colon, in brackets, as a plain subject, or before a word that carries the suffix itself ({day} tarihli, {block} bloğu, {days} günlük). A date the code writes is abbreviated by the browser.
A plural message has two forms, one | other; Turkish does not put a noun in the plural after a number, so both forms are written the same.
The code upper-cases with the reader's locale (`toLocaleUpperCase`, and CSS `capitalize` under the document's `lang`), so a word starting with i or ı keeps its own capital.

| English term                     | Turkish                                         | Where the Turkish comes from                                                              |
| -------------------------------- | ----------------------------------------------- | ----------------------------------------------------------------------------------------- |
| Training status                  | Antrenman durumu                                | Antrenman: `activities.types.workout`; durum as in `health.sleep.detail.hrv` (HRV durumu) |
| Training status, short nav label | Antrenman                                       | `activities.types.workout`                                                                |
| Load                             | Yük                                             | `trainingStatus.load.weekly` already read Haftanın yükü                                   |
| Fitness                          | Form                                            | own knowledge                                                                             |
| Predicted times                  | Tahmini dereceler; tab: Tahminler               | Tahmini: `trainingStatus.data.estimatedShare` (Tahmini yük); derece: own knowledge        |
| Recovery                         | Toparlanma                                      | own knowledge                                                                             |
| Session                          | Antrenman; strength session: kuvvet antrenmanı  | `activities.types.workout`, `activities.types.strengthTraining`                           |
| Easy run                         | Kolay koşu                                      | Koşu: `activities.types.run`; Kolay: own knowledge                                        |
| Long run                         | Uzun koşu                                       | Koşu: `activities.types.run`; Uzun: own knowledge                                         |
| Rest                             | Dinlenme                                        | `health.rhr.title` (Dinlenme kalp atış hızı)                                              |
| Race                             | Yarış                                           | own knowledge                                                                             |
| Race day                         | Yarış günü                                      | own knowledge                                                                             |
| Threshold                        | Eşik                                            | own knowledge                                                                             |
| VO2max                           | VO2max                                          | own knowledge                                                                             |
| Hills                            | Yokuş                                           | own knowledge                                                                             |
| Pace                             | Tempo                                           | `activities.list.columns.pace`                                                            |
| Aerobic base pace                | Temel dayanıklılık temposu                      | own knowledge, built on Tempo                                                             |
| HRV                              | HRV                                             | `health.sleep.detail.hrv` (HRV durumu)                                                    |
| Resting pulse                    | Dinlenme nabzı                                  | Dinlenme: `health.rhr.title`; nabız: `activities.list.columns.avgHr` (Ort. nabız)         |
| Sleep                            | Uyku                                            | `health.sleep.title`                                                                      |
| How you feel                     | yorgunluk hissi; rated fatigue: yorgunluk puanı | own knowledge                                                                             |
| Easy, Sustained, Fast            | Kolay, Yoğun, Hızlı                             | Yoğun: built on `activities.laps.intensity` (Yoğunluk); the rest own knowledge            |
| Warm-up, Cool-down               | Isınma, Soğuma                                  | own knowledge                                                                             |
| Light week                       | Hafif hafta; lighter week: daha hafif hafta     | Hafta: `summary.viewType.week`; Hafif: `health.sleep.form.light` (Hafif uyku)             |
| Break                            | Mola; on a break: Molada                        | own knowledge                                                                             |
| Taper                            | yük azaltma                                     | own knowledge, built on Yük                                                               |
| Half marathon                    | Yarı maraton; short: Yarı                       | own knowledge                                                                             |
| State of mind                    | Yaklaşım                                        | own knowledge                                                                             |
| Strength                         | Kuvvet; strength session: kuvvet antrenmanı     | `settings.goals.activityType.strength`, `activities.types.strengthTraining`               |
| Reps in reserve                  | tekrar yedekte                                  | own knowledge                                                                             |
| Strides, surges                  | Hızlanma                                        | own knowledge                                                                             |
