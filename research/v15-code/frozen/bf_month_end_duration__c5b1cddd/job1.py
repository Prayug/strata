import runpy, sys
W = "@V15_WORK@/work/bond-flow/"
for f, a in (("lead_bf_month_end_duration.py", []), ("lead_bf_month_end_duration_long_bond.py", []), ("check_leads.py", []), ("c_register.py", []), ("c_run.py", ["main"]), ("c_run.py", ["attack"])):
    print("#####", f, *a, flush=True); sys.argv = [f, *a]; runpy.run_path(W + f, run_name="__main__")
