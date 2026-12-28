(* A FAKE predicate set for the tests of the W4-N coverage hook writer (role 乙, 2026-11-21; tools/lockstep/README.md
   H.9). These are not bin predicates. Each one has fake semantics on a real bins.tsv id, chosen so that its hits are
   known from the stimulus (R, V, OP columns) or from a model the test steps itself. Coverage files written with
   them go to scratch directories only and never into a V2 run set. Role 己 writes the real predicates
   (tools/coverage/pred/README.md). Used by test_cov.ml and, as tools/coverage/pred/fake_batch.ml, by the fake tree
   of run-cov-tests.sh. *)
open Modelrun_model
module P = Lockstep.Pred
module B = Lockstep.Conv.Builder

let sp = Printf.sprintf

(* the model is stopped after the row (its export is all X, Model.export) *)
let stopped_after (v : P.view) = match v.P.get_after "CYCLE" with Some Model.X -> true | _ -> false

let retire_labels (v : P.view) =
  List.concat (List.mapi (fun i (mo : Model.mon) -> if mo.Model.retire then [ sp "c%d" i ] else []) (Array.to_list v.P.outputs.Model.mons))

(* the second row with an OP in the run (state of the evaluator: one per run) *)
let second_op () =
  let n = ref 0 in
  fun (v : P.view) -> if v.P.op <> None then (incr n; if !n = 2 then [ "2nd" ] else []) else []

let preds : P.pred list =
  [ { P.id = "META-001"; cases = P.Single; make = (fun () _ -> []) } (* fake: never *);
    { P.id = "RUN-001"; cases = P.Single; make = (fun () v -> if v.P.rst then P.one else []) } (* reset rows *);
    { P.id = "DEC-002"; cases = P.Labels (List.init 8 (sp "T%d"));
      make = (fun () v -> match v.P.op with Some o -> [ sp "T%d" o.Model.typ ] | None -> []) } (* OP type *);
    { P.id = "WRAP-001"; cases = P.Dec (0, 511); make = (fun () v -> match v.P.cycle with Some c when c <= 511 -> [ P.dec c ] | _ -> []) };
    { P.id = "PIN-001"; cases = P.Hex (0, 0x1FFF, 4); make = (fun () v -> [ P.hex ~width:4 v.P.v ]) } (* V of every row *);
    { P.id = "CLS-001"; cases = P.Single; make = (fun () v -> if P.value_after v "CYCLE" = Some 10 then P.one else []) };
    { P.id = "CLS-002"; cases = P.Single; make = (fun () v -> if P.value_before v "CYCLE" = Some 10 then P.one else []) };
    { P.id = "STALL-001"; cases = P.Labels [ "c0"; "c1"; "c2" ]; make = (fun () v -> retire_labels v) } (* retire per core *);
    { P.id = "BEG-062"; cases = P.Single; make = (fun () v -> if stopped_after v then P.one else []) } (* an error DIAG bin *);
    { P.id = "DIAG-001"; cases = P.Single; make = (fun () _ -> P.one @ P.one) } (* every row, the label twice *);
    { P.id = "FIFO-014"; cases = P.Single; make = (fun () v -> if v.P.row = 3 then P.one else []) } (* a VARIANT bin *);
    { P.id = "SHIFT-001"; cases = P.Labels [ "2nd" ]; make = second_op } ]

(* the batch stimulus s1: rows 0 L, 1-2 sync, 3.. run (c = row - 3); WPROG at rows 5 and 7; 20 run rows *)
let s1 () =
  let b = B.create ~sources:[ "fake batch stimulus s1 (tools/lockstep/tests/cov/fake_batch.ml)" ] () in
  B.reset b;
  B.idle b 2;
  B.cycle ~op:(B.wprog 0 0 0x0500) b;
  B.idle b 1;
  B.cycle ~op:(B.wprog 0 1 0x0500) b;
  B.idle b 15;
  B.to_stim b

(* expectations of s1, from its construction (not from a run of the predicates) *)
let expects : P.expect list =
  let e bin label want = { P.stim = "s1"; bin; label; want } in
  [ e "META-001" "-" P.Never;
    e "RUN-001" "-" (P.Rows [ 0; 1; 2 ]);
    e "DEC-002" "T0" (P.Rows [ 5; 7 ]);
    e "DEC-002" "T3" P.Never;
    e "WRAP-001" "0" (P.First 3);
    e "WRAP-001" "19" (P.First 22);
    e "PIN-001" "0x0000" (P.First 0);
    e "CLS-001" "-" (P.First 12) (* after the step of row 12 (c = 9) CYCLE is 10 *);
    e "CLS-002" "-" (P.First 13);
    e "STALL-001" "c0" P.Never (* no START *);
    e "BEG-062" "-" P.Never;
    e "DIAG-001" "-" (P.Rows (List.init 23 Fun.id));
    e "FIFO-014" "-" (P.Rows [ 3 ]);
    e "SHIFT-001" "2nd" (P.Rows [ 7 ]) ]

let plants : P.plant list =
  [ { P.plant = "cls001-before-for-after"; target = "CLS-001";
      wrong = (fun () v -> if P.value_before v "CYCLE" = Some 10 then P.one else []) };
    { P.plant = "run001-first-two-rows"; target = "RUN-001"; wrong = (fun () v -> if v.P.row <= 1 then P.one else []) };
    { P.plant = "shift001-first-op"; target = "SHIFT-001";
      wrong = (fun () -> let n = ref 0 in fun v -> if v.P.op <> None then (incr n; if !n = 1 then [ "2nd" ] else []) else []) } ]

let batch : P.batch = { P.batch = "fake"; preds; stims = [ ("s1", lazy (s1 ())) ]; expects; plants }

(* the same batch with one more plant that is the predicate itself: it must SURVIVE, so the check must FAIL *)
let batch_bad : P.batch =
  { batch with
    P.batch = "fakebad";
    plants = plants @ [ { P.plant = "dec002-same-as-real"; target = "DEC-002";
                          wrong = (fun () v -> match v.P.op with Some o -> [ sp "T%d" o.Model.typ ] | None -> []) } ] }
