"""ORM model of the workouts Endurain sent to Garmin Connect."""

import uuid
from datetime import date as date_type

from sqlalchemy import BigInteger, Boolean, ForeignKey, String, UniqueConstraint, false
from sqlalchemy.orm import Mapped, mapped_column

from core.database import Base


class GarminWorkout(Base):
    """A workout Endurain put in a user's Garmin Connect library for one day: the run or a strength session."""

    __tablename__ = "garmin_workouts"
    __table_args__ = (UniqueConstraint("user_id", "day", "kind", name="uq_garmin_workouts_user_day_kind"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
        comment="User ID that the workout belongs",
    )
    day: Mapped[date_type] = mapped_column(nullable=False, comment="Local date the workout is planned for")
    kind: Mapped[str] = mapped_column(
        String(16), nullable=False, comment="What the workout holds: run, strength_a or strength_b"
    )
    workout_id: Mapped[int] = mapped_column(BigInteger, nullable=False, comment="Garmin Connect workout id")
    is_scheduled: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=false(), comment="Put on its day in the calendar"
    )
    scheduled_id: Mapped[int | None] = mapped_column(
        BigInteger, nullable=True, comment="Garmin Connect calendar entry id, when Garmin answered with one"
    )
    fingerprint: Mapped[str] = mapped_column(
        String(64), nullable=False, comment="SHA-256 of the planned run the workout was built from"
    )
