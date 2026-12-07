"""Persist durations in the Pomodoro database."""


def duration(store, key, default):
    try:
        return int(store.get(key, str(default)))
    except ValueError:
        return default
