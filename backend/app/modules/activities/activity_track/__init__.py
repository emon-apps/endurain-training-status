"""Activity track sub-module: a run on an athletics track locked on one lane.

The athlete names the track and the lane; the part of the activity run on the track is laid on that lane, which
gives its distance, pace, trace and laps. The activity itself is not changed: the lock is a corrected layer beside it.

This package exports nothing from ``__init__``; other modules use it only through
``integration_service`` (see ``tests/architecture``).
"""
