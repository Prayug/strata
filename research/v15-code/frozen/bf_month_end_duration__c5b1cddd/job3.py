import runpy, sys, os
W = "@V15_WORK@/work/bond-flow/"; os.chdir(W)
for f, a in (("build_calendar.py", []), ("e_run.py", [])):
    print("#####", f, *a, flush=True); sys.argv = [f, *a]; runpy.run_path(W + f, run_name="__main__")
