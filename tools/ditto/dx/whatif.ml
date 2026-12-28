(* W11-DITTO B1: the what-if replay ("record once, decode many", tape.md 13.5; design v1 line 117).

   A recorded STREAM tape holds the only two inputs of the replay boundary: M (the 13 inputs as the chip's own
   synchronizers resolved them, per cycle) and OP (the host's operations, per cycle); tape 2.1. [run] steps two
   Cyclesims of that boundary (Protoemu_rtl.Boundary.circuit, the Hardcaml source the chip was generated from; through
   Ditto_rtl.Rreplay, which is not changed) side by side from reset:
     - the recorded run: the tape's M and the tape's OPs. Every checkpoint of the tape is compared (MISR of tape
       6.3); a tape that does not replay is refused and nothing is predicted from it;
     - the what-if run: the same M, other OPs: the tape's with edited data words ([Set_op]), or the OPs of another
       tape ([ops_from]: another program, configuration and host schedule), and the host's FIFO pops either as
       recorded or by an infinitely fast host ([Fast], tape 13.5: a pop in every cycle without another OP in which
       an RX FIFO holds a word).
   Results: the words the what-if run delivers to the host (the head of the RX FIFO in the cycle of each pop
   operation, tape 2.5 type 4), its per-cycle trace (M, OP, Q of tape 6.2), from which predict_tape.py writes the
   tape the chip would record, and the divergence horizon: the first cycle in which the pads the what-if run drives
   (Q[22:0]: uo_out[6:0] without the trace port, uio_out, uio_oe) differ from the recorded run's. From that cycle
   on the recorded inputs no longer describe what the peer would have done (tape 13.5), and the tool marks every
   later result as not claimed.

   W11-DITTO B4/B7 additions:
     - [ops_script]: the host operations of the what-if run come from a text file instead of a tape (a host session
       that was never recorded). Lines "op CYCLE TYPE ADDR DATA" and "xpop CYCLE CORE J SNAP": a pop RX FIFO
       operation of core CORE in cycle CYCLE if and only if J < the RX FIFO count of that core in cycle SNAP, the
       count snapshot of an XFER frame (isa A.6.8: host_if takes rx_avail in the cycle byte 0 completes and pops
       min(n_rx, rx_avail) words);
     - [hold_m]: one of the 13 inputs held at a level from before the reset release to the end of the what-if run
       (a pin strapped differently, as LISTEN on ui_in[4]); the two synchronizer flops are reset, so M shows the
       level from cycle 2 (tape 2.3, 5.10);
     - the divergence latch of both runs at the end (isa 8.9.2: the registers chip_latch_* and chip_divcnt of
       hw/rtl/div_latch.ml) and the first cycle in which ATTN reads 1.

   [stub] is the stated bad implementation of the red run: with "let stub = true" [run] answers Unimplemented. *)
module T = Ditto.Tape
module Q = Ditto.Q
module M = Modelrun_model.Model
module R = Ditto_rtl.Rreplay

let stub = false
let sp = Printf.sprintf

exception Refused of string
exception Unimplemented

let refuse fmt = Printf.ksprintf (fun m -> raise (Refused m)) fmt

type edit = Set_op of int * int  (* tape cycle, new data word of the host operation of that cycle *)
type pop_mode = Recorded | Fast

(* one pop RX FIFO operation of the what-if run; p_word = None: the FIFO was empty (the boundary rejects the OP) *)
type pop = { p_cycle : int; p_core : int; p_count : int; p_word : int option }

(* the divergence latch after the last cycle of a run; l_attn_first: the first cycle in which ATTN reads 1 *)
type latch = {
  l_kind : int; l_cycle : int; l_core : int; l_pc : int; l_vpin : int; l_expected : int; l_observed : int;
  l_err : int; l_code : int; l_divcnt : int; l_attn_first : int option;
}

type result = {
  design_id : int;
  cycles : int;                      (* the what-if run covers tape cycles [0, cycles) *)
  cp_ok : int;                       (* recorded run: checkpoints of the input tape that matched ... *)
  cp_all : int;                      (* ... of this many in the tape *)
  n_ops : int;                       (* host operations of the what-if run *)
  changed_ops : int;                 (* cycles in which its OP is not the input tape's *)
  pops : pop list;
  horizon : (int * int option) option;   (* first cycle, lowest differing Q bit, of the driven pads *)
  first_q : (int * int option) option;   (* the same for the whole Q: pads and the three program counters *)
  rows : Ditto.Trace.row array;      (* the what-if run per cycle: V = M, M, OP, Q *)
  latch_recorded : (latch, string) Stdlib.result;   (* Error: the latch registers were not found in the simulator *)
  latch_whatif : (latch, string) Stdlib.result;
  detail : string list;
}

let load_tape ~registry path =
  let words =
    try Ditto.Trace.read_words path with
    | Ditto.Trace.Bad_file m -> refuse "%s: %s" path m
    | Sys_error m -> refuse "%s" m
  in
  let tapes = try T.decode words with T.Bad (i, m) -> refuse "%s: decode: word %d: %s" path i m in
  let t = match tapes with [ t ] -> t | l -> refuse "%s holds %d tapes, not 1" path (List.length l) in
  if not (List.mem t.T.design_id registry) then
    refuse "%s: design ID 0x%08X is not in the registry" path t.T.design_id;
  if t.T.design_id <> R.compiled_id then
    refuse "%s: design ID 0x%08X is not the ID compiled into this replay RTL (0x%08X)" path t.T.design_id R.compiled_id;
  (match t.T.ending with
   | T.Closed _ -> ()
   | T.Overflow _ | T.Truncated _ -> refuse "%s: not a tape closed by RECCLOSE without OVERFLOW" path);
  t

let apply_edits (ops : M.op option array) edits add =
  List.iter
    (function
      | Set_op (c, d) ->
        if c < 0 || c >= Array.length ops then refuse "--set-op %d: outside the %d cycles of the run" c (Array.length ops);
        if d < 0 || d > 0xFFFF then refuse "--set-op %d: data 0x%X has more than 16 bits" c d;
        (match ops.(c) with
         | None -> refuse "--set-op %d: no host operation in cycle %d" c c
         | Some o ->
           let o' = { o with M.data = d } in
           add (sp "edit: cycle %d: OP %s -> %s" c (Ditto.Trace.op_to_string (Some o)) (Ditto.Trace.op_to_string (Some o')));
           ops.(c) <- Some o'))
    edits

let pads q = q land R.pad_mask

(* the ops script: (unconditional OPs per cycle, conditional pops per cycle: core, j, snapshot cycle) *)
let read_ops_script path n =
  let ops = Array.make n None in
  let xp = Hashtbl.create 64 in
  let lines =
    try In_channel.with_open_bin path In_channel.input_all |> String.split_on_char '\n'
    with Sys_error m -> refuse "%s" m
  in
  let num ln s = match int_of_string_opt s with Some x -> x | None -> refuse "%s line %d: %S is not a number" path ln s in
  let free ln c =
    if c < 0 || c >= n then refuse "%s line %d: cycle %d is outside the %d cycles of the run" path ln c n;
    if ops.(c) <> None || Hashtbl.mem xp c then refuse "%s line %d: a second host operation in cycle %d" path ln c
  in
  List.iteri
    (fun i line ->
       let ln = i + 1 in
       let line = match String.index_opt line '#' with Some k -> String.sub line 0 k | None -> line in
       match List.filter (fun t -> t <> "") (String.split_on_char ' ' (String.trim line)) with
       | [] -> ()
       | [ "op"; c; t; a; d ] ->
         let c = num ln c and t = num ln t and a = num ln a and d = num ln d in
         free ln c;
         if t < 0 || t > 7 || a < 0 || a > 0x3FF || d < 0 || d > 0xFFFF then
           refuse "%s line %d: OP %d.%X.%X out of range" path ln t a d;
         ops.(c) <- Some { M.typ = t; addr = a; data = d }
       | [ "xpop"; c; k; j; s ] ->
         let c = num ln c and k = num ln k and j = num ln j and s = num ln s in
         free ln c;
         if k < 0 || k > 2 || j < 0 || j > 15 || s < 0 || s >= c then
           refuse "%s line %d: xpop core %d, word %d, snapshot cycle %d, pop cycle %d" path ln k j s c;
         Hashtbl.replace xp c (k, j, s)
       | _ -> refuse "%s line %d: neither 'op CYCLE TYPE ADDR DATA' nor 'xpop CYCLE CORE J SNAP'" path ln)
    lines;
  (ops, xp)

(* a register of the replay simulator by the end of its name *)
let reg_by_suffix (s : R.sim) name =
  let ends ~suffix x =
    let n = String.length x and k = String.length suffix in
    n >= k && String.sub x (n - k) k = suffix
  in
  let hits =
    List.filter_map
      (fun (ns, k, _) ->
         match k with
         | R.KReg r when List.exists (fun x -> x = name || ends ~suffix:("$" ^ name) x) ns -> Some r
         | _ -> None)
      (Array.to_list s.R.sigs)
  in
  match hits with
  | [ r ] -> r
  | l -> refuse "internal: %d registers named %s in the replay simulator" (List.length l) name

let latch_readers (s : R.sim) : int option -> (latch, string) Stdlib.result =
  match
    let f name = reg_by_suffix s name in
    let rs = List.map (fun n -> f ("chip_latch_" ^ n)) [ "kind"; "cycle"; "core"; "pc"; "vpin"; "expected"; "observed"; "err"; "code" ] in
    (rs, f "chip_divcnt")
  with
  | exception Refused m -> fun _ -> Error m
  | rs, dc ->
    fun attn_first ->
      let v r = Hardcaml.Cyclesim.Reg.to_int r in
      (match List.map v rs with
       | [ kind; cycle; core; pc; vpin; expected; observed; err; code ] ->
         Ok
           { l_kind = kind; l_cycle = cycle land 0xFFFF_FFFF; l_core = core; l_pc = pc; l_vpin = vpin;
             l_expected = expected; l_observed = observed;
             l_err = (if err land 0x100 <> 0 then (err land 0x1FF) - 512 else err land 0x1FF);
             l_code = code; l_divcnt = v dc; l_attn_first = attn_first }
       | _ -> Error "internal: latch fields")

let run ?(standin = "good") ?(seed = 1) ?ops_from ?ops_script ?(hold_m = []) ?(edits = []) ?(pop_mode = Recorded)
    ~registry_path ~tape_path () : result =
  if stub then raise Unimplemented;
  let detail = ref [] in
  let add s = detail := s :: !detail in
  let registry =
    try Ditto.Replay.read_registry registry_path with
    | Ditto.Replay.Refused m -> refuse "%s" m
    | Sys_error m -> refuse "%s" m
  in
  let t = load_tape ~registry tape_path in
  let e = Ditto.Replay.covered_of t in
  let ms = T.m_per_cycle t e in
  let ops_base = T.op_per_cycle t e in
  add (sp "input tape %s: design ID 0x%08X, cycles [0, %d), %d pin records, %d host operations, %d checkpoints"
         tape_path t.T.design_id e (List.length t.T.pins - 1) (List.length t.T.ops) (List.length t.T.cps));
  let xpops = ref (Hashtbl.create 1) in
  let n, ops_new =
    match ops_from, ops_script with
    | Some _, Some _ -> refuse "--ops-from and --ops-script: one source of host operations, not two"
    | None, Some p ->
      let ops, xp = read_ops_script p e in
      xpops := xp;
      add (sp "host operations from the script %s: %d operations, %d conditional pops (isa A.6.8)" p
             (Array.fold_left (fun k o -> if o <> None then k + 1 else k) 0 ops) (Hashtbl.length xp));
      (e, ops)
    | None, None -> (e, Array.copy ops_base)
    | Some p, None ->
      let t2 = load_tape ~registry p in
      let e2 = Ditto.Replay.covered_of t2 in
      let n = min e e2 in
      add (sp "host operations from %s: cycles [0, %d), %d host operations; the what-if run covers [0, %d)"
             p e2 (List.length t2.T.ops) n);
      (n, T.op_per_cycle t2 n)
  in
  apply_edits ops_new edits add;
  (match pop_mode with
   | Recorded -> ()
   | Fast ->
     Array.iteri (fun c o -> match o with Some (o : M.op) when o.M.typ = 4 -> ops_new.(c) <- None | _ -> ()) ops_new;
     Hashtbl.reset !xpops;
     add "pops: by an infinitely fast host (the recorded pop operations are left out)");
  (* the inputs of the what-if run: the tape's M, with the held pins *)
  let ms_w =
    if hold_m = [] then ms
    else begin
      let a = Array.copy ms in
      List.iter
        (fun (bit, level) ->
           if bit < 0 || bit > 12 || level < 0 || level > 1 then refuse "--hold-m %d:%d: bit 0..12, level 0 or 1" bit level;
           let changed = ref 0 and ones = ref 0 in
           Array.iteri
             (fun c m ->
                let want = if c >= 2 then level else 0 in
                if (m lsr bit) land 1 = 1 then incr ones;
                let m' = (m land lnot (1 lsl bit)) lor (want lsl bit) in
                if m' <> m then incr changed;
                a.(c) <- (a.(c) land lnot (1 lsl bit)) lor (want lsl bit))
             ms;
           add (sp "hold-m: input %d held at %d (M from cycle 2); the tape has it at 1 in %d cycles; %d cycles changed"
                  bit level !ones !changed))
        hold_m;
      a
    end
  in
  let snaps = Hashtbl.create 64 in
  Hashtbl.iter (fun _ (k, _, s) -> Hashtbl.replace snaps (s, k) (-1)) !xpops;
  let snap_cycles = Hashtbl.create 64 in
  Hashtbl.iter (fun (s, _) _ -> Hashtbl.replace snap_cycles s ()) snaps;
  let sb = try R.create ~seed ~standin () with R.Refused m -> refuse "%s" m in
  let sw = R.create ~seed ~standin () in
  R.reset_and_release sb;
  R.reset_and_release sw;
  let latch_b = latch_readers sb and latch_w = latch_readers sw in
  let attn_b = ref None and attn_w = ref None in
  let sched = Hashtbl.create 64 in
  List.iter (fun (cp : T.cp) -> if not cp.T.forced then Hashtbl.replace sched cp.T.cyc cp) t.T.cps;
  let forced = List.find_opt (fun (cp : T.cp) -> cp.T.forced) t.T.cps in
  let misr = ref 0 and cp_ok = ref 0 and cp_bad = ref None in
  let rows = Array.make n { Ditto.Trace.v = 0; m = 0; op = None; q = 0 } in
  let pops = ref [] and horizon = ref None and first_q = ref None and changed = ref 0 and n_ops = ref 0 in
  let c = ref 0 in
  while !c < e && !cp_bad = None do
    let cy = !c in
    (* the recorded run *)
    R.apply sb ~rst_sync_n:true ~m:ms.(cy) ~op:ops_base.(cy);
    sb.R.pre ();
    let qb = R.q_now sb in
    if !attn_b = None && sb.R.out "attn" = 1 then attn_b := Some cy;
    misr := Q.misr_step !misr qb;
    (match Hashtbl.find_opt sched cy with
     | Some cp -> if cp.T.misr = !misr then incr cp_ok else cp_bad := Some (cp, !misr)
     | None -> ());
    sb.R.post ();
    (* the what-if run *)
    if cy < n then begin
      let op = ref ops_new.(cy) in
      (match Hashtbl.find_opt !xpops cy with
       | Some (k, j, s) -> if j < Hashtbl.find snaps (s, k) then op := Some { M.typ = 4; addr = k lsl 8; data = 0 }
       | None -> ());
      R.apply sw ~rst_sync_n:true ~m:ms_w.(cy) ~op:!op;
      sw.R.pre ();
      if Hashtbl.mem snap_cycles cy then begin
        let cnt = sw.R.out "rx_count" in
        for k = 0 to 2 do
          if Hashtbl.mem snaps (cy, k) then Hashtbl.replace snaps (cy, k) ((cnt lsr (4 * k)) land 0xF)
        done
      end;
      if !attn_w = None && sw.R.out "attn" = 1 then attn_w := Some cy;
      (match pop_mode, !op with
       | Fast, None ->
         let cnt = sw.R.out "rx_count" in
         let core =
           if cnt land 0xF > 0 then Some 0
           else if (cnt lsr 4) land 0xF > 0 then Some 1
           else if (cnt lsr 8) land 0xF > 0 then Some 2
           else None
         in
         (match core with
          | Some k ->
            op := Some { M.typ = 4; addr = k lsl 8; data = 0 };
            R.apply sw ~rst_sync_n:true ~m:ms_w.(cy) ~op:!op;
            sw.R.pre ()
          | None -> ())
       | _ -> ());
      let qw = R.q_now sw in
      (match !op with
       | Some (o : M.op) when o.M.typ = 4 ->
         let core = (o.M.addr lsr 8) land 3 in
         let count = if core < 3 then (sw.R.out "rx_count" lsr (4 * core)) land 0xF else 0 in
         let head = if core < 3 then (sw.R.out "rx_head" lsr (16 * core)) land 0xFFFF else 0 in
         pops := { p_cycle = cy; p_core = core; p_count = count; p_word = (if count > 0 then Some head else None) } :: !pops
       | _ -> ());
      if !op <> None then incr n_ops;
      if !op <> ops_base.(cy) then incr changed;
      if !first_q = None && qw <> qb then first_q := Some (cy, Q.first_diff qb qw);
      if !horizon = None && pads qw <> pads qb then horizon := Some (cy, Q.first_diff (pads qb) (pads qw));
      rows.(cy) <- { Ditto.Trace.v = ms_w.(cy); m = ms_w.(cy); op = !op; q = qw };
      sw.R.post ()
    end;
    incr c
  done;
  (match forced with
   | Some cp when !cp_bad = None -> if cp.T.misr = !misr then incr cp_ok else cp_bad := Some (cp, !misr)
   | _ -> ());
  (match !cp_bad with
   | Some ((cp : T.cp), got) ->
     refuse
       "the input tape does not replay on this RTL: %s checkpoint of cycle %d: tape MISR 0x%08X, replay MISR 0x%08X; nothing is predicted from it"
       (if cp.T.forced then "forced" else "scheduled") cp.T.cyc cp.T.misr got
   | None -> ());
  let cp_all = List.length t.T.cps in
  add (sp "recorded run: %d of %d checkpoints of the input tape match" !cp_ok cp_all);
  if !cp_ok <> cp_all then refuse "internal: %d of %d checkpoints compared" !cp_ok cp_all;
  {
    design_id = t.T.design_id;
    cycles = n;
    cp_ok = !cp_ok;
    cp_all;
    n_ops = !n_ops;
    changed_ops = !changed;
    pops = List.rev !pops;
    horizon = !horizon;
    first_q = !first_q;
    rows;
    latch_recorded = latch_b !attn_b;
    latch_whatif = latch_w !attn_w;
    detail = List.rev !detail;
  }
