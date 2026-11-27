#!/usr/bin/env python3
import sys
cur, total, n = None, 0.0, 0
for line in sys.stdin:
    key, val = line.rstrip("\n").split("\t")
    if key != cur:
        if cur is not None:
            print("%s\t%.1f\t%d" % (cur, total / n, n))
        cur, total, n = key, 0.0, 0
    total += float(val)
    n += 1
if cur is not None:
    print("%s\t%.1f\t%d" % (cur, total / n, n))
