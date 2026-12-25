"""The registered complement of band_gap_aligned: every first break of the locked noise band that does NOT go the way of an opening gap of 25 bp or more. It is on the slate only as the other half of the primary test
"gap split" (aligned less rest); nobody should trade it."""
import importlib.util
from pathlib import Path
_p = importlib.util.spec_from_file_location("band_gap_first_half", Path(__file__).parent / "lead_band_gap_aligned.py"); _m = importlib.util.module_from_spec(_p); _p.loader.exec_module(_m)
FAMILY = "band_gap_aligned"; KIND = "intraday"; SPEC = _m.CONTROL; fn = _m.fn
