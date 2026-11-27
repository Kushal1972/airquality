#!/usr/bin/env python3
import sys, csv
reader = csv.reader(sys.stdin)
header = next(reader)
idx = {name.strip(): i for i, name in enumerate(header)}
for row in reader:
    try:
        city = row[idx["City"]]
        month = row[idx["Date"]][5:7]
        pm = row[idx["PM2.5"]]
        if pm == "":
            continue
        print("%s|%s\t%s" % (city, month, float(pm)))
    except (ValueError, IndexError, KeyError):
        continue
