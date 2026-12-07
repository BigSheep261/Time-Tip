"""Pomodoro timing, independent of the Qt page."""
from datetime import timedelta


def seconds_remaining(deadline, now):
    return max(0, int((deadline - now).total_seconds() + 0.999))


def next_period(current, work_minutes, break_minutes, now):
    mode = "break" if current == "work" else "work"
    seconds = (break_minutes if mode == "break" else work_minutes) * 60
    return mode, seconds, now + timedelta(seconds=seconds)
