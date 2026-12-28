(* test/lockstep/rmap/rmapset.ml: the directed read-map stimulus of the W4-J fix round (role 乙, 2026-11-22; main-session
   ruling 63, docs/plans/w4-j/README.md 13.4): every core traps on an illegal word, so its sticky ILL is 1 and OVERRUN
   0, then the host clears ILL of core 1 only; the read-map mapping compares core<n>.ILL and core<n>.OVERRUN with the
   FLAGS word of the A.9 read map (the boundary output rmap, word RA at [16 RA + 15 : 16 RA]), so that the planted
   boundary defect rmap_ill_bit3 (ILL at FLAGS bit 3, OVERRUN at bit 4; hw/rtl/boundary.mli) is visible to the lockstep
   harness. Written from the spec, not from the RTL: docs/specs/isa.md (tag s13-w4a) 4.21 (0xFFFF is illegal; the trap
   halts the core with PC = the address of the illegal word and sets the sticky ILL), 2.15.5 (write register core n
   index 4, FLAG_CLR: [1] OVERRUN, [2] ILL), A.9 (per core n base B = 0x10 n; B+9 FLAGS: [3] OVERRUN, [4] ILL), 3.14.2
   (START), A.8 (OPs); the bit select of tools/lockstep/README.md H.11 "Bit select".

   Stimulus rmap-ill (three cores, one chip reset and scrub, one OP per cycle from cycle 256): WPROG n 0x00 0xFFFF for
   n = 0, 1, 2; START of cores 0, 1, 2 in the cycles T, T+1, T+2; expected: at cycle T-1 every core ILL = 0 and
   OVERRUN = 0; at cycle T+24 every core ILL = 1, OVERRUN = 0, PC = 0x00. Then at cycle C (= T+30) WREG core 1 index
   4 data 0x4 (FLAG_CLR of ILL); expected at C+10 and C+39: core 1 ILL = 0, cores 0 and 2 ILL = 1, every OVERRUN = 0.
   40 rows after C, the stimulus ends.

   Read-map mapping of a side: the side's default mapping (Lockstep.Mapping.default for --rtl cyclesim,
   Lockstep_verilator.Vl_side.default_mapping for --rtl verilator) with the rows core<n>.ILL and core<n>.OVERRUN
   replaced by "node rmap[16 (16 n + 9) + 4]" and "node rmap[16 (16 n + 9) + 3]" (148/147, 404/403, 660/659), and the
   registers the replaced rows named, written as internal rows with the reason.

   usage (from the root of the tree; OCaml runs only on the build machine):
     rmapset.exe gen OUTDIR   writes OUTDIR/rmap-ill.stim, OUTDIR/map-rmap-cyclesim.txt, OUTDIR/map-rmap-verilator.txt;
                              "RMAPSET CHECK rmap-ill OK <n> expectations rows=<r> md5=<m>" or "RMAPSET CHECK rmap-ill
                              FAIL <k> of <n>: ..." (every expectation checked on a fresh model run of the written
                              stimulus), "RMAPSET MAP <file> replaced=6 internal=<i> md5=<m>" per mapping (read back
                              with Lockstep.Mapping.read); last line "RMAPGEN OK" (exit 0), "RMAPGEN CHECK-FAIL" (exit 1)
                              or "RMAPGEN ERROR: <why>" (exit 2)
     rmapset.exe bad          the expectation checker's own red test: the first expectation negated, one expectation at
                              a cycle never reached, and every ILL expectation of cycle T+24 read as 0 (an ILL that
                              never sets), each must fail on the model; "RMAPBAD <case> FAILS-AS-WANTED: ..." or
                              "RMAPBAD <case> WRONG ..."; last line "RMAPBAD OK <n> planted cases fail" (exit 0) or
                              "RMAPBAD WRONG <k> of <n>" (exit 1) *)
open Modelrun_model
module B = Lockstep.Conv.Builder
module S = Lockstep.Stim
module M = Lockstep.Mapping

let sp = Printf.sprintf

(* ------------------------------------------------------------------ words, OPs and read-map bits (isa) *)
let illegal_word = 0xFFFF (* 4.21: "0x0000 (scrubbed memory) and 0xFFFF are illegal" *)
let start n = B.ctrl n 1 (* 3.14.2, A.8 *)
let flag_clr_ill n = B.wreg n 4 0x4 (* 2.15.5: core n index 4 FLAG_CLR, [2] ILL *)
let flags_ra n = (0x10 * n) + 9 (* A.9: B = 0x10 n, B+9 FLAGS *)
let ill_bit n = (16 * flags_ra n) + 4 (* A.9 FLAGS [4] ILL; rmap word RA at [16 RA + 15 : 16 RA] *)
let ovr_bit n = (16 * flags_ra n) + 3 (* A.9 FLAGS [3] OVERRUN *)

(* ------------------------------------------------------------------ expectations on the model's run *)
type exp = { what : string; f : (string -> int option) -> bool; item : string }

let eq n v = { what = sp "%s = 0x%X" n v; f = (fun g -> g n = Some v); item = n }

type plan = { stim : S.t; exps : (int * exp) list; t_start : int }

let build () =
  let b = B.create ~sources:[ "rmapset (W4-J fix round): rmap-ill, every core traps on 0xFFFF, FLAG_CLR of ILL on core 1";
                              "isa (s13-w4a): 4.21, 2.15.5, A.9, 3.14.2, A.8; docs/plans/w4-j/README.md 13.4" ] () in
  let exps = ref [] in
  let at k es = List.iter (fun e -> exps := (k, e) :: !exps) es in
  let cnt () = match B.counter b with Some c -> c | None -> invalid_arg "counter before the first reset" in
  let op o = B.cycle ~op:o b in
  B.reset b;
  B.goto b 256;
  for n = 0 to 2 do op (B.wprog n 0x00 illegal_word) done;
  let t = cnt () in
  at (t - 1) (List.concat_map (fun n -> [ eq (sp "core%d.ILL" n) 0; eq (sp "core%d.OVERRUN" n) 0 ]) [ 0; 1; 2 ]);
  for n = 0 to 2 do op (start n) done;
  at (t + 24) (List.concat_map (fun n -> [ eq (sp "core%d.ILL" n) 1; eq (sp "core%d.OVERRUN" n) 0; eq (sp "core%d.PC" n) 0 ]) [ 0; 1; 2 ]);
  B.idle b (t + 30 - cnt ());
  let c = cnt () in
  op (flag_clr_ill 1);
  let after_clr = [ eq "core0.ILL" 1; eq "core1.ILL" 0; eq "core2.ILL" 1; eq "core0.OVERRUN" 0; eq "core1.OVERRUN" 0; eq "core2.OVERRUN" 0 ] in
  at (c + 10) after_clr;
  at (c + 39) after_clr;
  B.idle b (c + 40 - cnt ());
  { stim = B.to_stim b; exps = List.rev !exps; t_start = t }

(* the expectations on a fresh model run of [t]: (failures, number of expectations); an expectation at cycle k is
   evaluated on the export after the step of the row whose counter is k *)
let check (t : S.t) exps =
  let s = Model.create ~build:t.S.build () in
  let get ex n = match List.assoc_opt n ex with Some (Model.V x) -> Some x | _ -> None in
  let seen = Hashtbl.create 64 in
  let fails = ref [] in
  Array.iter
    (fun (r : S.row) ->
       let is_reset = r.S.rst <> S.Run in
       let k = s.Model.counter in
       let _ = Model.step s ~rst:is_reset ~v:r.S.v ?op:r.S.op () in
       let ex1 = Model.export s in
       if not is_reset then
         List.iteri
           (fun i (kk, e) ->
              if kk = k then begin
                Hashtbl.replace seen i ();
                if not (e.f (get ex1)) then fails := sp "%s at cycle %d (model %s)" e.what kk (match get ex1 e.item with Some v -> sp "0x%X" v | None -> "absent") :: !fails
              end)
           exps)
    t.S.rows;
  List.iteri (fun i (kk, e) -> if not (Hashtbl.mem seen i) then fails := sp "%s at cycle %d: never evaluated" e.what kk :: !fails) exps;
  (List.rev !fails, List.length exps)

(* ------------------------------------------------------------------ the read-map mapping of a side *)
let rmap_mapping ~side (m : M.t) =
  let rows = ref m.M.rows and internal = ref m.M.internal and replaced = ref 0 in
  List.iter
    (fun n ->
       List.iter
         (fun (item, bit) ->
            match M.find m item with
            | Some (M.Node r) ->
              incr replaced;
              rows := List.map (fun (i, s) -> if i = item then (i, M.Node (sp "rmap[%d]" bit)) else (i, s)) !rows;
              if not (List.mem_assoc r !internal) then
                internal :=
                  !internal
                  @ [ (r, sp "the register of %s, which the read-map mapping (docs/plans/w4-j/README.md 13.4) reads from the A.9 FLAGS word of core %d, rmap[%d]" item n bit) ]
            | Some s -> failwith (sp "%s: the %s default mapping row is %S, not a node" item side (M.src_to_string s))
            | None -> failwith (sp "%s: no row in the %s default mapping" item side))
         [ (sp "core%d.ILL" n, ill_bit n); (sp "core%d.OVERRUN" n, ovr_bit n) ])
    [ 0; 1; 2 ];
  ({ m with M.rows = !rows; internal = !internal }, !replaced)

let write_mapping dir name ~side m =
  let m', replaced = rmap_mapping ~side m in
  let f = Filename.concat dir name in
  Out_channel.with_open_bin f (fun oc -> output_string oc (M.to_string m'));
  let back = M.read f in
  if back.M.rows <> m'.M.rows || back.M.internal <> m'.M.internal then failwith (sp "%s: read back differs from what was written" f);
  print_endline (sp "RMAPSET MAP %s replaced=%d internal=%d md5=%s" name replaced (List.length m'.M.internal) (Digest.to_hex (Digest.file f)))

let cmd_gen dir =
  (try Sys.mkdir dir 0o755 with Sys_error _ -> ());
  let p = build () in
  let fails, n = check p.stim p.exps in
  let f = Filename.concat dir "rmap-ill.stim" in
  S.write f p.stim;
  let ok =
    match fails with
    | [] -> print_endline (sp "RMAPSET CHECK rmap-ill OK %d expectations rows=%d md5=%s" n (Array.length p.stim.S.rows) (Digest.to_hex (Digest.file f))); true
    | _ -> print_endline (sp "RMAPSET CHECK rmap-ill FAIL %d of %d: %s" (List.length fails) n (String.concat "; " fails)); false
  in
  write_mapping dir "map-rmap-cyclesim.txt" ~side:"cyclesim" M.default;
  write_mapping dir "map-rmap-verilator.txt" ~side:"verilator" Lockstep_verilator.Vl_side.default_mapping;
  if ok then (print_endline "RMAPGEN OK"; exit 0) else (print_endline "RMAPGEN CHECK-FAIL"; exit 1)

let cmd_bad () =
  let p = build () in
  let wrong = ref 0 and n = ref 0 in
  let ill_never =
    List.map (fun (k, e) -> if k = p.t_start + 24 && String.ends_with ~suffix:".ILL" e.item then (k, eq e.item 0) else (k, e)) p.exps
  in
  let planted =
    [ ("negated-first",
       match p.exps with
       | (k, e) :: rest -> (k, { e with what = "NOT " ^ e.what; f = (fun g -> not (e.f g)) }) :: rest
       | [] -> []);
      ("never-reached", (1_000_000, eq "core0.ILL" 1) :: p.exps);
      ("ill-never-set", ill_never) ]
  in
  List.iter
    (fun (pn, ex) ->
       incr n;
       let fails, _ = check p.stim ex in
       if fails <> [] && ex <> [] then print_endline (sp "RMAPBAD %s FAILS-AS-WANTED: %s (%d failures)" pn (List.hd fails) (List.length fails))
       else begin incr wrong; print_endline (sp "RMAPBAD %s WRONG: the planted expectations pass" pn) end)
    planted;
  if !wrong = 0 then (print_endline (sp "RMAPBAD OK %d planted cases fail" !n); exit 0)
  else (print_endline (sp "RMAPBAD WRONG %d of %d" !wrong !n); exit 1)

let () =
  match List.tl (Array.to_list Sys.argv) with
  | [ "gen"; dir ] -> (try cmd_gen dir with Stdlib.Exit -> exit 0 | e -> print_endline ("RMAPGEN ERROR: " ^ Printexc.to_string e); exit 2)
  | [ "bad" ] -> (try cmd_bad () with Stdlib.Exit -> exit 0 | e -> print_endline ("RMAPBAD ERROR: " ^ Printexc.to_string e); exit 2)
  | _ -> print_endline "usage: rmapset.exe gen OUTDIR | bad"; exit 2
