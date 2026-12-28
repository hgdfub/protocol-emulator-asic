(* Test support (W4-C): writes "lockstep stimulus 1" files made with Lockstep.Conv.Builder (the OCaml-test
   converter, README H.3) and a meta file with the rows the command-line cases need.
   usage: gen_stims.exe OUTDIR    -> OUTDIR/<name>.stim for every scenario, OUTDIR/meta.txt ("name key row") *)
open Modelrun_model
module B = Lockstep.Conv.Builder

let meta = Buffer.create 256
let note name key row = Buffer.add_string meta (Printf.sprintf "%s %s %d\n" name key row)


let load b core pc0 words = List.iteri (fun i w -> B.cycle ~op:(B.wprog core (pc0 + i) w) b) words

(* fifo3: three host pushes to core0's TX FIFO (halted core: they stay), X and Y written, events *)
let fifo3 name =
  let b = B.create ~sources:[ "gen_stims fifo3" ] () in
  B.reset b; B.goto b 256;
  B.cycle ~op:(B.push 0 0x1111) b; B.cycle ~op:(B.push 0 0x2222) b; B.cycle ~op:(B.push 0 0x3333) b;
  B.idle b 3;
  note name "wreg_row" (Array.length (B.to_stim b).Lockstep.Stim.rows);
  B.cycle ~op:(B.wreg 0 0 0x1234) b; B.idle b 2; B.cycle ~op:(B.wreg 0 1 0x0042) b;
  B.cycle ~op:(B.wevt ~set:0x05 ~clr:0) b; B.idle b 20;
  b

(* nco: core1 runs NOP; JMP 0 with NCO_PER 0x0180 (P = 1.5), so ACC and TICKP move *)
let nco () =
  let b = B.create ~sources:[ "gen_stims nco" ] () in
  B.reset b; B.goto b 256;
  load b 1 0 [ 0x2500; 0x0500 ];
  B.cycle ~op:(B.wcfg 1 0x02 0x0180) b;
  B.cycle ~op:(B.ctrl 1 1) b;
  B.idle b 200;
  b

(* dout: core0 loads SETX vp0=1; PARK and starts at counter 270 (the START row is recorded) *)
let dout name =
  let b = B.create ~sources:[ "gen_stims dout" ] () in
  B.reset b; B.goto b 256;
  load b 0 0 [ 0xCA11; 0x6500 ];
  B.goto b 270;
  note name "start_row" (Array.length (B.to_stim b).Lockstep.Stim.rows);
  B.cycle ~op:(B.ctrl 0 1) b;
  B.idle b 40;
  b

(* midreset: program and configuration, a mid-run chip reset (rst_n low 2 cycles), then the scrub again and new
   OPs; the DOUT window opens again *)
let midreset name =
  let b = B.create ~sources:[ "gen_stims midreset" ] () in
  B.reset b; B.goto b 256;
  load b 0 0 [ 0xCA11; 0x6500 ];
  B.cycle ~op:(B.wcfg 3 0x03 0x0001) b;
  B.cycle ~op:(B.push 1 0xABCD) b;
  B.cycle ~op:(B.ctrl 0 1) b;
  B.idle b 30;
  note name "reset_row" (Array.length (B.to_stim b).Lockstep.Stim.rows);
  B.reset ~low:2 b;
  B.goto b 256;
  load b 2 0 [ 0x2500; 0x0500 ];
  B.cycle ~op:(B.ctrl 2 1) b;
  B.idle b 40;
  b

(* W4-C fix (2026-11-19): the rows the X5/X7 and M <> V cases need, computed by stepping the model through the
   stimulus as Run.run steps it (~rst:(R <> 0), V, OP) *)
let model_pass (t : Lockstep.Stim.t) =
  let s = Model.create ~build:t.Lockstep.Stim.build () in
  Array.map
    (fun (r : Lockstep.Stim.row) ->
       let before = Model.export s in
       let o = Model.step s ~rst:(r.Lockstep.Stim.rst <> Lockstep.Stim.Run) ~v:r.Lockstep.Stim.v ?op:r.Lockstep.Stim.op () in
       (before, o))
    t.Lockstep.Stim.rows

(* per reset block, the first row after it in which the model's mons.(core).refetch is true *)
let first_refetches (t : Lockstep.Stim.t) core =
  let p = model_pass t in
  let acc = ref [] and armed = ref false in
  Array.iteri
    (fun k (r : Lockstep.Stim.row) ->
       if r.Lockstep.Stim.rst <> Lockstep.Stim.Run then armed := true
       else if !armed && (snd p.(k)).Model.mons.(core).Model.refetch then begin acc := k :: !acc; armed := false end)
    t.Lockstep.Stim.rows;
  List.rev !acc

(* rows with M <> V, M = V AND NOT (RBE2 << 5), RBE2 from the model's export of the state before the row *)
let mv_count (t : Lockstep.Stim.t) =
  let p = model_pass t in
  let n = ref 0 in
  Array.iteri
    (fun k (before, _) ->
       let rbe2 = match List.assoc_opt "RBE2" before with Some (Model.V x) -> x | _ -> failwith "RBE2 is not a value" in
       let v = t.Lockstep.Stim.rows.(k).Lockstep.Stim.v in
       if v land lnot (rbe2 lsl 5) land 0x1FFF <> v then incr n)
    p;
  !n

(* mv: core0 drives uio[0] push-pull high (OSEL_UIO.0 = core0 vp0, SETX vp0=1) while V has bit 5 (uio_in[0]) set
   from cycle 2 on, so that M <> V once the mask (RBE2) is set; then a chip reset and 20 rows *)
let mv () =
  let b = B.create ~sources:[ "gen_stims mv" ] () in
  let c ?op () = B.cycle ~v:0x0020 ?op b in
  B.reset b; B.cycle b; B.cycle b;
  while B.counter b <> Some 256 do c () done;
  c ~op:(B.wprog 0 0 0xCA11) ();
  c ~op:(B.wprog 0 1 0x6500) ();
  c ~op:(B.wcfg 3 0x03 0x0001) ();
  c ~op:(B.wcfg 3 0x05 0) ();
  c ~op:(B.ctrl 0 1) ();
  for _ = 1 to 40 do c () done;
  B.reset b; B.cycle b; B.cycle b;
  for _ = 1 to 20 do c () done;
  b

(* shadowcheck: CHECK = 1 written on core0 and core0 switched to SHADOW: the 定3 constraint is violated *)
let shadowcheck () =
  let b = B.create ~sources:[ "gen_stims shadowcheck" ] () in
  B.reset b; B.goto b 256;
  B.cycle ~op:(B.wcfg 0 0x18 0x0001) b;
  B.cycle ~op:(B.ctrl 0 6) b;
  B.idle b 20;
  b

let () =
  let dir = match Sys.argv with [| _; d |] -> d | _ -> prerr_endline "usage: gen_stims.exe OUTDIR"; exit 2 in
  let w name b = Lockstep.Stim.write (Filename.concat dir (name ^ ".stim")) (B.to_stim b) in
  w "fifo3" (fifo3 "fifo3");
  w "nco" (nco ());
  let d = dout "dout" in
  w "dout" d;
  (match first_refetches (B.to_stim d) 0 with r :: _ -> note "dout" "refetch_row" r | [] -> failwith "dout: core0 never refetches");
  let m = midreset "midreset" in
  w "midreset" m;
  (match first_refetches (B.to_stim m) 2 with [ r ] -> note "midreset" "refetch2_row" r | _ -> failwith "midreset: core2 does not refetch exactly once");
  w "shadowcheck" (shadowcheck ());
  let v = mv () in
  w "mv" v;
  note "mv" "mv_rows" (mv_count (B.to_stim v));
  Out_channel.with_open_bin (Filename.concat dir "meta.txt") (fun oc -> Out_channel.output_string oc (Buffer.contents meta));
  print_endline "GEN_STIMS OK 6 stimuli"
