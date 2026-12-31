# Evaluating photo and symptom screening for workshop referrals

Research question — does adding a structured symptom checklist to photo screening reduce missed urgent referrals, and how many additional false alerts does it produce?

## Protocol

1. Before recruitment, seek institutional review and informed consent covering collection, retention, deletion and any cloud processing. Use a separate study environment. Remove plates, faces, location metadata and contact information from study inputs. Keep the linkage key outside the project. Never commit study data.
2. Define urgent as requiring immediate escalation according to a written workshop inspection rubric. Have two qualified assessors independently label each incident after physical inspection, blinded to software outputs. Adjudicate disagreements and report initial agreement. Neither software output is clearance to drive.
3. Freeze the model version, configuration, checklist and rules before testing. Keep vehicles and repeat photographs together when splitting development and test sets. Use one incident per vehicle in the test set. Record vehicle class, camera and lighting categories separately where consent permits. Determine sample size from pilot discordance and the smallest useful change in recall.
4. Replay the same images offline through both conditions. Baseline uses the photo branch alone. Combined uses the same photo branch and the original checklist. Preserve the customer-facing warnings in all live sessions. Record RED if any view triggered an urgent alert, AMBER if the assessment completed without an alert, UNKNOWN for missing or failed inference. Exclude manual component guesses from the photo-only prediction. Test fallback-only and model-enabled configurations separately.
5. Record combined elapsed milliseconds from submission to rendered result, including timeout durations. Prepare a private CSV with header `case_id,urgent,baseline,combined,latency_ms`. Use random IDs and binary reference labels 1 and 0. No names, images, booking IDs or free text are needed.
6. Run `python scripts/evaluate_screening.py /private/path/study.csv`. Report sample size, class balance, alert precision, recall, F1, coverage, median and p95 latency. UNKNOWN means no alert for the alert counts, including missed urgent cases. Paired correctness counts exclude UNKNOWN pairs. Null means undefined. Report paired confidence intervals by resampling vehicles, and review every missed urgent case. Do not infer accuracy from software tests.

## Secondary usability experiment

Randomise the order of two sandbox tasks using the original and updated releases. Use the same scripted workshop supply and service prices. Measure time to a valid accepted appointment, contact-only listings mistaken for reservations, abandonment and quote discrepancies. Report results separately for each language and device group where consent and sample sizes allow. Do not dispatch real jobs during testing.

No study participants, performance measurements or publication results are claimed by this protocol.
