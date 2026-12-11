# Simplified Chinese glossary

Fixes the Simplified Chinese (zh-Hans) of the terms listed in `terms.md` for the fork texts.
Register: 您, as the Chinese of the site already uses it (`settings.subtitle`: "管理您的实例和账户").
A term marked "own knowledge" has no Chinese in the site's other texts to follow: the translator chose it from their own knowledge of the language, and no native speaker has checked it.
Plural: Chinese has one form; no message holds the plural separator `|`.
Units: a distance, speed, heart rate or HRV unit stays Latin as the English writes it (`km`, `/km`, `km/h`, `m`, `kg`, `bpm`, `ms`), since the code writes `/km` itself; a time unit is said in Chinese (`30 分钟配速`, `7 天`, `3 个月`), and so is a unit the English spells out (米, 小时, 公里数). No Chinese unit where the English has none.
Punctuation: full-width （，。：？！） in sentences. A space on each side of a variable or a Latin word (`{days} 天`, `HRV 状态`), none around a Chinese word the code inserts (`{block}周期`); the short period labels drop it (`3个月`) to stay narrow.
Session: 训练 for any session; 强度课 for the hard session that the English also calls Session; 组 for a repetition of an interval session.
Block and phase: 周期 for a block (`{block}周期`), 阶段 for a race phase.
Cadence: 踏频, as the site's other texts do (`activities.streams.cadence`, `activities.metrics.avgCadence`), though runners say 步频; units 步/分 and 转/分 from `units.spm` and `units.rpm`.
Track and lane: 田径场 for the athletics track, after `activities.types.trackRun` (田径跑步); 跑道 for a lane (第 1 跑道).
VMA: 最大有氧速度, own knowledge; the VO2max block stays 最大摄氧量.
Heart rate strap: 心率带, own knowledge.

| English term                     | Simplified Chinese                    | Where the Chinese comes from                             |
| -------------------------------- | ------------------------------------- | -------------------------------------------------------- |
| Training status                  | 训练状态                              | own knowledge                                            |
| Training status, short nav label | 训练                                  | `activities.workout.title`                               |
| Load                             | 负荷; the page: 训练负荷              | own knowledge                                            |
| Fitness                          | 体能                                  | own knowledge                                            |
| Predicted times                  | 成绩预测; tab: 预测                   | own knowledge                                            |
| Recovery                         | 恢复                                  | own knowledge                                            |
| Session                          | 训练; the hard session: 强度课        | own knowledge                                            |
| Easy run                         | 轻松跑                                | 跑: `activities.types.run` (跑步); 轻松跑: own knowledge |
| Long run                         | 长距离跑                              | own knowledge                                            |
| Rest                             | 休息                                  | own knowledge                                            |
| Race                             | 比赛                                  | own knowledge                                            |
| Race day                         | 比赛日                                | own knowledge                                            |
| Threshold                        | 阈值; the session: 阈值跑             | own knowledge                                            |
| VO2max                           | 最大摄氧量                            | own knowledge                                            |
| Hills                            | 爬坡; the session: 爬坡跑             | own knowledge                                            |
| Pace                             | 配速                                  | `activities.list.columns.pace`                           |
| Aerobic base pace                | 有氧基础配速                          | own knowledge, built on 配速                             |
| HRV                              | HRV                                   | `health.sleep.detail.hrv` (HRV 状态)                     |
| Resting pulse                    | 静息心率                              | `health.rhr.title`                                       |
| Sleep                            | 睡眠                                  | `health.sleep.title`                                     |
| How you feel                     | 自我感觉; the fatigue rated: 自评疲劳 | own knowledge                                            |
| Easy, Sustained, Fast            | 轻松, 较强, 快速                      | own knowledge                                            |
| Warm-up, Cool-down               | 热身, 放松                            | own knowledge                                            |
| Light week                       | 减量周                                | 周: `summary.viewType.week`; 减量: own knowledge         |
| Break                            | 休整                                  | own knowledge                                            |
| Taper                            | 赛前减量                              | own knowledge                                            |
| Half marathon                    | 半程马拉松; short: 半马               | own knowledge                                            |
| State of mind                    | 训练心态                              | own knowledge                                            |
| Strength                         | 力量训练; the block: 力量             | `activities.types.strengthTraining`                      |
| Reps in reserve                  | 余力 (保留 2 次余力)                  | own knowledge                                            |
| Strides, surges                  | 加速跑                                | own knowledge                                            |
