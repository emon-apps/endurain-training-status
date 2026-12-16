<div align="center">
  <img src="logo/brand_logo_dark_theme.png" width="96" height="96" alt="Endurain logo">

  # Endurain, with training status

  An unofficial fork of [Endurain](https://github.com/endurain-project/endurain).<br>
  It adds a training status for runners (in beta) and an Android app that works offline.
</div>

> [!IMPORTANT]
> **This isn't the official Endurain.** It's a personal fork. The Endurain project doesn't make it, sponsor it or endorse it. If something breaks here, please open an issue in this repository, not in Endurain's.

## What this is

[Endurain](https://github.com/endurain-project/endurain) is a self-hosted fitness tracker written by João Vitória Silva. I use it every day.

One thing I missed was a training status: a page that reads my runs and my nights, then tells me how loaded I am, how fit I am and what to run next. So I forked Endurain and added it. I also added an Android app that keeps working when the server is out of reach.

The rest is Endurain as João wrote it, apart from the few places where these two additions plug in.

## Screenshots

| Today | Week | Planning | A session | Predictions | Recovery |
|:---:|:---:|:---:|:---:|:---:|:---:|
| ![The Today page](docs/assets/training-status/today.png) | ![The week](docs/assets/training-status/week.png) | ![The plan, week by week](docs/assets/training-status/planning.png) | ![A planned session](docs/assets/training-status/session.png) | ![Predicted race times](docs/assets/training-status/predictions.png) | ![Recovery from the nights](docs/assets/training-status/recovery.png) |

These are the app's screens, taken in a browser at phone size. The runner is invented: the figures come from the real engine, fed with made-up training.

## What the fork adds

### Training status

> [!NOTE]
> **The training status is in beta.** Its figures, its advice and its screens can still change from one release to the next. If something looks wrong, please open an issue in this repository.

It's made for runners. It reads the activities and the nights you already have in Endurain, and a recent race time or your VMA if you give them. Your runs need heart rate.

- **Today**: one verdict on your form, the figures behind it, and a session for the day.
- **Week**: what's done and what's planned until Sunday. You can move a session to another day, and look at past and coming weeks.
- **Planning**: the whole plan, week by week, up to your goal race or over the blocks ahead. Each week shows the kilometres or the load planned beside what you ran, and each block lists its sessions.
- **Sessions**: a planned run opens part by part, with its paces. With Garmin Connect linked, you can send it to your watch. Once run, it reads beside what was planned.
- **Track runs**: a run on an athletics track can be laid on the lane you ran, for its distance, pace and laps.
- **Strength training**: two sessions a week, built from the equipment you have. You can switch it off.
- **Load**: your training load over time, all sports together, split by intensity.
- **Predictions**: your 5 km, 10 km, half marathon and marathon times, each with a likely range.
- **Fitness**: the pace you can hold for an hour, and your recovery from HRV, resting pulse and sleep.
- **Settings**: a goal race, a recent race time or your VMA, the days you have a track or a hill, how many days a week you run, how fast you want to build up, and a quality to work on for 1 to 12 weeks.
- **Breaks**: for an injury, an illness or a holiday. Nothing is suggested and your form isn't judged.

The [user guide](docs/features/training-status.md) explains how each figure is computed. It says when a number comes from a study and when it's only a coach's rule of thumb. None of it is medical advice.

The training status is written in English and French. In Endurain's other languages, an AI assistant translated it and no native speaker has reviewed it yet; a language it has not reached shows in English. If a translation reads wrong, please open an issue in this repository.

### Android app

- All of Endurain on your phone: feed, activities, health and gear, with the training status in its own tab. Only the download of the week as a calendar file stays on the website. An optional daily reminder of the session of the day, off by default, is a notification made on the phone, with no third-party service.
- It works offline. What the app has loaded stays readable without the server. You can still rate your fatigue, edit an activity or add a weight. They're sent when the server is back.
- It talks to your server. Map tiles come from the tile server set there, OpenStreetMap by default.
- No Google services, no analytics, no crash reporter.
- Android 7.0 or newer. Sign-in with a password, with or without two-factor. Single sign-on isn't supported.
- Your server has to run this fork.

It isn't the official Endurain app. That one is [endurain-flutter](https://github.com/endurain-project/endurain-flutter), and both can be installed side by side.

The APK is on the [releases page](https://github.com/emon-apps/endurain-training-status/releases). [Obtainium](https://obtainium.imranr.dev) can follow this repository and get the updates. You can also build it yourself with one command, and you only need Docker. See [mobile/README.md](mobile/README.md).

## Based on Endurain v0.21.0

This fork sits on one Endurain release: **v0.21.0**. It doesn't follow Endurain automatically. I move it to a newer release by hand, when I have the time, so it can be behind. This section always says which release it's on.

The fork changes the database for its own needs. A database created by the fork can't go back to the official Endurain.

## Run it

Each release comes with an image for amd64 and arm64: 'ghcr.io/emon-apps/endurain-training-status:latest'. A release number works as a tag too.

Follow Endurain's [documentation](https://docs.endurain.com) to set it up. Start from [docker-compose.yml.example](docker-compose.yml.example) and put this image in place of 'ghcr.io/endurain-project/endurain:latest'.

The app and the image of one release go together. Update both at the same time.

You can also build the image from this repository:

```sh
docker build -f docker/Dockerfile -t endurain-training-status .
```

Start with an empty database. Moving an existing Endurain database to this fork isn't supported today.

## How it's made

The code this fork adds was written with an AI coding assistant (Claude). I didn't type it by hand, and I'd rather say so here than let you guess.

I decide what gets built and how it should behave. Each change comes with automated tests. And I use it every day, with my own training and my own phone.

If AI-written code isn't for you, that's fine. Now you know before you install anything.

## Who it's for

Everyone. The code is under the AGPL-3.0, like Endurain. I built this because I missed it, and I'm sharing it in case you miss it too. Use it, fork it, open an issue.

I work on it alone, in my spare time. I can't promise a fix or a date.

## Support Endurain, not me

I don't take donations for this fork. Most of what you'd be running is Endurain. If you like it, support João's work:

- [Buy Me a Coffee](https://buymeacoffee.com/endurain)
- [Liberapay](https://liberapay.com/endurain/)
- [Patreon](https://patreon.com/u84745218)
- [GitHub Sponsors](https://github.com/sponsors/joaovitoriasilva)

A star on the [Endurain repository](https://github.com/endurain-project/endurain) helps too.

## Thank you, João

Endurain is a wonderful piece of work. None of this would exist without it. Thank you, João, for building it and for sharing it.

## What isn't mine

`CONTRIBUTING.md`, `SECURITY.md`, `ROADMAP.md`, `CODE_OF_CONDUCT.md` and most of `docs/` are Endurain's own files. I keep them unchanged so the fork stays easy to move to a new release. They describe the Endurain project, not this fork. Endurain's documentation is at [docs.endurain.com](https://docs.endurain.com).

## License and trademark

[AGPL-3.0](LICENSE), the same license as Endurain.

Endurain® is a registered trademark of João Vitória Silva. This fork uses the name and logo under the non-commercial terms of Endurain's [trademark policy](TRADEMARK.md).
