"""Which breaks a shift has, and when. All values are minutes from midnight."""
GENERAL = dict(lunch=(12 * 60, 16 * 60), tea=(16 * 60, 19 * 60))
ROOM = 60  # a shift must cover at least this much of a window to have that break

def fit(start, end):
    """General windows (lunch 12-4, tea 4-7) cut to the shift. A break the shift does not reach is left out."""
    if end <= start: end += 24 * 60  # shift runs past midnight
    cut = {kind: (max(lo, start), min(hi, end)) for kind, (lo, hi) in GENERAL.items()}
    return {kind: (lo, hi) for kind, (lo, hi) in cut.items() if hi - lo >= ROOM}
