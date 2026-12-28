(* The registry of the bin-predicate batches (tools/coverage/pred/README.md P.1). A batch registers by being in this
   list, in batch order; the order is the order of the declare lines in every coverage file. Written 2026-11-21 by
   the W4-N hook writer (role 乙) with no batch; role 己 adds B01_..., B02_... here (batch 1, 2026-11-21: one batch
   per area, META-001 in the first). *)
let batches : Lockstep.Pred.batch list = [ B01_dec.batch; B02_cond.batch; B03_run.batch; B04_stall.batch; B05_wrap.batch; B06_evt.batch; B07_flag.batch; B08_fifo.batch;
    (* batch 2 (role 己, 2026-11-22) *) B09_cls.batch; B10_cfg.batch; B11_wait.batch; B12_tick.batch; B13_t.batch; B14_shift.batch;
    (* batch 3 (role 己, 2026-11-22) *) B15_init.batch; B16_tw.batch;
    (* batch 4 (role 己, 2026-11-22) *) B17_ref.batch;
    (* batch W6-D1 (role 己, 2026-12-01) *) B18_pkrx.batch;
    (* batch W6-D2 (role 己, 2026-12-02) *) B19_shd.batch; B20_lrn.batch; B21_lat.batch;
    (* batch W7-C1 (role 己, 2026-12-06) *) B22_pktx.batch; B23_uart.batch;
    (* batch W7-S11 (role 乙, 2026-12-16) *) B24_s11.batch ]

(* the stated plant predictions of the batches (plan 定19; checked by docs/plans/w4-n-pred1/plantdiff, not by the
   writer or the batch check): (plant, stimulus, bin, label, first row right, first row with the plant) *)
let plant_predictions : (string * string * string * string * int option * int option) list =
  List.map (fun (p : Pv.predict) -> Pv.(p.pl, p.pstim, p.pbin, p.plabel, p.right, p.planted)) (List.concat [ B01_dec.predict; B02_cond.predict; B03_run.predict; B04_stall.predict; B05_wrap.predict; B06_evt.predict; B07_flag.predict; B08_fifo.predict; B09_cls.predict; B10_cfg.predict; B11_wait.predict; B12_tick.predict; B13_t.predict; B14_shift.predict; B15_init.predict; B16_tw.predict; B17_ref.predict; B18_pkrx.predict; B19_shd.predict; B20_lrn.predict; B21_lat.predict; B22_pktx.predict; B23_uart.predict; B24_s11.predict ])

(* the stimulus helper, for the scrub-guard check docs/plans/w4-n-pred5/stimguard (fix 5, 2026-11-23; ruling 79) *)
module Pv = Pv
