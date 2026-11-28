#!/usr/bin/env python3
import sys, csv
reader = csv.reader(sys.stdin)
header = next(reader)
idx = {name.strip(): i for i, name in enumerate(header)}
for row in reader:
    try:
        pm = row[idx["PM2.5"]]
        if pm == "":
            continue
        print("%s|%s\t%s" % (row[idx["City"]], row[idx["Date"]][:7], float(pm)))
    except (ValueError, IndexError, KeyError):
        continue
