# SYNTHETIC older futures records (made before engine rule 9): the stored data ends while a position waits for its flat_at time.
from strata.futures.web import _cut_by_data_end
plan = {"bar_minutes": 1, "exits": {"flat_at": {"clock": "09:30", "zone": "America/New_York"}}}
# (a) entered 18:05 NY on 4 Mar, data ends 07:05 NY on 5 Mar: cut 2h25m before the 09:30 flat time (the case users reported)
a = [{"id": 1, "entry_time": "2025-03-04T23:05:00+00:00", "exit_time": "2025-03-05T12:05:00+00:00", "exit_reason": "flat_at"}]
# (b) entered 18:05 NY on 4 Mar, data ends 23:30 NY the same evening: cut 10 hours before the next morning's 09:30 flat time
b = [{"id": 2, "entry_time": "2025-03-04T23:05:00+00:00", "exit_time": "2025-03-05T04:30:00+00:00", "exit_reason": "flat_at"}]
print("(a) data ends 07:05, flat 09:30 next morning -> marked end_of_data:", _cut_by_data_end(a, plan))
print("(b) data ends 23:30, flat 09:30 next morning -> marked end_of_data:", _cut_by_data_end(b, plan), "(expected {2})")
