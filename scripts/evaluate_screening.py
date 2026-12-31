"""Offline paired evaluation. No network or application database access."""
import argparse
import csv
import json
from statistics import median
from math import isfinite, ceil


def evaluate(rows):
    seen = set()
    results = {key: dict(tp=0, fp=0, tn=0, fn=0, missing=0) for key in ("baseline","combined")}
    times = []
    paired = dict(both_correct=0, baseline_only=0, combined_only=0, both_wrong=0)
    for row in rows:
        case = row["case_id"].strip()
        if not case or case in seen:
            raise ValueError("Each vehicle incident needs one unique random case ID")
        seen.add(case)
        truth = row["urgent"].strip()
        ms = float(row["latency_ms"])
        if truth not in ("0","1") or not isfinite(ms) or ms < 0:
            raise ValueError("Check urgency labels and durations")
        times.append(ms)
        correct = []
        for key, counts in results.items():
            pred = row[key].strip()
            if pred not in ("RED","AMBER","UNKNOWN"):
                raise ValueError("Use RED, AMBER or UNKNOWN")
            counts["missing"] += pred == "UNKNOWN"
            # A missed alert on an urgent case is counted even during failure.
            positive = pred == "RED"
            counts[("tp" if positive else "fn") if truth=="1" else ("fp" if positive else "tn")] += 1
            correct.append(positive == (truth=="1") and pred!="UNKNOWN")
        if "UNKNOWN" not in (row["baseline"].strip(),row["combined"].strip()):
            paired[["both_wrong","baseline_only","combined_only","both_correct"][int(correct[0])+2*int(correct[1])]] += 1
    if not seen:
        raise ValueError("No labelled incidents")
    for counts in results.values():
        tp, fp, fn = (counts[k] for k in ("tp","fp","fn"))
        counts.update(precision=tp/(tp+fp) if tp+fp else None,
                      recall=tp/(tp+fn) if tp+fn else None,
                      f1=2*tp/(2*tp+fp+fn) if 2*tp+fp+fn else None,
                      coverage=1-counts["missing"]/len(seen))
    return dict(n=len(seen), alerts=results, paired_complete=paired,
                median_ms=median(times), p95_ms=sorted(times)[ceil(.95*len(times))-1])


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("csv_file")
    with open(parser.parse_args().csv_file, newline="", encoding="utf-8-sig") as f:
        print(json.dumps(evaluate(csv.DictReader(f)), indent=2))
