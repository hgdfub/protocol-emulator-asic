# W3-G calibration settings (main session, 2026-11-15): the channel-2 calibrations as accepted.
#   batch 1 (150 cases, test/judges/calibrate_ch2.py; 150/150 at the B6 regression), USB batch 2 (checks 11 and 12,
#   44 cases, test/usb_model/calibrate_ch2_usb.py; 44/44 in the G1 USB receipt), WP8b batch A with addendum A2
#   (207 + 14 = 221 cases; runner calibrate_wp8b.py with N12; 207/207 run-2 and 14/14 run-3).
W3G_CAL1_CASES=docs/plans/w3-cal-ch2/batch1/cases
W3G_CAL2_CASES=docs/plans/w3-cal-ch2/batch2-usb/cases
W3G_WP8BA_CMD='python3 -B -I docs/plans/w3-cal-ch2/wp8b-a/runs/calibrate_wp8b.py'
W3G_WP8BA_EXPECT='^total: 237 cases, 237 AGREE, 0 DISAGREE, 0 ERROR, 0 unjudged$'
