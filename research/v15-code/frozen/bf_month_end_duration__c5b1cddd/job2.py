# the first run of family 4 (16:17) was made in the same process after check_leads.py had left a shortened history behind: it saw 1981-1994 only. This repeats it on the whole development period; the kit's tables use the latest evaluation.
import runpy, sys, v15kit as K
W = "@V15_WORK@/work/bond-flow/"; assert K.load_bonds.__module__ == "v15kit" and K.load_bonds()["dates"].size == 14986
for f, a in (("c_run.py", ["main"]), ("c_run.py", ["attack"])):
    print("#####", f, *a, flush=True); sys.argv = [f, *a]; runpy.run_path(W + f, run_name="__main__")
