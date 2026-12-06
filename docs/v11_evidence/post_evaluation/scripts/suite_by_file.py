"""suite_by_file.py <junit record of a pytest run>

Prints, for every test file of the run, how many tests ran, passed, were skipped, failed or
ended in an error, with the totals and the time the record gives for the start of the run.
It reads the one file named and writes nothing.
"""
import collections
import sys
import xml.etree.ElementTree as ET


def main(path):
    root = ET.parse(path).getroot()
    suite = root if root.tag == "testsuite" else root.find("testsuite")
    rows = collections.OrderedDict()
    for case in suite.iter("testcase"):
        name = case.get("classname", "")
        parts = name.split(".")
        # tests.test_x or tests.test_x.TestClass
        module = parts[1] if len(parts) > 1 and parts[0] == "tests" else name
        row = rows.setdefault(module, collections.Counter())
        row["tests"] += 1
        if case.find("skipped") is not None:
            row["skipped"] += 1
        elif case.find("failure") is not None:
            row["failed"] += 1
        elif case.find("error") is not None:
            row["errors"] += 1
        else:
            row["passed"] += 1
    total = collections.Counter()
    for row in rows.values():
        total.update(row)
    print("The run began at %s (as its record says) and took %s seconds." % (suite.get("timestamp"), suite.get("time")))
    print("The record's own totals: tests %s, failures %s, errors %s, skipped %s."
          % (suite.get("tests"), suite.get("failures"), suite.get("errors"), suite.get("skipped")))
    print()
    print("| test file | tests | passed | skipped | failed | errors |")
    print("| --- | --- | --- | --- | --- | --- |")
    for module in sorted(rows):
        r = rows[module]
        print("| `%s.py` | %d | %d | %d | %d | %d |" % (module, r["tests"], r["passed"], r["skipped"], r["failed"], r["errors"]))
    print("| **all %d files** | %d | %d | %d | %d | %d |"
          % (len(rows), total["tests"], total["passed"], total["skipped"], total["failed"], total["errors"]))


if __name__ == "__main__":
    main(sys.argv[1])
