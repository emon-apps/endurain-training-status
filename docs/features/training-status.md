# Training status

Training status reads your own activities and nights and gives you load, form and race predictions drawn from your data. It has five pages: **Today**, **My week**, **Load**, **Predictions** and **Fitness**. Your nights are on the **Fitness** page, and a link at its foot opens **Data**, the data quality page. You move between the five pages with the tabs, or with a sideways swipe.

Everything it shows is a landmark drawn from your data, not a diagnosis. Overtraining can only be established from a measured drop in performance once other causes are ruled out.

This guide explains what each page shows and how its figures are computed. Many figures, such as your heart rates and paces, are your own: this guide says what they are, not their value.

## Where the numbers come from

The **Data** page shows what each figure is built on:

- **Activities analysed**: how many of your activities have been processed, out of the total.
- **Chest strap**: activities with reference-grade heart rate.
- **Wrist sensor**: fine for steady efforts, weaker on intervals.
- **Load estimated**: activities whose load comes from pace or from your usual load, because heart rate was missing or unreliable.
- **Recent activities**: the load of each one and where the measure came from. **Analysis** opens the page of one activity, which also lists what was set aside in it.

### How each activity is checked

Every activity is checked second by second.

- Heart rate is set aside when it leaves the possible range, jumps, freezes, or reads far too high at the start of a run with a dry strap. A check also looks for a wrist sensor locking onto your cadence, but it does not catch every case.
- Speed is set aside without a satellite fix, on jumps and spikes, and when it contradicts your stride. The gradient correction is dropped where the altitude is implausible.

A faulty stretch is removed or rebuilt, not averaged in:

- gaps of up to **30 seconds** are interpolated;
- beyond that, the load of the session is completed by assuming the same intensity as the rest of it;
- best efforts ignore any window with more than **5 %** of unusable speed, or run mostly (more than half of it) on a slope steeper than **15 %**.

Distances within **3 %** of an official race distance are snapped to it, since watches tend to read slightly long on races.

A session's load is taken to be right within **5 %** with a chest strap and within **12 %** with the wrist sensor. These margins are orders of magnitude, not measurements; they give the band around the load curves.

### How much the status can be trusted

The status comes with a confidence level, set by how much data it rests on over the last 28 days:

| Label | When |
| ----- | ---- |
| **Limited data** | The verdict is **Not enough data**, more than 30 % of the load was estimated, or no recovery marker (HRV, resting pulse, sleep) is available |
| **Reliable data** | At least two recovery markers, less than 10 % of the load estimated, and at least half of the load measured with a chest strap |
| **Partial data** | Anything in between |

## The verdict

The **Today** page opens on one verdict about where your training stands today. There are eleven.

| Verdict | What it means | What it calls for |
| ------- | ------------- | ------------ |
| **Not enough data** | At least six weeks of regular activity are needed before a status means anything. | |
| **Possible illness** | Resting pulse well above your usual for two nights. | Ease off until it comes back down. |
| **On a break** | You declared a break: days without running do not count as a loss of form. | |
| **Losing fitness** | Hardly any training in recent weeks. | Restart with easy runs. |
| **Returning** | You are coming back after a break. | Build up gradually. |
| **Watch your fatigue** | You are doing more than usual and recovering less well. | Back off for a few days. |
| **Light week** | A much lighter week than usual: ideal to recover or before a race. | |
| **Improving** | You are training more and your times follow. | |
| **Load rising** | You are training more than a month ago. | A race or an all-out session will tell whether you are improving. |
| **Load falling** | You have been training less for a month. | If that is not intended, build back up gradually. |
| **Steady** | Same training as a month ago. | |

### The two load measures

The verdict compares two things, both computed on finished days only. The current day only counts from the next day.

- **Load, last 7 days**: the load of the last seven finished days, divided by the weekly mean of the four weeks before them.
- **4-week trend**: the change in your usual load (the six-week average) over the last four weeks.

### Thresholds

The rules use these fixed values:

| Constant | Value | Used for |
| -------- | ----- | -------- |
| `LOAD_HIGH` | 1.55 (last 7 days at 155 % of the previous 4 weeks, 55 % above) | Watch your fatigue |
| `LOAD_LOW` | 0.65 (last 7 days at 65 % of the previous 4 weeks, 35 % below) | Light week |
| `LOAD_VERY_LOW` | 0.3 (last 7 days at 30 % of the previous 4 weeks) | Losing fitness |
| `VERY_LOW_DAYS` | 14 days | Losing fitness: how long the load must stay very low |
| `TREND_UP` | 0.05 (usual load up 5 % in 4 weeks) | Improving and Load rising |
| `TREND_DOWN` | -0.10 (usual load down 10 % in 4 weeks) | Load falling |
| `IDLE_DAYS` | 14 days | Losing fitness: days without any activity |
| `BREAK_DAYS` | 10 days | Returning: the gap between two activities that counts as a break |
| `MIN_HISTORY_DAYS` | 42 days | Not enough data: the history needed |
| `HOLD_DAYS` | 3 days | How long a new verdict must last before it replaces the one shown |
| `ALERT_CLEAR_DAYS` | 2 days | How long without an alert before an alert verdict leaves |

### The rules, in order

The verdict of a day is the first rule below that matches. Activities count up to the day before.

1. **Not enough data**: the history is shorter than 42 days, or fewer than six activities were analysed in the last 42 days. It is also the verdict when no activity has been analysed yet, and while more than 5 % of your activities are still waiting to be analysed.
2. **Possible illness**: your resting pulse was far above your usual two nights in a row. The alert holds until two nights in a row are back under the limit, or until fewer than two nights of the last week are recorded.
3. **On a break**: you declared a break for this day.
4. **Losing fitness**: on each of the last 14 days, the load of the 7 days before it stayed under 30 % of that of the 4 weeks before them, or you have had no activity for 14 days. This verdict is not given when a day of a declared break falls within the last 14 days: days off you declared explain a low load, not a loss of form.
5. **Returning**: a gap of 10 days or more between two activities that ends within the last eight weeks, and load is coming back up: the last seven days are above the weekly mean of the four weeks before, or the 4-week trend is above zero.
6. **Watch your fatigue**: the load of the last 7 days is more than 55 % above that of your previous 4 weeks, and either at least two recovery markers are unusual or you rated your fatigue as high.
7. **Light week**: the load of the last 7 days is more than 35 % below that of your previous 4 weeks.
8. **Improving** or **Load rising**: your usual load is up more than 5 % in 4 weeks. It is **Improving** when a recent reference time shows you have improved over six weeks: the reference time is no older than 42 days and your level rose by more than its own uncertainty. Otherwise it is **Load rising**.
9. **Load falling**: your usual load is down more than 10 % in 4 weeks.
10. **Steady**: none of the above; your usual load is about the same as 4 weeks ago.

The reasons behind a verdict are your own figures: by how much your load of the last 7 days is above or below that of your previous 4 weeks, or by how much your usual load moved in 4 weeks, and the recovery markers that are off:

- 7-night HRV below your usual range;
- 7-night HRV above your usual range (only when another marker is also off);
- 7-night resting pulse higher than usual;
- you rated your fatigue as high in the last few days;
- more than **45 minutes** less sleep per night this week.

How each marker is read is described under [Recovery](#recovery).

### A verdict must hold for several days

To avoid a verdict that flips back and forth, the verdict of each of the last 30 days is worked out again every day:

- a new verdict must last **3 days** in a row before it replaces the one shown;
- **Possible illness** and **Watch your fatigue** show at once, and leave once **2 days** have passed without either;
- **Not enough data** and **On a break** come and go at once: a break is something you declared.

When the very last days say otherwise, the verdict is held: it only changes if that holds for 3 days. Its reasons are those of the last day that gave it.

### Caution

When one recovery marker is off today and the verdict is not already an alert, that one sign of fatigue replaces what the verdict calls for: keep the next few days easy. The markers that are off join the reasons.

### Maximum heart rate

All load figures depend on the maximum heart rate in your profile. When a chest strap recorded, on a run of the last two years, a heart rate held for at least 20 seconds that is more than 2 bpm above the value in your profile, and the reading is right, raise your maximum heart rate.

## Load

The **Load** page shows what you did, all sports together.

### How a session's load is computed

Each session's load is Banister's training impulse: every second is weighted by how far your heart rate sits between rest and maximum, with an exponential weight for high intensities. It needs only your resting and maximum heart rate, both measured, and no threshold estimate.

When heart rate is missing or unreliable, the load is estimated:

- from grade-adjusted pace, through your own relation between heart rate and pace (margin assumed: **20 %**);
- failing that, from your usual load per minute for that sport (margin assumed: **40 %**).

These margins are orders of magnitude, not measurements. The share of the last 4 weeks' load estimated from pace, for lack of reliable heart rate, is counted too.

### The load chart

The two lines are your average load per day, over about one week and over about six weeks (exponentially weighted averages). The band shows the uncertainty on the usual load. They summarise what you did; they are not measures of fitness or fatigue.

The status compares your last seven finished days with your previous four weeks: a marker against your own habit, not an injury risk indicator. The current day only counts from the next day, and a new status has to hold for **3 days** before it replaces the previous one.

### Intensity zones

Time is split into three heart rate zones, **Easy**, **Moderate** and **Hard**, over the last 4 weeks and the last 12 weeks.

- A second counts as hard if heart rate is above your threshold, or if grade-adjusted pace is faster than your one-hour pace, because heart rate lags in short intervals.
- The upper limit is estimated from your races when at least two races of the last two years give it. Otherwise it is a default, not personalised: your resting heart rate plus 87 % of your heart rate reserve.
- The lower limit cannot be estimated reliably from heart rate and pace alone. It is a default, your resting heart rate plus 72 % of your heart rate reserve, until you enter your first threshold (VT1) in the **Balance · 4 weeks** card.

### Long runs

A run of the last 7 days more than **10 %** longer than the longest of the previous **30 days** counts as a jump in distance. In a study of 5,205 runners, such a run went with more overuse injuries: such a jump raises injury risk.

## Easy, sustained and fast

The **Balance · 4 weeks** card describes how your last four weeks were split. It describes what you did. What you should do depends on your goal, which it does not know.

### Easy and sustained

Easy and sustained are the share of the load of your endurance sports below and above your first threshold (VT1), the heart rate up to which you can hold a conversation.

- **Threshold not set**: it is not measured, so it defaults to a heart rate worked out from your profile, and the shares come as a range: what **5 bpm** less or more would give. Until you enter it, the split is not judged.
- **Threshold entered by you**: the shares are given as single values, and the split is described in words:

| Easy share of the load | Described as |
| ---------------------- | ------------ |
| 80 % or more | Almost all easy |
| From 60 % to under 80 % | Mostly easy, with some sustained work |
| Under 60 % | A lot of sustained work |

**Your first threshold (VT1)** is entered in beats per minute. **Back to the default** removes it. A value that is not between your resting heart rate and your one-hour heart rate is ignored. A value that is not a heart rate is refused.

Other activities (outside endurance sports) are not split: only their share of your total load is counted.

### Fast

Fast is the time run faster than your 30-minute pace, slope taken into account, in stretches of at least **10 seconds**, which leaves out GPS jumps.

Each minute counts more the faster it is:

- in full from **10 %** faster than your 30-minute speed;
- for half midway;
- next to nothing just faster than your 30-minute pace.

A tempo run a little too fast therefore weighs little. The card also gives the time without this weighting. Heart rate reacts too slowly to see such stretches.

The yardstick is your average over the last twelve months (thirteen four-week periods, available once there are at least three): a habit, not a target.

Each activity's analysis lists its fast stretches, every stretch faster than your 30-minute pace, slope taken into account.

## Fitness

The **Fitness** page shows the paces you can hold, and how they change.

### One-hour and 30-minute paces

Your 1-hour pace is the level tracked by the prediction model, set by your races and best efforts (see [Race-time predictions](#race-time-predictions)). The 30-minute pace follows from your endurance profile. The heart rates given for these paces are estimates drawn from those of your races.

The chart of your one-hour pace over time comes from your races and best efforts: it jumps after a good time and holds while you keep training; it eases slowly after weeks at a clearly reduced load. The band is its likely range; it widens away from a reference time. The 30-minute pace follows the same curve, a little faster.

### Aerobic base pace

Between two reference times, your easy runs with a strap show which way your fitness is heading, without a test.

- From runs recorded with a chest strap, two-minute stretches at an even pace are kept, corrected for gradient and for heart rate drift over the run.
- The aerobic base pace is the pace you hold at a fixed heart rate, **59 %** of your heart rate reserve, after **30 minutes** of running, gradient taken into account. Your heart rate reserve runs from your resting to your maximum heart rate.
- Only running done near that heart rate counts (within 7 % of the reserve): fast sessions are left out. It is computed from your runs of the last **6 weeks**.
- On trails the pace is slower than on the road at the same heart rate.

Your resting heart rate is the median of your last **28 nights**. Without night data, a resting heart rate of **50 bpm** is assumed.

A faster pace at the same heart rate usually means better fitness, but heat, fatigue and terrain move it too. Look at the trend over several months. This index follows your form between hard efforts but does not set the race predictions: it drifts by several percent with season and conditions.

### Recovery

The **Fitness** page also shows your nights, under **Recovery**, to read alongside your load. Each marker is read as an average over the last seven nights and needs at least three of them.

- **HRV (heart rate variability)**: the seven-night average is compared with your own range, drawn from the **60 nights** that end a week before (about two months), once at least 14 of them are recorded. A single night says little. Only a value below the range counts as a sign of fatigue; a value above it only counts when another marker is unusual too. On the HRV chart, the band is that range.
- **Resting pulse**: compared with your usual, drawn from the four weeks that end a week before. It is a good marker of illness and a poor marker of chronic overload.
- **Sleep**: only total duration is used. Watches measure it acceptably but are unreliable for sleep stages, so stages and sleep scores are ignored. Sleep counts as below usual when the seven-night average is more than **45 minutes** under your usual night; it is flagged as short under **7 hours**.

#### How you feel

Your own feeling is the most sensitive marker according to research, ahead of any sensor. It is optional and nothing breaks without it.

Rate before training, thinking of your legs and energy rather than your mood. Tapping the same level again clears it.

| Level | Label | Description |
| ----- | ----- | ----------- |
| 1 | **Fresh** | Rested, legs light, eager to train. |
| 2 | **Good** | Normal energy, no heaviness. |
| 3 | **Average** | Some tiredness that fades once warmed up. |
| 4 | **Tired** | Heavy legs, low drive, sessions feel harder than they should. |
| 5 | **Exhausted** | Drained since waking, or sore enough to change how you move. |

A rating of **4** or more, today or on average over the last three days, calls for easy days. When your load is also well above your usual, it is enough to show **Watch your fatigue**.

## Race-time predictions

The **Predictions** page gives what you could run today over 5 km, 10 km, half marathon and marathon, on a flat course in cool weather.

### The model

Predictions use a model in which sustainable speed falls with the logarithm of duration, fitted to large sets of runners. Your level is the speed you can hold for one hour; the endurance profile sets how fast you slow down as races get longer.

**Endurance profile.** Your endurance profile (how much pace you lose as the distance grows) is that of an average runner until it becomes personal. It becomes personal with two confirmed races, on flat courses and of clearly different durations (the longer one at least twice as long as the shorter one, and no more than 400 days apart). Only confirmed races feed it.

### How your level is tracked

- A confirmed race of **12 minutes** or more, at least as good as your level, brings the level up to it at once: you cannot be worth less than what you ran. That day the range stops at the time you ran, also for shorter distances at the average pace of the race, then opens again over **two weeks**, since another race would have its own good or bad day.
- An all-out test of **6 to 12 minutes** on a flat course, marked as a race (**Mark as a race**) and run with no real stop, counts for what it proves: it can move the level either way, by less than a race would. A test broken by a stop, or on a hilly course, does not count.
- A training effort only counts when it shows you are better than assumed. Unless your chest strap heart rate shows it was all-out, it only proves you are at least that good.
- On the fast side, the range does not go beyond the level of your last reference time while you train less than you did then.
- A disappointing race counts for little, since hills, heat or tactics can explain it.
- A hilly race or a trail race of **12 minutes** or more never lowers your level: hills slow you beyond what the gradient correction can account for. It raises the level when its flat equivalent is above it. Below your level, it shows that your training holds the level, fully when it is close to it and not at all once it is **3 %** or more below. A shorter one is ignored.
- As long as you keep training, the level does not fall by itself: with no new evidence the range widens, more on the slow side when your usual load has clearly dropped.
- The level only falls after about ten days of near rest (the last seven days under 20 % of your usual week), or slowly after about **six weeks** at a clearly reduced load (your usual load under 70 % of the load your level rests on), until an effort close to your level shows that your current training holds it.

**Your key sessions** show what your best sessions of the last **8 weeks** prove: your level does not go below what they show. Only sustained sessions of **12 minutes** or more count. A training session can set your level for now: it then counts as a hard session.

### Races and runs taken into account

The times taken into account are races and runs done almost all-out.

- A **confirmed race** of **12 minutes** or more carries full weight; on a flat course it also feeds your endurance profile.
- A **confirmed** all-out test of **6 to 12 minutes**, on a flat course and run with no real stop, carries less weight than a race and also feeds your endurance profile. Otherwise it is ignored.
- A run that is only **detected** counts a little less.
- A **dismissed** run (**Not a race**) goes back to being plain training.
- Any run can be marked as a race (**Mark as a race**) from its **Analysis** page, opened from **Data**, **Load**, **Predictions** or a day already run in **My week**. An older race can be found by its name or date with **Add a race**, on **Predictions**.
- A training session that sets your level is listed first. It can be left out (**Leave it out**) if it was badly measured (treadmill, GPS fault), and counted again later.

### The marathon

The marathon starts from your own curve, which says what you could run with the preparation that goes with it.

- Without that preparation the prediction is slowed, by up to **6 %**, and its range widens.
- Nothing is lost with at least **40 km** a week and **two** runs of **30 km** in the last **four weeks**.
- Long runs count for less and less between four and twelve weeks, and one alone is not a preparation. Runs under **20 km** do not count as long runs.

Whether your training supports the distance is judged from your weekly distance and recent long runs. When it only supports part of it, the prediction is the time your endurance curve gives with full preparation, plus the share the missing preparation adds.

### Ranges and accuracy

A prediction is most reliable just after a reference time over a similar distance. The range widens as that time gets older and as the distance moves away from it. The range given is the likely one: about one race in two falls inside it, one in four is faster and one in four slower.

The **Prediction over time** chart shows the prediction and the range of likely times, as they stood on each day. The dots are your confirmed races over that distance: the range stops there at the time you ran, then opens again.

From **three** confirmed races, the page gives how far the prediction of the day before was from the time you ran, on average over those races, and whether it was usually too slow or too fast.

## Today's session and the week

The **Today** page suggests a session under its verdict, and **My week** shows what is done and what is planned until Sunday.

- These are a coach's rules of thumb read from your data, not an optimal plan: no trial tells what the ideal week is.
- The plan is worked out again every morning from what you did. A session not run moves or drops: nothing to catch up.
- **Opening a session**: tap today's session, or a coming day of the week, to open its page: the run part by part, with its duration, distance, load and paces, and **Why this session?**. A day already run opens the analysis of that run.
- **Moving a session**: in **My week**, **Move to…** puts a session on another day of the week, and **Put back** undoes it. Pressing a day and dragging it does the same.
- **Send to my watch**: with Garmin Connect linked, today's session can be sent to the Garmin Connect calendar, from the page of the session. The same goes for today's strength session.
- When you lose less pace than an average runner as the distance grows, the week keeps its VO2max session as the upkeep session of the block, in place of the threshold one.
- **Your race**, set in **Settings**, opened from **My week**: the weeks before it lead up to it, with sessions at race pace, then less running in the last days. Without a race, or once it is behind you, the plan follows your usual cycle.
- **Past and coming weeks**: use the arrows. A past week shows what was run each day and the plan it had. A coming week is a forecast: it assumes the sessions until then are run, and changes with them and with your recovery.
- **Run beside planned on Monday**: a past week whose Monday suggestion was kept shows three figures run beside what the week planned on its Monday: kilometres, sessions and the longest run.
    - *Planned on Monday* is the week as suggested that Monday, before any day of it was run. The plan of each day can change during the week; the Monday figures do not, so a session skipped on Tuesday and suggested again on Wednesday is planned once.
    - The planned kilometres leave out optional days; running them shows as more kilometres run than planned.
    - A session is a run hard enough to count as one, whatever its kind: intervals and a sustained trail count the same. A race counts in the kilometres only: it is neither a session nor the longest run. The long run is not a session either when Monday planned one and the week's longest run reaches the distance the plan treats as a long run done.
    - The longest run is compared in kilometres. Without a long run planned on Monday, that line is left out.
    - There is no table when nothing was kept on the Monday, when the Monday was in a break, or when three days of the week or more were in a break.
    - The run figures are counted again at each reading, so a corrected activity changes them; the planned ones stay as they were.
    - These figures are shown, never used: the plan does not correct itself from them. It already follows what you run.
- **My session days**, set in **Settings**, opened from **My week**: the day you have a track or a hill. The session goes there when it can.
- **Running days a week**, set in **Settings**: *Automatic* plans the days you usually run. Set to 3 to 7, the week keeps that many running days, strength training aside: the days already run, then a race, then the long run, then your session days, then the days you run most often. A day kept and not run is not made up later in the week. Set to 3, a usual week holds one session instead of two. The other days stay optional easy runs. Days that must stay easy, after a hard day, a race or a break, stay easy runs among them; a taper, a race week, signs of illness and a break can plan fewer.
- **State of mind**, set in **Settings**, opened from **My week**: how fast your usual week rises, for the time and energy you want to put into it. **Maintenance** does not raise it; **Normal** raises it by 5 % at most and **Performance** by 10 % at most, when your last two weeks held up. Only the length of the easy runs follows it: sessions, long run and lighter weeks stay the same. In the week a taper begins, the days before the taper still follow it. These rates are a coach's rules of thumb: no study says how fast to raise the load.
- **My strength training**, set in **Settings**, opened from **My week**: two sessions a week, A and B, on the days you pick or on the best fit, with the equipment you have; with nothing ticked, the sessions use body weight alone. Switched off, no strength session is suggested, neither in the week nor for today nor to send to the watch, and a strength session cannot be moved; your days and equipment are kept for when you switch it back on. Without a barbell or heavy dumbbells, a session relies on jumps: the effect is real, more modest than with heavy loads. A strength session opens on its own page: its blocks, and each exercise with its dose and its cues. The first sessions are learning sessions with light loads, and after a break a few light sessions come before progression resumes.
- **Take a break**, on the **Today** page: for injury, illness or holidays. No run is suggested and your form is not judged on these days. The break ends by itself with your next run.
- In the outline of a **session**, dashed parts are a jog or a climb, with no set pace.
