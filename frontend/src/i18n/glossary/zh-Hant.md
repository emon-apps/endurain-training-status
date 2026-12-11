# Traditional Chinese glossary

Fixes the Traditional Chinese (zh-Hant) of the terms listed in `terms.md` for the fork texts.
Register: 您, as the Chinese of the site already uses it (`settings.subtitle`: "管理您的執行個體與帳戶").
A term marked "own knowledge" has no Chinese in the site's other texts to follow: the translator chose it from their own knowledge of the language, and no native speaker has checked it.
Vocabulary: the Traditional Chinese of the site, which is that of Taiwan (伺服器, 應用程式, 資料, 儲存, 預設), not the Simplified Chinese converted character by character.
Plural: Chinese has one form; no message holds the plural separator `|`.
Units: a distance, speed, heart rate or HRV unit stays Latin as the English writes it (`km`, `/km`, `km/h`, `m`, `kg`, `bpm`, `ms`), since the code writes `/km` itself; a time unit is said in Chinese (`30 分鐘配速`, `7 天`, `3 個月`), and so is a unit the English spells out (公尺, 小時, 公里數). No Chinese unit where the English has none.
Punctuation: full-width （，。：？！） in sentences, and 「」 for a quoted name, as the site's other texts do (`gears`, `search`). A space on each side of a variable or a Latin word (`{days} 天`, `HRV 狀態`), none around a Chinese word the code inserts (`{block}週期`); the short period labels drop it (`3個月`) to stay narrow.
Session: 訓練 for any session; 強度課 for the hard session that the English also calls Session, and for the count of hard sessions; 組 for a repetition of an interval session.
Block and phase: 週期 for a block (`{block}週期`), 階段 for a race phase.
Cadence: 踏頻, as the site's other texts do (`activities.streams.cadence`); units 步/分 and 轉/分 from `units.spm` and `units.rpm`.
Track and lane: 跑道 for the athletics track, after `activities.types.trackRun` (跑道跑步); 道次 for a lane (第 1 道).
VMA: 最大有氧速度, own knowledge; the VO2max block stays 最大攝氧量.
Heart rate strap: 心率帶, own knowledge.
Data: 數據 for the figures, as the site's health texts do (`health.dashboard.labelNoData`: "無數據"); 資料 for what the app stores.

| English term                     | Traditional Chinese                   | Where the Chinese comes from                                       |
| -------------------------------- | ------------------------------------- | ------------------------------------------------------------------ |
| Training status                  | 訓練狀態                              | own knowledge                                                      |
| Training status, short nav label | 訓練                                  | `activities.types.workout`                                         |
| Load                             | 負荷; the page: 訓練負荷              | own knowledge                                                      |
| Fitness                          | 體能                                  | own knowledge                                                      |
| Predicted times                  | 成績預測; tab: 預測                   | own knowledge                                                      |
| Recovery                         | 恢復                                  | own knowledge                                                      |
| Session                          | 訓練; the hard session: 強度課        | 訓練: `activities.types.workout`; 強度課: own knowledge            |
| Easy run                         | 輕鬆跑                                | 跑: `activities.types.run` (跑步); 輕鬆跑: own knowledge           |
| Long run                         | 長距離跑                              | own knowledge                                                      |
| Rest                             | 休息                                  | own knowledge                                                      |
| Race                             | 比賽                                  | own knowledge                                                      |
| Race day                         | 比賽日                                | own knowledge                                                      |
| Threshold                        | 閾值; the session: 閾值跑             | own knowledge                                                      |
| VO2max                           | 最大攝氧量                            | own knowledge                                                      |
| Hills                            | 爬坡; the session: 爬坡跑             | own knowledge                                                      |
| Pace                             | 配速                                  | `activities.list.columns.pace`                                     |
| Aerobic base pace                | 有氧基礎配速                          | own knowledge, built on 配速                                       |
| HRV                              | HRV                                   | `health.sleep.detail.hrv` (HRV 狀態)                               |
| Resting pulse                    | 靜止心率                              | `health.rhr.title`                                                 |
| Sleep                            | 睡眠                                  | `health.sleep.title`                                               |
| How you feel                     | 自我感覺; the fatigue rated: 自評疲勞 | own knowledge                                                      |
| Easy, Sustained, Fast            | 輕鬆, 較強, 快速                      | own knowledge                                                      |
| Warm-up, Cool-down               | 熱身, 緩和跑; lap table: 緩和         | own knowledge                                                      |
| Light week                       | 減量週                                | 週: `summary.viewType.week`; 減量: own knowledge                   |
| Break                            | 休整                                  | own knowledge                                                      |
| Taper                            | 賽前減量                              | own knowledge                                                      |
| Half marathon                    | 半程馬拉松; short: 半馬               | own knowledge                                                      |
| State of mind                    | 訓練心態                              | own knowledge                                                      |
| Strength                         | 重量訓練; the block: 肌力             | 重量訓練: `activities.types.strengthTraining`; 肌力: own knowledge |
| Reps in reserve                  | 餘力 (保留 2 次餘力)                  | own knowledge                                                      |
| Strides, surges                  | 加速跑                                | own knowledge                                                      |
