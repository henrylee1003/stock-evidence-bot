# Usage: imported by render_us.py and us_technicals.py
# Description: Regular close of a US stock session in New York time. Knows the
#              scheduled 13:00 early closes: the day after Thanksgiving, and
#              July 3 and December 24 when they fall on Monday to Thursday
#              (on a Friday the market is closed for the observed holiday).
#              One-off early closes are not known here.
# Input: a date object
# Output: "13:00" or "16:00"
# Dependencies: Python 3.9+ standard library only


def is_early_close(d):
    if d.month == 11:
        return d.weekday() == 4 and 23 <= d.day <= 29   # Friday after the 4th Thursday
    return (d.month, d.day) in ((7, 3), (12, 24)) and d.weekday() <= 3


def close_time(d):
    return "13:00" if is_early_close(d) else "16:00"
