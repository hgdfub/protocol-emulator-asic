(* Shared helpers of the batch-1 bin predicates (W4-N role 己, 2026-11-21; contract tools/coverage/pred/README.md P.3:
   a predicate reads only its view). Not a batch. Everything here reads the view: the export before and after the
   step (value_before / value_after, None for X), the row's inputs (rst, V, OP) and the model's outputs (monitors,
   ports, events). The instruction-word classifier and the condition evaluator are written from isa 5.2, 5.4, 5.7 and
   5.8 directly; they do not call the model's decoder. *)
open Modelrun_model
module P = Lockstep.Pred
module B = Lockstep.Conv.Builder

let sp = Printf.sprintf
let ( let* ) = Option.bind

(* ---- export access ---- *)
let cn i n = sp "core%d.%s" i n
let bv (v : P.view) n = P.value_before v n
let av (v : P.view) n = P.value_after v n
let cb v i n = bv v (cn i n)
let ca v i n = av v (cn i n)
let bit x k = (x lsr k) land 1 = 1
let fld w hi lo = (w lsr lo) land ((1 lsl (hi - lo + 1)) - 1)
let flag_b v i n = cb v i n = Some 1
let flag_a v i n = ca v i n = Some 1
let cores = [ 0; 1; 2 ]
let opt_list = function Some x -> [ x ] | None -> []
let uniq l = List.sort_uniq compare l

(* a running row: not a reset row, the model not stopped (its export is a value) *)
let live (v : P.view) = (not v.P.rst) && bv v "CYCLE" <> None && av v "CYCLE" <> None

(* ---- monitors (isa 3.14.8) of core i in this row ---- *)
let mon (v : P.view) i =
  let m = v.P.outputs.Model.mons in
  if (not v.P.rst) && i >= 0 && i < Array.length m then Some m.(i) else None

let mf f v i = match mon v i with Some m -> f m | None -> false
let issue = mf (fun m -> m.Model.issue)
let retire = mf (fun m -> m.Model.retire)
let stall = mf (fun m -> m.Model.stall)
let trap = mf (fun m -> m.Model.trap)
let refetch = mf (fun m -> m.Model.refetch)
let hold = mf (fun m -> m.Model.hold)
let tick = mf (fun m -> m.Model.tick)

(* an execute cycle of the word in DOUT: it stalls, retires or traps *)
let exec v i = stall v i || retire v i || trap v i

(* the first execute cycle of an instruction (its issue cycle; a trap cycle is one) *)
let first_exec v i = exec v i && issue v i

let port (v : P.view) i =
  let p = v.P.outputs.Model.ports in
  if (not v.P.rst) && i >= 0 && i < Array.length p then Some p.(i) else None

(* the word that executes in this row: DOUT as held in the cycle (isa 5.8: D = DOUT) *)
let word v i = if exec v i then cb v i "DOUT" else None

let run_b v i = cb v i "RUN"   (* 0 HALTED, 1 FETCH (refetch), 2 RUN *)
let halted_b v i = run_b v i = Some 0
let halted_a v i = ca v i "RUN" = Some 0

(* ---- the host OP of the row, as the OP gate sees it (isa A.8; ignored during the scrub, OP_REJ included) ---- *)
let op (v : P.view) = if live v && bv v "SCRUB.ACTIVE" = Some 0 then v.P.op else None
let typ (o : Model.op) = o.Model.typ land 7
let unit_ (o : Model.op) = (o.Model.addr land 0x3FF) lsr 8
let low (o : Model.op) = o.Model.addr land 0xFF
let data (o : Model.op) = o.Model.data land 0xFFFF

(* a control OP (type 2) to (unit, sub) *)
let ctrl v =
  match op v with
  | Some o when typ o = 2 && low o land 0xF0 = 0 && data o = 0 -> Some (unit_ o, low o land 0xF)
  | _ -> None

let start_ok v i = ctrl v = Some (i, 1) && halted_b v i
let step_ok v i = ctrl v = Some (i, 3) && halted_b v i
let stop_op v i = ctrl v = Some (i, 2)
let reset_op v i = i <= 2 && ctrl v = Some (i, 4)

(* ---- X1 (review docs/plans/w4-n-pred1-review/review.md, ruling 38): a per-core RESET OP of core i in cycle h
   discards core i's own activity of h except the DOUT load (isa 3.14.7: no retire, trap, insert or report of that
   cycle takes effect). The _x monitors are the monitors of core i with such a row left out; the raw monitors stay
   for the bins about the RESET row itself (RUN-023 to RUN-026, RUN-051, EVT-004, ...). ---- *)
let nx f v i = f v i && not (reset_op v i)
let issue_x = nx issue
let retire_x = nx retire
let stall_x = nx stall
let trap_x = nx trap
let exec_x = nx exec
let first_exec_x = nx first_exec
let word_x v i = if exec_x v i then cb v i "DOUT" else None

(* a pending "first execute cycle after a refetch" of core i (D-002): set by the refetch, kept through hold rows
   (an INIT hold, or the halt between), cleared by the core's next execute row, a per-core RESET or a chip reset.
   [first_after_refetch ()] gives a per-run tracker: call [test i] before [update v] in each row. *)
let first_after_refetch () =
  let pend = Array.make 3 false in
  let test i = pend.(i) in
  let update (v : P.view) =
    List.iter
      (fun i ->
         pend.(i) <-
           (if v.P.rst || reset_op v i then false else if refetch v i then true else if exec v i then false else pend.(i)))
      cores
  in
  (test, update)

let depth v = match bv v "PARAM" with Some p -> p land 0xF | None -> 8

(* host push into the TX FIFO of core i, accepted iff not full at the start of the cycle (isa 2.11) *)
let host_push v i =
  match op v with
  | Some o when typ o = 3 && unit_ o = i && i <= 2 && low o = 0 -> Some (match cb v i "TXF.COUNT" with Some n -> n < depth v | None -> false)
  | _ -> None

(* host pop of the RX FIFO of core i: Some accepted *)
let host_pop v i =
  match op v with
  | Some o when typ o = 4 && unit_ o = i && i <= 2 && low o = 0 && data o = 0 ->
    Some (match cb v i "RXF.COUNT" with Some n -> n > 0 | None -> false)
  | _ -> None

(* WREG (type 6): (unit, index, data) *)
let wreg v = match op v with Some o when typ o = 6 -> Some (unit_ o, low o, data o) | _ -> None

(* WCFG (type 1): (unit, address, data) as written; acceptance is the address's own rule *)
let wcfg v = match op v with Some o when typ o = 1 && low o land 0xC0 = 0 -> Some (unit_ o, low o, data o) | _ -> None

(* WEVT (type 5): (set, clear) *)
let wevt v = match op v with Some o when typ o = 5 && o.Model.addr land 0x3FF = 0 && data o <> 0 -> Some (data o land 0xFF, data o lsr 8) | _ -> None

(* WPROG (type 0) accepted: (core, pc, word) *)
let wprog_ok v =
  match op v with
  | Some o when typ o = 0 && unit_ o <= 2 && halted_b v (unit_ o) -> Some (unit_ o, low o, data o)
  | _ -> None

(* ---- configuration fields as held in the cycle (the before export; writes act from the next cycle) ---- *)
let cfg v i a = cb v i (sp "CFG.0x%02X" a)
let cfg_bit v i a k = match cfg v i a with Some x -> bit x k | None -> false
let autopull v i = cfg_bit v i 0 10
let autopush v i = cfg_bit v i 0 11
let nostall v i = cfg_bit v i 0 12
let halt_on_div v i = cfg_bit v i 0x15 0

(* ---- isa 5.2 rows and 5.7 predicates ---- *)
let cfgw_writable a = (a >= 0 && a <= 6) || (a >= 8 && a <= 14)

(* the row (1..34) of isa 5.2 whose pattern and predicate the word meets; None = no row (free space or a failed
   predicate of a used row) *)
let row_of w =
  let w = w land 0xFFFF in
  let hb = w lsr 8 and lo = w land 0xFF in
  let c = fld w 12 8 in
  let es_ok = bit w 4 || fld w 3 0 = 0 in
  match w lsr 14 with
  | 0 -> if c >= 5 then Some 1 else None
  | 1 ->
    if not (bit w 7) then begin
      let m = fld w 6 5 and o = fld w 3 0 in
      if m = 3 then Some 3
      else if (c = 3 && o land 1 = 0) || (c = 4 && o <> 0) || (c <> 3 && c <> 4 && o = 0) then Some 2
      else None
    end
    else (match fld w 6 5 with 0 -> if c >= 5 && es_ok then Some 4 else None | 1 -> Some 5 | _ -> if c >= 5 then Some 6 else None)
  | 2 -> if bit w 13 then Some 8 else Some 7
  | _ -> (
      match hb with
      | 0xC0 -> Some 9
      | 0xC1 -> Some 10
      | 0xC2 -> Some 11
      | 0xC3 -> if lo = 0 then Some 12 else None
      | 0xC4 -> if bit w 7 then Some 14 else if es_ok then Some 13 else None
      | 0xC5 -> if bit w 7 then Some 16 else if es_ok then Some 15 else None
      | 0xC6 -> if es_ok then Some 17 else None
      | 0xC7 -> if lo <> 0 then Some 18 else None
      | 0xC8 | 0xC9 | 0xCA ->
        let m = lo lsr 4 and x = lo land 0xF in
        if m <> 0 && x land lnot m = 0 then Some (19 + hb - 0xC8) else None
      | 0xCB -> Some 22
      | 0xCC -> if lo <> 0 then Some 23 else None
      | 0xCD -> if lo <> 0 then Some 24 else None
      | 0xCE -> if lo lsr 5 = 0 then Some 25 else None
      | 0xCF ->
        if lo lsr 6 <> 0 then None
        else
          let d = fld w 5 3 and s = fld w 2 0 in
          if d > 4 then None else if s <= 5 then Some 26 else Some 27
      | 0xD0 -> if bit w 7 then Some 29 else if cfgw_writable (lo land 0x3F) then Some 28 else None
      | 0xD1 ->
        if fld w 6 5 <> 0 then None
        else if bit w 7 && bit w 4 then Some 31
        else if lo land 0x1F <> 0 then Some 30
        else None
      | 0xD2 -> if fld w 7 4 = 0 then Some 32 else None
      | 0xD3 -> if fld w 7 4 = 0 then Some 33 else Some 34
      | _ -> None)

let used_rows = [ 1; 2; 4; 6; 7; 8; 9; 13; 15; 17; 18; 19; 20; 21; 23; 24; 25; 26; 28; 30; 32; 33 ]
let legal w = match row_of w with Some r -> List.mem r used_rows | None -> false

(* classes by row *)
let is_jmp w = row_of w = Some 1
let is_wait w = row_of w = Some 2
let is_inbc w = row_of w = Some 4
let is_assert w = row_of w = Some 6
let wait_m w = fld w 6 5            (* 00 wait, 01 TR timeout, 10 POLL *)
let cidx w = fld w 12 8
let cinv w = if bit w 13 then 1 else 0

(* a word that reads the condition multiplexer (isa 5.8 c): JMP, WAIT, INBC, ASSERT *)
let reads_cond w = is_jmp w || is_wait w || is_inbc w || is_assert w

(* ---- conditions (isa 5.4), as the instruction in this cycle reads them: registered sources from the before
   export, VIS of this cycle = after.VIS_PREV, VIS of the previous cycle = before.VIS_PREV ---- *)
let insel v i k = let* x = cfg v i 0x11 in Some ((x lsr (4 * k)) land 0xF)
let vis_now v = av v "VIS_PREV"
let vis_prev v = bv v "VIS_PREV"
let vin v i k = let* s = insel v i k in let* x = vis_now v in Some ((x lsr s) land 1)
let vin_prev v i k = let* s = insel v i k in let* x = vis_prev v in Some ((x lsr s) land 1)
let vp_a v i = Option.map (fun x -> x land 3) (cfg v i 0x13)
let vp_b v i = Option.map (fun x -> (x lsr 2) land 3) (cfg v i 0x13)

(* pair state of VP_A (D+) and VP_B (D-) in this cycle: 0 SE0, 1 J (D- high), 2 K (D+ high), 3 SE1 *)
let pair v i = let* a = vp_a v i in let* b = vp_b v i in let* x = vin v i a in let* y = vin v i b in Some ((x lsl 1) lor y)

let flagv v i n = Option.map (fun x -> x <> 0) (cb v i n)

let cond v i idx dlow =
  match idx with
  | 0 -> flagv v i "TICKP"
  | 1 -> Option.map (fun n -> n > 0) (cb v i "TXF.COUNT")
  | 2 -> Option.map (fun n -> n <> depth v) (cb v i "RXF.COUNT")
  | 3 ->
    let k = (dlow lsr 2) land 3 and l = (dlow lsr 1) land 1 in
    let* a = vin v i k in
    let* b = vin_prev v i k in
    Some (a = l && b <> l)
  | 4 ->
    List.fold_left
      (fun acc k ->
         let* r = acc in
         if bit dlow k then (let* a = vin v i k in let* b = vin_prev v i k in Some (r || a <> b)) else Some r)
      (Some false) [ 0; 1; 2; 3 ]
  | 5 -> Some true
  | 6 -> Option.map (( = ) 0) (cb v i "X")
  | 7 -> Option.map (( = ) 0) (cb v i "Y")
  | 8 -> let* x = cb v i "X" in let* y = cb v i "Y" in Some (x <> y)
  | 9 | 10 | 11 | 12 -> Option.map (( = ) 1) (vin v i (idx - 9))
  | 13 -> flagv v i "BITC"
  | 14 -> Option.map (( = ) 1) (pair v i)
  | 15 -> Option.map (( = ) 2) (pair v i)
  | 16 -> Option.map (( = ) 0) (pair v i)
  | 17 -> flagv v i "CRC_OK"
  | 18 -> flagv v i "STUFF_ERR"
  | 19 -> flagv v i "PKT_EOP"
  | 20 -> flagv v i "BARE_EOP"
  | 21 -> flagv v i "UNDERRUN"
  | 22 -> flagv v i "OVERRUN"
  | 23 -> flagv v i "TOUT"
  | k when k >= 24 && k <= 31 -> let* e = bv v "EVT" in Some (bit e (k - 24))
  | _ -> None

(* c of isa 5.8 for word w on core i: mux32(D[12:8]) XOR D[13] *)
let cval v i w = let* c = cond v i (cidx w) (w land 0xF) in Some (c <> bit w 13)

(* a taken jump in this execute cycle (the trap fetch's selT of isa 5.8): JMP with c true, or DJNZ with registered
   X <> 1 (X4 of the review) *)
let taken v i w = (is_jmp w && cval v i w = Some true) || (w lsr 8 = 0xC0 && cb v i "X" <> Some 1)

(* ---- the wrap (isa 3.3.2): next(p) = WS if p = WE else p+1 mod 256, WRAP as held in the cycle ---- *)
let wrap v i = Option.map (fun x -> (x land 0xFF, (x lsr 8) land 0xFF)) (cfg v i 0x10)
let next_pc (ws, we) p = if p = we then ws else (p + 1) land 0xFF
let n1 v i = let* w = wrap v i in let* p = cb v i "PC" in Some (next_pc w p)
let n2 v i = let* w = wrap v i in let* p = cb v i "PC" in Some (next_pc w (next_pc w p))

(* ---- divergence events of the row (outputs.events, latch priority order) ---- *)
let events (v : P.view) = if v.P.rst then [] else v.P.outputs.Model.events
let ev_of v i = List.filter (fun (e : Model.latch) -> e.Model.lcore = i) (events v)

(* ---- stimuli: one reset (rows 0-2), then counter c in row c + 3 (Builder) ---- *)
let row c = c + 3

(* the post-reset scrub: SCRUB_CYCLES (isa 3.13.3), model counters 0 .. 255 after every reset block *)
let scrub_cycles = 256

(* [stim ~len ~vs ~resets evs]: reset, then the loop indices c = 0 .. len-1, one row each, with V = vs c and the OP
   of evs at index c; before index c of [resets] a further chip reset block (3 rows: L, 1, 1) is inserted, so the
   row of index c is c + 3 + 3 * (resets at indices <= c), and the model counter restarts at 0 after each block. Two
   OPs at one index raise Invalid_argument (the batch check reports it as an error of the stimulus).
   Scrub guard (fix 5, ruling 79; fix 6, ruling 87 (d); README P.5): the model counter (Builder.counter of a row)
   restarts at 0 after every reset block, and its counters 0 .. scrub_cycles - 1 are the post-reset scrub, where an
   OP has no effect (isa 3.13.3). Scrub window 0 follows the first reset block, window k the k-th block of [resets].
   The opt-out ~ops_in_scrub:(windows, reason) names the windows in which the stimulus places host OPs on purpose and
   says why; its sources line is "ops-in-scrub (ruling 79): windows=<w>,...: <reason>" (windows ascending).
   Invalid_argument is raised for (1) an OP below scrub_cycles in a window the opt-out does not name (or with no
   opt-out), (2) an opt-out whose reason is empty or blank, or (fix 7, ruling 90) holds a line break, '\n' or '\r'
   anywhere (it goes into one sources line), (3) an opt-out with no window or a window twice, (4) an opt-out that
   names a window holding no such OP (vacuous). The five marked conditions below are edited by the guard plants of
   docs/plans/w4-n-pred7/job.sh (keep the markers). *)
let line_break s = String.contains s '\n' || String.contains s '\r'

let stim ?dout_preset ?(vs = fun _ -> 0) ?(resets = []) ?ops_in_scrub ~len (evs : (int * Model.op) list) =
  lazy
    (let cs = List.map fst evs in
     if List.length (uniq cs) <> List.length cs then invalid_arg "Pv.stim: two OPs at one counter";
     let named, why =
       match ops_in_scrub with
       | None -> ([], [])
       | Some (ws, r) ->
         if String.trim r = "" (* GUARD-EMPTY *) then
           invalid_arg "Pv.stim: ~ops_in_scrub with an empty reason (README P.5 rule 2, ruling 87 (d))";
         if line_break r (* GUARD-NEWLINE *) then
           invalid_arg "Pv.stim: ~ops_in_scrub with a line break in its reason (README P.5 rule 2, ruling 90)";
         if ws = [] then invalid_arg "Pv.stim: ~ops_in_scrub names no scrub window (README P.5 rule 3)";
         if List.length (uniq ws) <> List.length ws then invalid_arg "Pv.stim: ~ops_in_scrub names a scrub window twice (README P.5 rule 3)";
         (ws, [ sp "ops-in-scrub (ruling 79): windows=%s: %s" (String.concat "," (List.map string_of_int (uniq ws))) r ])
     in
     let b = B.create ?dout_preset ~sources:([ "W4-N batch-1 stimulus (tools/coverage/pred)" ] @ why) () in
     B.reset b;
     let win = ref 0 and used = ref [] in
     for c = 0 to len - 1 do
       if List.mem c resets then (B.reset b; incr win);
       match List.assoc_opt c evs with
       | Some o ->
         (match B.counter b with
          | Some k when k < scrub_cycles (* GUARD-LIMIT *) ->
            if not (List.mem !win named) (* GUARD-OPTOUT *) then
              invalid_arg
                (sp "Pv.stim: host OP at index %d is at model counter %d of scrub window %d, inside the post-reset scrub (counters 0-%d, isa 3.13.3: no effect); name window %d in ~ops_in_scrub with the reason (README P.5 rule 1, ruling 79)"
                   c k !win (scrub_cycles - 1) !win);
            used := !win :: !used
          | _ -> ());
         B.cycle ~v:(vs c) ~op:o b
       | None -> B.cycle ~v:(vs c) b
     done;
     List.iter
       (fun w ->
          if not (List.mem w !used) (* GUARD-VACUOUS *) then
            invalid_arg
              (sp "Pv.stim: ~ops_in_scrub names scrub window %d, which holds no host OP below counter %d: a vacuous opt-out (README P.5 rule 4, ruling 87 (d))" w scrub_cycles))
       named;
     B.to_stim b)

(* program words ws of core i from address pc0, one WPROG per counter from c0 *)
let prog i pc0 c0 ws = List.mapi (fun k w -> (c0 + k, B.wprog i ((pc0 + k) land 0xFF) w)) ws

let ex stim bin label want = { P.stim; bin; label; want }

(* the stated prediction of a plant (plan 定19), written before the run and checked by
   docs/plans/w4-n-pred1/plantdiff: on stimulus [pstim], case [pbin]/[plabel] has its first hit in row [right] with
   the right predicate and in row [planted] with the plant (None = never) *)
type predict = { pl : string; pstim : string; pbin : string; plabel : string; right : int option; planted : int option }

let pr pl pstim pbin plabel right planted = { pl; pstim; pbin; plabel; right; planted }

(* the position of x in l, or -1000 (never raises: these run at module initialisation) *)
let index x l =
  let rec go k = function [] -> -1000 | y :: r -> if y = x then k else go (k + 1) r in
  go 0 l
