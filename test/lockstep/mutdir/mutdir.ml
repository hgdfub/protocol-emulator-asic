(* test/lockstep/mutdir/mutdir.ml: part mutdir, directed stimuli for the RTL mutants that the V2 run sets did not kill
   (W4-L follow-up of main-session ruling 75 (a), role 乙, 2026-11-23; contract docs/plans/w4-l/README.md 7.6, written
   before this file). Each stimulus replays the inputs of the phase-B trace of the SBY miter of one NOT-EQUIVALENT
   mutant of the first batch (docs/plans/w4-l/sample-1.md; seed 96571702, docs/plans/w4-l/mutants.txt): the miter
   compared the control netlist with the mutant netlist from reset and found a difference in a register or pin that the
   lockstep harness compares; the trace (raw/<run>.d/_out/eq/<label>/eq_b-trace.vcd.gz, read with
   docs/plans/w4-l/mutdir/vcdsteps.sh) is a fixed 264-cycle prefix (one reset cycle, then counters 0 to 262 with every
   input 0, which runs the 256-cycle scrub) and then the solver's steps 0 .. K; step k is lockstep counter 263 + k (the
   control's chip_cycle is 0x107 at step 0). Written from the traces, not from the RTL.
   m06 (UNDECIDED in the first batch, no trace; README 7.9, added before run k2): its rows are written from the
   control netlist (the mutated cell drives core2's prescaler mask for k_T 6 and 7) and hw/README.md 15.9.3: a
   clock-unit DELAY of core2 with k_T 6; trace "" in its target.

   Stimulus of a mutant: one chip reset (one L row and two 1 rows), idle up to counter 263, one row per solver step
   0 .. K with V = the trace's ext and the trace's OP (op_valid = 1 in every step), then 16 idle rows (m06: its own
   OPs from counter 263, then 82 idle rows).

   Expectations (on a fresh model run of the written file): the model shows the control copy's value of the first
   differing item: a post item (an export) after the step of the row of solver step K - 1, a pre item (pad uio_out, the
   program port's REN and ADDR) in the row of step K. The mutant's value differs from it, so on the mutant the lockstep
   must report a mismatch there; on the good RTL it must not (the good RTL is the control).

   usage (from the root of the tree; OCaml runs only on the build machine):
     mutdir.exe gen OUTDIR   writes OUTDIR/<name>.stim per stimulus and OUTDIR/sets.txt ("set name cores kind seed rows
                             md5": set mutdir, kind dir, seed -, cores 3 if an OP of type 0, 1, 2, 3, 4 or 6 addresses
                             unit 1 or 2, else 1, as predset.exe); per stimulus "MDSET CHECK <name> OK <n> expectations
                             rows=<r> md5=<m> target=<label>" or "MDSET CHECK <name> FAIL <k> of <n>: ..."; last line
                             "MDGEN OK <n> stimuli" (exit 0), "MDGEN CHECK-FAIL <k> of <n>" (exit 1) or "MDGEN ERROR:
                             <why>" (exit 2)
     mutdir.exe bad          the expectation checker's red test: per stimulus, its expectations with the mutant's values
                             must all fail on the model ("MDBAD <name> mutant-values FAILS-AS-WANTED: ..."), and one
                             expectation at a counter the stimulus never reaches must fail; last line "MDBAD OK <n>
                             planted cases fail" (exit 0) or "MDBAD WRONG <k> of <n>" (exit 1) *)
open Modelrun_model
module B = Lockstep.Conv.Builder
module S = Lockstep.Stim

let sp = Printf.sprintf

(* the lockstep counter of solver step 0 *)
let c0 = 263

(* one solver step: ext (V) and the OP bus (type, addr, data) *)
type step = { e : int; ty : int; a : int; d : int }

type expect =
  | Post of string * int  (** export item = value after the step of the row *)
  | Uio_out of int  (** pad uio_out of the row (pre item pad.uio_out) *)
  | Port_addr of int * int  (** program port of core n in the row: REN = 1 and ADDR = a (pre item port.n.ADDR) *)

type target = {
  name : string;
  label : string;
  mutation : string;
  trace : string;
  steps : step list;  (** solver steps 0 .. K *)
  idle : int;  (** idle rows after the steps (README 7.6: 16; m06: 82, README 7.9) *)
  exps : (int * expect * int) list;  (** solver step j, the expectation with the control's value, the mutant's value *)
}

let st e ty a d = { e; ty; a; d }
let raw r l = sp "docs/plans/w4-l/raw/%s.d/_out/eq/%s/eq_b-trace.vcd.gz" r l
let e3 = "e3-20261122174635"
let e4 = "e4-20261122194356"
let e5 = "e5-20261122211352"

(* the nine NOT-EQUIVALENT mutants of sample-1.md; steps and values from vcdsteps.sh on each trace (README 7.6);
   then m06 (README 7.9) *)
let targets =
  [ { name = "m01-rbe1"; label = "m01"; mutation = "const1 $ternary$L:26690$4446 .Y[0]"; trace = raw e3 "m01";
      steps = [ st 0x0001 0 0x100 0xC6DB; st 0x0000 2 0x103 0x0000; st 0x0F7D 6 0x101 0xBACC; st 0x02B7 1 0x303 0x7046;
                st 0x090E 1 0x112 0x0048; st 0x1FFB 4 0x222 0x0000 ];
      idle = 16; exps = [ (4, Post ("RBE1", 0x08), 0x00) ] };
    { name = "m03-port1-addr"; label = "m03"; mutation = "inv $ternary$L:33369$8166 .Y[0]"; trace = raw e3 "m03";
      steps = [ st 0x0001 0 0x100 0x038D; st 0x0001 2 0x101 0x0000; st 0x1040 1 0x109 0xFFFF; st 0x1050 0 0x100 0x0000 ];
      idle = 16; exps = [ (3, Port_addr (1, 0x01), 0x8D) ] };
    { name = "m04-core1-out"; label = "m04"; mutation = "cnot0 $sub$L:34109$8555 .Y[1] ctrl[3]"; trace = raw e3 "m04";
      steps = [ st 0x0001 0 0x100 0xC413; st 0x0000 1 0x100 0x1508; st 0x1012 2 0x101 0x0000; st 0x1FF8 3 0x100 0x002D;
                st 0x05B9 1 0x304 0x4D15; st 0x03A3 0 0x106 0x0000 ];
      idle = 16; exps = [ (4, Post ("core1.OUT", 0), 1); (5, Uio_out 0x00, 0x10) ] };
    { name = "m10-rbe1"; label = "m10"; mutation = "inv $ternary$L:26835$4516 .Y[0]"; trace = raw e4 "m10";
      steps = [ st 0x0001 0 0x100 0xCAFF; st 0x0000 2 0x103 0x0000; st 0x06F2 2 0x201 0x0000; st 0x142E 1 0x304 0x5000;
                st 0x06CC 2 0x106 0x0000; st 0x1000 4 0x100 0xFFFF ];
      idle = 16; exps = [ (4, Post ("RBE1", 0x80), 0x00) ] };
    { name = "m11-core1-nrzi"; label = "m11"; mutation = "cnot1 $ternary$L:34449$8756 .Y[15] ctrl[3]"; trace = raw e4 "m11";
      steps = [ st 0x0001 0 0x100 0xD200; st 0x0010 1 0x10D 0x03E1; st 0x0010 2 0x101 0x0000; st 0x1FF4 1 0x10B 0x8089;
                st 0x048A 1 0x108 0x3419; st 0x0CE3 1 0x304 0x5733; st 0x0F04 4 0x1F9 0xFFFF ];
      idle = 16; exps = [ (5, Post ("core1.NRZI_ST", 1), 0); (5, Post ("core1.OUT", 1), 0); (5, Post ("core1.STUFF_CNT", 0), 1) ] };
    { name = "m15-uio-out"; label = "m15"; mutation = "const0 $ternary$L:26366$4297 .Y[0]"; trace = raw e4 "m15";
      steps = [ st 0x0001 0 0x100 0xCAFF; st 0x0000 2 0x103 0x0000; st 0x000A 1 0x304 0x65C8; st 0x0106 1 0x112 0x6755;
                st 0x0101 4 0x1B1 0x0000 ];
      idle = 16; exps = [ (4, Uio_out 0x90, 0x80) ] };
    { name = "m16-core2-crc-r"; label = "m16"; mutation = "cnot0 $xor$L:31728$7316 .Y[2] ctrl[13]"; trace = raw e4 "m16";
      steps = [ st 0x0001 0 0x200 0xC417; st 0x0001 2 0x201 0x0000; st 0x1016 1 0x208 0x051B; st 0x1FF8 1 0x209 0x0001;
                st 0x021F 1 0x303 0x0011; st 0x0A4F 0 0x1B2 0x0000 ];
      idle = 16; exps = [ (4, Post ("core2.CRC_R", 0x0000), 0x0004) ] };
    { name = "m18-core2-underrun"; label = "m18"; mutation = "cnot0 $eq$L:32501$7748 .A[4] ctrl[1]"; trace = raw e5 "m18";
      steps = [ st 0x0001 0 0x200 0xC400; st 0x0000 2 0x203 0x0000; st 0x0001 1 0x200 0x9496; st 0x0006 2 0x004 0x0000;
                st 0x0115 0 0x1C9 0x0000 ];
      idle = 16; exps = [ (3, Post ("core2.UNDERRUN", 1), 0) ] };
    { name = "m21-core2-crc-ok"; label = "m21"; mutation = "const1 $ternary$L:31716$7310 .B[0]"; trace = raw e5 "m21";
      steps = [ st 0x0001 1 0x208 0xD311; st 0x0010 0 0x200 0xC411; st 0x0010 2 0x201 0x0000; st 0x0FC5 1 0x20D 0x0080;
                st 0x0C13 1 0x209 0x0001; st 0x0D64 3 0x000 0x0000; st 0x0F0B 0 0x0DD 0x0000 ];
      idle = 16; exps = [ (5, Post ("core2.CRC_OK", 1), 0); (5, Post ("core2.CRC_R", 0), 1) ] };
    (* README 7.9: core2 program LDI TR,#1; DELAY; NOP; WAIT (no timeout), T_CFG 0x0006 (k_T 6, clock units), START in
       268; DELAY issue 271, timeout 334 (step 71) with PS 0x3F kept; the mutant's mask 0x403F: no timeout, PS <- 0x40 *)
    { name = "m06-core2-ps"; label = "m06"; mutation = "cnot0 $ternary$L:24199$3184 .B[14] ctrl[8]"; trace = "";
      steps = [ st 0 0 0x200 0x9001; st 0 0 0x201 0x6520; st 0 0 0x202 0x2500; st 0 0 0x203 0x6500; st 0 1 0x201 0x0006;
                st 0 2 0x201 0x0000 ];
      idle = 82; exps = [ (71, Post ("core2.PS", 0x3F), 0x40) ] } ]

let what = function
  | Post (n, v) -> sp "%s = 0x%X" n v
  | Uio_out v -> sp "pad.uio_out = 0x%X" v
  | Port_addr (n, a) -> sp "port.%d REN = 1 and ADDR = 0x%X" n a

let with_value x m = match x with Post (n, _) -> Post (n, m) | Uio_out _ -> Uio_out m | Port_addr (n, _) -> Port_addr (n, m)

(* the cores column of predset.exe *)
let cores (t : S.t) =
  let far (r : S.row) =
    match r.S.op with
    | Some (o : Model.op) -> List.mem o.Model.typ [ 0; 1; 2; 3; 4; 6 ] && (let u = o.Model.addr lsr 8 in u = 1 || u = 2)
    | None -> false
  in
  if Array.exists far t.S.rows then 3 else 1

let stim_of (tg : target) =
  let k = List.length tg.steps - 1 in
  let b =
    B.create
      ~sources:[ sp "mutdir (W4-L follow-up, ruling 75): %s, directed at mutant %s (%s) of docs/plans/w4-l/mutants.txt" tg.name tg.label tg.mutation;
                 (if tg.trace = "" then
                    sp "rows from docs/plans/w4-l/README.md 7.9 (the control netlist, no trace): OPs at counters %d to %d, then %d idle rows" c0 (c0 + k) tg.idle
                  else
                    sp "rows from the phase-B trace %s: solver steps 0 to %d at counters %d to %d, then %d idle rows (docs/plans/w4-l/README.md 7.6)" tg.trace k c0 (c0 + k) tg.idle) ]
      ()
  in
  B.reset b;
  B.goto b c0;
  List.iter (fun s -> B.cycle ~v:s.e ~op:{ Model.typ = s.ty; addr = s.a; data = s.d } b) tg.steps;
  B.idle b tg.idle;
  B.to_stim b

(* the expectations on a fresh model run of [t]: (failures, number); an expectation of solver step j is evaluated in the
   row whose counter is c0 + j (post items on the export after that row's step, pre items on the row's outputs) *)
let check (t : S.t) (exps : (int * expect) list) =
  let s = Model.create ~build:t.S.build () in
  let get ex n = match List.assoc_opt n ex with Some (Model.V x) -> Some x | _ -> None in
  let seen = Hashtbl.create 16 in
  let fails = ref [] in
  Array.iter
    (fun (r : S.row) ->
       let is_reset = r.S.rst <> S.Run in
       let k = s.Model.counter in
       let o = Model.step s ~rst:is_reset ~v:r.S.v ?op:r.S.op () in
       let ex1 = Model.export s in
       if not is_reset then
         List.iteri
           (fun i (j, x) ->
              if c0 + j = k then begin
                Hashtbl.replace seen i ();
                let ok, got =
                  match x with
                  | Post (n, v) -> (match get ex1 n with Some y -> (y = v, sp "0x%X" y) | None -> (false, "absent"))
                  | Uio_out v -> (o.Model.uio_out = v, sp "0x%X" o.Model.uio_out)
                  | Port_addr (n, a) ->
                    let p = o.Model.ports.(n) in
                    (p.Model.ren && p.Model.paddr = Some a,
                     sp "ren=%b addr=%s" p.Model.ren (match p.Model.paddr with Some y -> sp "0x%X" y | None -> "none"))
                in
                if not ok then fails := sp "%s at step %d (counter %d): model %s" (what x) j k got :: !fails
              end)
           exps)
    t.S.rows;
  List.iteri (fun i (j, x) -> if not (Hashtbl.mem seen i) then fails := sp "%s at step %d (counter %d): never evaluated" (what x) j (c0 + j) :: !fails) exps;
  (List.rev !fails, List.length exps)

let control_exps tg = List.map (fun (j, x, _) -> (j, x)) tg.exps
let mutant_exps tg = List.map (fun (j, x, m) -> (j, with_value x m)) tg.exps

(* mkdir -p: run k1 (2026-11-23) stopped with Sys_error on OUTDIR = <missing parent>/stims; the parents are made too *)
let rec mkdir_p d =
  if d <> "" && d <> "/" && d <> "." && not (Sys.file_exists d) then begin
    mkdir_p (Filename.dirname d);
    try Sys.mkdir d 0o755 with Sys_error _ when Sys.file_exists d -> ()
  end

let cmd_gen dir =
  mkdir_p dir;
  let nbad = ref 0 in
  let lines =
    List.map
      (fun tg ->
         let t = stim_of tg in
         let f = Filename.concat dir (tg.name ^ ".stim") in
         S.write f t;
         let back = S.read f in
         if back.S.rows <> t.S.rows || back.S.build <> t.S.build then failwith (sp "%s: read back differs from what was written" f);
         let md5 = Digest.to_hex (Digest.file f) in
         let rows = Array.length t.S.rows in
         let fails, n = check t (control_exps tg) in
         (match fails with
          | [] -> print_endline (sp "MDSET CHECK %s OK %d expectations rows=%d md5=%s target=%s" tg.name n rows md5 tg.label)
          | _ ->
            incr nbad;
            print_endline (sp "MDSET CHECK %s FAIL %d of %d: %s (rows=%d md5=%s target=%s)" tg.name (List.length fails) n (String.concat "; " fails) rows md5 tg.label));
         sp "mutdir %s %d dir - %d %s" tg.name (cores t) rows md5)
      targets
  in
  Out_channel.with_open_bin (Filename.concat dir "sets.txt") (fun oc ->
      output_string oc "# mutdir.exe gen: set name cores kind seed rows md5 (docs/plans/w4-l/README.md 7.6)\n";
      List.iter (fun l -> output_string oc (l ^ "\n")) lines);
  let n = List.length targets in
  if !nbad = 0 then (print_endline (sp "MDGEN OK %d stimuli" n); exit 0)
  else (print_endline (sp "MDGEN CHECK-FAIL %d of %d" !nbad n); exit 1)

let cmd_bad () =
  let wrong = ref 0 and n = ref 0 in
  List.iter
    (fun tg ->
       incr n;
       let mx = mutant_exps tg in
       let fails, _ = check (stim_of tg) mx in
       if mx <> [] && List.length fails = List.length mx then
         print_endline (sp "MDBAD %s mutant-values FAILS-AS-WANTED: %s (%d of %d fail)" tg.name (List.hd fails) (List.length fails) (List.length mx))
       else begin
         incr wrong;
         print_endline (sp "MDBAD %s mutant-values WRONG: %d of %d expectations with the mutant's values pass on the model" tg.name (List.length mx - List.length fails) (List.length mx))
       end)
    targets;
  incr n;
  (match targets with
   | tg :: _ ->
     let fails, _ = check (stim_of tg) [ (1_000_000, Post ("CYCLE", 0)) ] in
     if fails <> [] then print_endline (sp "MDBAD never-reached FAILS-AS-WANTED: %s" (List.hd fails))
     else begin incr wrong; print_endline "MDBAD never-reached WRONG: an expectation that is never evaluated passed" end
   | [] -> incr wrong; print_endline "MDBAD never-reached WRONG: no target");
  if !wrong = 0 then (print_endline (sp "MDBAD OK %d planted cases fail" !n); exit 0)
  else (print_endline (sp "MDBAD WRONG %d of %d" !wrong !n); exit 1)

let () =
  match List.tl (Array.to_list Sys.argv) with
  | [ "gen"; dir ] -> (try cmd_gen dir with Stdlib.Exit -> exit 0 | e -> print_endline ("MDGEN ERROR: " ^ Printexc.to_string e); exit 2)
  | [ "bad" ] -> (try cmd_bad () with Stdlib.Exit -> exit 0 | e -> print_endline ("MDBAD ERROR: " ^ Printexc.to_string e); exit 2)
  | _ -> print_endline "usage: mutdir.exe gen OUTDIR | bad"; exit 2
