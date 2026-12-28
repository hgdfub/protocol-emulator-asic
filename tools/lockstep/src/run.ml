(* The lockstep loop, the self-check and the report (README H.4-H.7). *)
open Modelrun_model

type config = {
  rtl : Rtl.t;
  mapping : Mapping.t;
  faults : Fault.t list;
  stop_at_first : bool;
  context : int;
  hooks : Cover.hook list;
  label : string;
  out : string -> unit;
}

type summary = {
  verdict : Cover.verdict;
  result : string;
  exit_code : int;
  compared : int;
  model_only : int;
  items_total : int;
  per_min : int;
  per_max : int;
  dout : int;
  mismatch_cycles : int;
  first_mismatch : (int * string list) option;
  selfcheck : string list;
  scope : string option;
}

let sp = Printf.sprintf

(* ------------------------------------------------------------------ the structural self-check *)

(* [scope]: the self-check of a scope run (README H.10 item 3): (a) item-unmapped and (b) node-unresolved only for the
   items the scope compares; everything else as in a full run *)
let selfcheck_scope ?(faults = []) (scope : Scope.t option) ~(rtl : Rtl.t) ~(mapping : Mapping.t) ~build =
  let in_scope i = match scope with None -> true | Some sc -> Scope.compared sc i in
  (* FIFO_DEPTH of a register-array row: the RTL side's build, i.e. [build] unless an rtl-build fault changes it (README
     H.5 6, amended after the scope step's run green1) *)
  let depth = (Fault.rtl_build faults build).Model.fifo_depth in
  let probs = ref [] in
  let add kind name fmt = Printf.ksprintf (fun d -> probs := sp "%s %s: %s" kind name d :: !probs) fmt in
  let items = Mapping.pre_items @ Mapping.post_items in
  let item_set = Hashtbl.create 512 in
  List.iter (fun i -> Hashtbl.replace item_set i ()) items;
  let count = Hashtbl.create 512 in
  List.iter (fun (i, _) -> Hashtbl.replace count i (1 + Option.value ~default:0 (Hashtbl.find_opt count i))) mapping.Mapping.rows;
  (* (a) *)
  List.iter
    (fun i ->
       match Hashtbl.find_opt count i with
       | None -> if in_scope i then add "item-unmapped" i "no mapping row (compared against no source)"
       | Some 1 -> ()
       | Some k -> add "item-duplicate" i "%d mapping rows" k)
    items;
  List.iter (fun (i, _) -> if not (Hashtbl.mem item_set i) then add "item-unknown" i "not an item of MAPPING.md sections 1-2") mapping.Mapping.rows;
  (* (b) *)
  List.iter
    (fun (i, src) ->
       if in_scope i then
         List.iter (fun n -> if not (rtl.Rtl.resolves n) then add "node-unresolved" i "%s does not resolve on the %s side" n rtl.Rtl.side)
           (Mapping.nodes_d ~depth src @ Mapping.derive_nodes ~left_out:(fun n -> not (in_scope n)) mapping src))
    mapping.Mapping.rows;
  (* W7-R4M: derive rows (MAPPING.md section 3 and 5) *)
  List.iter
    (fun (i, src) ->
       if in_scope i then List.iter (fun d -> add "derive-term" i "%s" d) (Mapping.derive_problems ~left_out:(fun n -> not (in_scope n)) mapping i src))
    mapping.Mapping.rows;
  let inp = mapping.Mapping.inputs in
  let need what = function
    | None -> add "input-unresolved" what "no input binding in the mapping"
    | Some n -> if not (List.mem n rtl.Rtl.input_ports) then add "input-unresolved" what "input port %s does not exist on the %s side" n rtl.Rtl.side
  in
  need "rst_sync_n" inp.Mapping.rst_sync_n;
  need "M" inp.Mapping.m;
  (match inp.Mapping.op with
   | None -> add "input-unresolved" "OP" "no input binding in the mapping"
   | Some (v, t, a, d) -> List.iter (fun n -> need "OP" (Some n)) [ v; t; a; d ]);
  List.iter (fun n -> need "const0" (Some n)) inp.Mapping.zeros;
  (* (c) *)
  List.iter
    (fun (i, src) -> if src = Mapping.Const0 && not (Mapping.const0_allowed build i) then add "const0-not-allowed" i "not on the closed list of MAPPING.md section 4 for build %s" (Stim.build_to_string build))
    mapping.Mapping.rows;
  (* (d) *)
  let named = Hashtbl.create 512 in
  List.iter (fun (_, src) -> List.iter (fun n -> Hashtbl.replace named n ()) (Mapping.nodes_d ~depth src)) mapping.Mapping.rows;
  let internal = List.map fst mapping.Mapping.internal in
  List.iter
    (fun r -> if not (Hashtbl.mem named r || List.mem r internal) then add "register-unmapped" r "an RTL register or memory named by no mapping row and not internal")
    rtl.Rtl.registers;
  List.iter (fun n -> if not (List.mem n rtl.Rtl.registers) then add "internal-unknown" n "no such register or memory on the %s side" rtl.Rtl.side) internal;
  List.rev !probs

let selfcheck ~rtl ~mapping ~build = selfcheck_scope None ~rtl ~mapping ~build

(* README H.6 "Refused faults" (W4 checker fixes, main-session rulings 18 and 19): the message of the first fault of
   [faults], in order, that is refused against the RTL side [rtl] (as Run.run gets it: wrapped by the faults) and the
   comparator's mapping [mapping], or None. Run.run and lockstep.exe selfcheck call it before the self-check. *)
let refusal ~(rtl : Rtl.t) ~(mapping : Mapping.t) faults =
  (* the registers an extra-reg fault adds read 0 whatever a read fault says *)
  let extras = List.filter_map (function Fault.Extra_reg n -> Some n | _ -> None) faults in
  (* the register-array storage MEM_<k> of a fifo row, as the mapping writes it (README H.6 (ii)) *)
  let fifo_pattern n =
    List.exists (fun (_, s) -> match s with Mapping.Fifo (m, _) -> m = n && Mapping.reg_array m <> None | _ -> false) mapping.Mapping.rows
  in
  let has n = (rtl.Rtl.resolves n && not (List.mem n extras)) || fifo_pattern n in
  List.find_map
    (fun f ->
       match f with
       | Fault.Rtl_build _ when rtl.Rtl.side = "cyclesim" || rtl.Rtl.side = "verilator" ->
         Some (sp "fault %s: rtl-build is for --rtl model only (README H.6); the %s side is not rebuilt" (Fault.to_string f) rtl.Rtl.side)
       | Fault.Flip (n, _, _) | Fault.Add (n, _, _) | Fault.Set (n, _, _) when not (has n) ->
         Some (sp "fault %s: %s is not a node of the %s side; it would never act (README H.6)" (Fault.to_string f) n rtl.Rtl.side)
       | _ -> None)
    faults

let selfcheck_line ~(rtl : Rtl.t) ~(mapping : Mapping.t) probs =
  if probs = [] then
    sp "SELFCHECK PASS (%d items, %d RTL registers and memories, %d const0) rtl=%s"
      (List.length mapping.Mapping.rows) (List.length rtl.Rtl.registers)
      (List.length (List.filter (fun (_, s) -> s = Mapping.Const0) mapping.Mapping.rows)) rtl.Rtl.side
  else sp "SELFCHECK FAIL %d problems" (List.length probs)

(* ------------------------------------------------------------------ values *)

let hex x = if x < 0 then sp "-0x%X" (-x) else sp "0x%X" x
let b2i b = if b then 1 else 0

(* the model's value of a pre item in one cycle; None = don't care (isa 3.3.3) *)
let model_pre (o : Model.outputs) item =
  match String.split_on_char '.' item with
  | [ "pad"; "uo_out" ] -> Some (o.Model.uo_out land 0x7F)
  | [ "pad"; "uio_out" ] -> Some o.Model.uio_out
  | [ "pad"; "uio_oe" ] -> Some o.Model.uio_oe
  | [ "pc"; n ] -> Some o.Model.pcs.(int_of_string n)
  | [ "port"; n; f ] -> (
      let p = o.Model.ports.(int_of_string n) in
      match f with
      | "MEN" -> Some (b2i p.Model.men)
      | "WEN" -> Some (b2i p.Model.wen)
      | "REN" -> Some (b2i p.Model.ren)
      | "ADDR" -> p.Model.paddr
      | "DIN" -> if p.Model.wen then Some p.Model.din else None
      | _ -> None)
  | [ "mon"; n; f ] -> (
      let m = o.Model.mons.(int_of_string n) in
      match f with
      | "refetch" -> Some (b2i m.Model.refetch)
      | "issue" -> Some (b2i m.Model.issue)
      | "stall" -> Some (b2i m.Model.stall)
      | "retire" -> Some (b2i m.Model.retire)
      | "trap" -> Some (b2i m.Model.trap)
      | "hold" -> Some (b2i m.Model.hold)
      | "halted" -> Some (b2i m.Model.halted_c)
      | _ -> None)
  | _ -> None

type mm = { item : string; model : int; rtl : int option; source : string }

(* the RTL value of a scalar item through its row ([read] = read_pre or read_post) and the model's value to compare
   it with; Error text when the row cannot be applied *)
let rec rtl_scalar ?mapping ?(left_out = fun _ -> false) (rtl : Rtl.t) read src ~item ~ex ~model =
  match src with
  | Mapping.Node n -> (read n, model)
  | Mapping.Signed n -> (
      match read n, rtl.Rtl.width n with
      | Some x, Some w -> (Some (Compare.sext ~width:w x), Compare.model_logical item model)
      | Some x, None -> (Some x, Compare.model_logical item model)
      | None, _ -> (None, Compare.model_logical item model))
  | Mapping.Cpl (n, init) -> (Option.map (fun x -> x lxor init) (read n), model)
  | Mapping.Acc_as_r n -> (
      let core = Char.code item.[4] - Char.code '0' in
      match Compare.expected_r ex ~core with
      | Some r -> (read n, r)
      | None -> (None, model))
  | Mapping.Fifo _ -> (None, model)
  | Mapping.Const0 -> (Some 0, model)
  (* W7-R4M (MAPPING.md section 3, derive): every term's item read through its own row with the same [read] (before the
     edge for a pre item); a term whose item a scope run leaves out ([left_out], README H.10) is not read and counts as
     0; None when a term cannot be read (the self-check reports the row, problem derive-term) *)
  | Mapping.Derive terms ->
    let term (n, v) =
      if left_out n then Some (v = 0)
      else
      match Option.bind mapping (fun m -> Mapping.find m n) with
      | Some ((Mapping.Node _ | Mapping.Signed _ | Mapping.Cpl _ | Mapping.Const0) as s) ->
        Option.map (fun x -> x = v) (fst (rtl_scalar ?mapping ~left_out rtl read s ~item:n ~ex ~model:0))
      | _ -> None
    in
    let vs = List.map term terms in
    ((if terms <> [] && List.for_all Option.is_some vs then Some (if List.for_all (fun x -> x = Some true) vs then 1 else 0) else None), model)

(* ------------------------------------------------------------------ the run *)

exception Stop of Cover.verdict

let run ?scope (cfg : config) (t : Stim.t) =
  let out = cfg.out in
  let rtl = cfg.rtl and mapping = cfg.mapping in
  let build = t.Stim.build in
  let n = Array.length t.Stim.rows in
  out
    (sp "LOCKSTEP %s build=%s rows=%d faults=%s%s%s" cfg.label (Stim.build_to_string build) n
       (if cfg.faults = [] then "none" else String.concat "," (List.map Fault.to_string cfg.faults))
       (* README H.7 (W4 checker fixes 2, ruling 38): only with a dout_preset line *)
       (match t.Stim.dout_preset with Some d -> sp " dout_preset=%04X" d | None -> "")
       (match scope with
        | Some sc -> sp " scope=%s left_out=%d left_out_names=%s" sc.Scope.name (List.length sc.Scope.left_out) (String.concat "," sc.Scope.left_out)
        | None -> ""));
  List.iter (fun s -> out ("LOCKSTEP source " ^ s)) t.Stim.sources;
  match refusal ~rtl ~mapping cfg.faults with
  | Some why ->
    (* README H.6 "Refused faults", H.7: not run; no self-check, no hook *)
    out
      (sp "COUNTS compared_cycles=0 model_only_cycles=0 items_total=0 items_per_cycle_min=0 items_per_cycle_max=0 dout_compares=0 mismatch_cycles=0%s"
         (match scope with
          | Some sc -> sp " scope=%s left_out_items=%d left_out_compares=0" sc.Scope.name (List.length sc.Scope.left_out)
          | None -> ""));
    let rp = match scope with Some sc -> sp "RESULT scope=%s " sc.Scope.name | None -> "RESULT " in
    let result = rp ^ "ERROR: " ^ why in
    out result;
    { verdict = Cover.Error why; result; exit_code = 2; compared = 0; model_only = 0; items_total = 0; per_min = 0; per_max = 0; dout = 0;
      mismatch_cycles = 0; first_mismatch = None; selfcheck = []; scope = Option.map (fun sc -> sc.Scope.name) scope }
  | None ->
  let probs = selfcheck_scope ~faults:cfg.faults scope ~rtl ~mapping ~build in
  List.iter (fun p -> out ("SELFCHECK problem " ^ p)) probs;
  out (selfcheck_line ~rtl ~mapping probs);
  let s = Model.create ~build () in
  let reset_export =
    let r = Model.create ~build () in
    ignore (Model.step r ~rst:true ());
    Model.export r
  in
  let window = Array.make 3 true in
  let compared = ref 0 and model_only = ref 0 and items_total = ref 0 and per_min = ref max_int and per_max = ref 0 in
  let dout = ref 0 and mismatch_cycles = ref 0 and first = ref None and first_cycle = ref "-" in
  let model_only_from = ref None (* (row, cycle text, message) of the first model-only row *) in
  let in_model_only = ref false in
  (* the host-error row of the current reset block, (row, cycle text): a compared row (H.5 4), named by the MODEL-ONLY
     line of the model-only rows after it (README H.7; W4 checker fixes 2, ruling 37) *)
  let herr_row = ref None in
  let ctx = Queue.create () in
  let src_text item = match Mapping.find mapping item with Some s -> Mapping.row_to_string (item, s) | None -> "none" in
  (* a scope run (README H.10) neither reads nor compares the items its scope leaves out *)
  let in_scope i = match scope with None -> true | Some sc -> Scope.compared sc i in
  let pre_srcs = List.filter_map (fun i -> if in_scope i then Some (i, Mapping.find mapping i) else None) Mapping.pre_items in
  let post_srcs = List.filter_map (fun i -> if in_scope i then Some (i, Mapping.find mapping i) else None) Mapping.post_items in
  let lo_pre = List.filter (fun i -> not (in_scope i)) Mapping.pre_items and lo_post = List.filter (fun i -> not (in_scope i)) Mapping.post_items in
  let left_out_compares = ref 0 in
  (* coverage hooks are not run in a scope run (README H.10 item 5) *)
  let hooks = if scope = None then cfg.hooks else [] in
  (* never fired (README H.6; W4-C scope step, ruling 13): the model-* faults that name an export item, whether the
     item was in the export each of them received in some row of its range *)
  let nf_item = function
    | Fault.Model_x (i, r) | Fault.Model_set (i, _, r) | Fault.Model_drop (i, r) | Fault.Model_rename (i, _, r) | Fault.Model_dup (i, _, r) -> Some (i, r)
    | _ -> None
  in
  let covers (r : Fault.rows) k = k >= r.Fault.lo && match r.Fault.hi with None -> true | Some h -> k <= h in
  let nf_last (r : Fault.rows) = match r.Fault.hi with Some h -> min h (n - 1) | None -> n - 1 in
  let fired = Array.make (List.length cfg.faults) false in
  let cyc_text = function Some c -> string_of_int c | None -> "rst" in
  let depth = build.Model.fifo_depth in
  (* the modulus of a register-array FIFO row: FIFO_DEPTH of the RTL side's build (README H.5 6) *)
  let rtl_depth = (Fault.rtl_build cfg.faults build).Model.fifo_depth in
  let verdict =
    try
      if scope <> None && cfg.hooks <> [] then raise (Stop (Cover.Error "coverage hooks are not run in a scope run (H.10)"));
      (* a fault whose rows lie beyond the stimulus never fires: a harness error, not a silent green *)
      List.iter
        (fun f ->
           let lo =
             match f with
             | Fault.Flip (_, _, r) | Fault.Add (_, _, r) | Fault.Set (_, _, r) | Fault.Model_invalid r | Fault.Model_x (_, r)
             | Fault.Model_set (_, _, r) | Fault.Model_drop (_, r) | Fault.Model_add (_, _, r) | Fault.Model_rename (_, _, r)
             | Fault.Model_dup (_, _, r) -> Some r.Fault.lo
             | Fault.Drop_op k | Fault.V_flip (_, k) -> Some k
             | _ -> None
           in
           match lo with
           | Some lo when lo >= n -> raise (Stop (Cover.Error (sp "fault %s: row %d is beyond the stimulus (%d rows); it would never fire" (Fault.to_string f) lo n)))
           | _ -> ())
        cfg.faults;
      for k = 0 to n - 1 do
        let r = t.Stim.rows.(k) in
        let is_reset = r.Stim.rst <> Stim.Run in
        if is_reset then begin
          Array.fill window 0 3 true;
          in_model_only := false
        end;
        if is_reset then herr_row := None;
        let cycle = if is_reset then None else Some s.Model.counter in
        let before = if hooks = [] then lazy [] else Lazy.from_val (Model.export s) in
        let m = r.Stim.v land lnot (s.Model.rbe2 lsl 5) land 0x1FFF in
        rtl.Rtl.apply ~row:k ~rst:r.Stim.rst ~first:(Stim.first_of_block t k) ~m ~op:r.Stim.op;
        let o = Model.step s ~rst:is_reset ~v:r.Stim.v ?op:r.Stim.op () in
        (* the DOUT window of a core closes with the row in which the core refetched: the export after that row is
           state c+1 (u08 section 0 rule 1), i.e. DOUT of the cycle after the refetch, which is determined (isa
           L244-246), so it is checked outside the window. W4-C fix 2026-11-19 (calibration X5/X7): the window used
           to close only after this row's X check, so one X per core per chip reset passed. *)
        if not is_reset then Array.iteri (fun c (mo : Model.mon) -> if mo.Model.refetch then window.(c) <- false) o.Model.mons;
        let ex_raw = Model.export s in
        let ex, _ =
          List.fold_left
            (fun (ex, j) f ->
               (match nf_item f with Some (i, r) when covers r k && List.mem_assoc i ex -> fired.(j) <- true | _ -> ());
               (Fault.model_export [ f ] ~row:k ex, j + 1))
            (ex_raw, 0) cfg.faults
        in
        let valid = o.Model.valid && not (Fault.model_invalid cfg.faults k) in
        if (not valid) && not !in_model_only then begin
          in_model_only := true;
          if !model_only_from = None then
            model_only_from :=
              Some
                ( k,
                  cyc_text cycle,
                  (if not o.Model.valid then
                     (match s.Model.stopped with Some m -> m | None -> String.concat "; " o.Model.warn)
                   else "model outputs treated as invalid (fault model-invalid)")
                  ^ (match !herr_row with
                     | Some (h, hc) -> sp " (host error in row %d, cycle %s: pre items compared, export X)" h hc
                     | None -> "") )
        end;
        let compare_row = not !in_model_only in
        (* the row whose step stopped the model (host error): its outputs are valid, its export is X *)
        let post_skip = valid && s.Model.stopped <> None in
        (* README H.7 (W4 checker fixes 2, ruling 37): this row is compared, so it is never K of the MODEL-ONLY line
           (until then it was); the first model-only row after it names it *)
        if post_skip && compare_row && !herr_row = None then herr_row := Some (k, cyc_text cycle);
        (* pre items: read before the edge *)
        let pre_vals =
          List.map
            (fun (item, src) ->
               match src with
               | None -> (item, None, None)
               | Some src ->
                 let read nd = rtl.Rtl.read_pre nd in
                 let model = model_pre o item in
                 (match model with
                  | None -> (item, None, None)
                  | Some mv ->
                    let rv, mv' = rtl_scalar ~mapping ~left_out:(fun n -> not (in_scope n)) rtl read src ~item ~ex:[] ~model:mv in
                    (item, Some mv', Some rv)))
            pre_srcs
        in
        let pre_missing = List.filter_map (fun (i, src) -> if src = None && model_pre o i <> None then Some i else None) pre_srcs in
        rtl.Rtl.edge ();
        let mms = ref [] and fields = ref 0 in
        let mism item model rtlv = mms := { item; model; rtl = rtlv; source = src_text item } :: !mms in
        let row_error = ref None and row_invalid = ref None in
        if compare_row then begin
          (* rule checks on the model side *)
          if not post_skip then begin
          if is_reset && ex_raw <> reset_export then begin
            let d = List.find_opt (fun (nm, f) -> List.assoc_opt nm reset_export <> Some f) ex_raw in
            row_error := Some (sp "row %d: the model's state after a reset step differs from a fresh reset state (%s; README H.4)" k
                                 (match d with Some (nm, _) -> nm | None -> "names"))
          end;
          (match Names.check_export ex with
           | [] -> ()
           | p :: _ as ps -> if !row_error = None then row_error := Some (sp "row %d: export list (rule 9): %s%s" k p (if List.length ps > 1 then sp " (+%d more)" (List.length ps - 1) else "")));
          (match Compare.x_problems ex ~window with
           | [] -> ()
           | p :: _ -> if !row_error = None then row_error := Some (sp "row %d: %s" k p));
          (match Compare.d3_violation ex with Some why -> row_invalid := Some (sp "row %d: %s" k why) | None -> ());
          end;
          (* pre items *)
          List.iter
            (fun (item, mv, rv) ->
               match mv, rv with
               | Some mv, Some rv ->
                 incr fields;
                 if rv <> Some mv then mism item mv rv
               | _ -> ())
            pre_vals;
          List.iter (fun item -> match model_pre o item with Some mv -> incr fields; mism item mv None | None -> ()) pre_missing;
          (* post items; not in the row whose step stopped the model (host error: its export is X, isa L247-257) *)
          if not post_skip then begin
          let ex_tbl = Hashtbl.create 512 in
          List.iter (fun (nm, f) -> if not (Hashtbl.mem ex_tbl nm) then Hashtbl.replace ex_tbl nm f) ex;
          let value item = match Hashtbl.find_opt ex_tbl item with Some (Model.V x) -> Some x | _ -> None in
          List.iter
            (fun (item, src) ->
               if String.length item > 4 && (String.ends_with ~suffix:".TXF" item || String.ends_with ~suffix:".RXF" item) then begin
                 let count = Option.value ~default:0 (value (item ^ ".COUNT")) in
                 for e = 0 to count - 1 do
                   let ename = sp "%s.%d" item e in
                   match value ename with
                   | None -> ()
                   | Some mv ->
                     incr fields;
                     let rv =
                       match src with
                       | Some (Mapping.Fifo (mem, rd)) -> (
                           match rtl.Rtl.read_post rd with
                           | Some rdv ->
                             (* register-array form (MAPPING.md section 3): modulus FIFO_DEPTH; memory: its size if reported *)
                             let size = if Mapping.reg_array mem <> None then rtl_depth else Option.value ~default:depth (rtl.Rtl.mem_size mem) in
                             let size = if size > 0 then size else depth in
                             rtl.Rtl.read_mem mem (((rdv + e) mod size + size) mod size)
                           | None -> None)
                       | _ -> None
                     in
                     if rv <> Some mv then mms := { item = ename; model = mv; rtl = rv; source = src_text item } :: !mms
                 done
               end
               else
                 match Hashtbl.find_opt ex_tbl item with
                 | Some (Model.V mv) -> (
                     if Compare.dout_core item <> None then incr dout;
                     incr fields;
                     match src with
                     | None -> mism item mv None
                     | Some src ->
                       let rv, mv' = rtl_scalar ~mapping ~left_out:(fun n -> not (in_scope n)) rtl rtl.Rtl.read_post src ~item ~ex ~model:mv in
                       if rv <> Some mv' then mism item mv' rv)
                 | _ -> ())
            post_srcs
          end
        end;
        (* the item comparisons a full run would have made in this row and the scope run left out (COUNTS) *)
        let lo_fields = ref 0 in
        if scope <> None && compare_row then begin
          List.iter (fun i -> if model_pre o i <> None then incr lo_fields) lo_pre;
          if not post_skip then begin
            let h = Hashtbl.create 512 in
            List.iter (fun (nm, f) -> if not (Hashtbl.mem h nm) then Hashtbl.replace h nm f) ex;
            List.iter (fun i -> match Hashtbl.find_opt h i with Some (Model.V _) -> incr lo_fields | _ -> ()) lo_post
          end
        end;
        (* never fired (README H.6, ruling 13): checked at the last row H of a fault's range inside the stimulus, after
           this row's other checks (an ERROR or INVALID of this row wins); row H is then the stop row *)
        if !row_error = None && !row_invalid = None then begin
          let never =
            List.concat (List.mapi (fun j f -> match nf_item f with Some (i, r) when nf_last r = k && not fired.(j) -> [ (f, i, r) ] | _ -> []) cfg.faults)
          in
          match never with
          | [] -> ()
          | (f, i, r) :: more ->
            row_error :=
              Some
                (sp "row %d: fault %s never fired: %s is not in the export list (rule 9) the fault sees in any of its rows %d-%d%s" k (Fault.to_string f) i
                   r.Fault.lo k (if more = [] then "" else sp " (+%d more)" (List.length more)))
        end;
        let mms = List.rev !mms in
        (* context ring *)
        Queue.push (k, r, m, o.Model.warn) ctx;
        while Queue.length ctx > max cfg.context 1 do ignore (Queue.pop ctx) done;
        if compare_row && !row_error = None && !row_invalid = None then begin
          incr compared;
          items_total := !items_total + !fields;
          per_min := min !per_min !fields;
          per_max := max !per_max !fields;
          left_out_compares := !left_out_compares + !lo_fields
        end
        else if not compare_row then incr model_only;
        (* the row that ends the run with ERROR or INVALID (a rule check above) is not a compared row: its
           differences are printed as a STOP-ROW block (DIFF lines) for information, not as a FIRST-MISMATCH block,
           and are not counted as mismatches (README H.7; W4-C fix 2026-11-19, calibration section 8) *)
        let stop_kind = match !row_error, !row_invalid with Some _, _ -> Some "ERROR" | None, Some _ -> Some "INVALID" | None, None -> None in
        let block_head =
          if mms = [] || not compare_row then None
          else
            match stop_kind with
            | Some v ->
              Some
                ( sp "STOP-ROW row=%d cycle=%s verdict=%s items=%d: the run ends in this row; its differences are listed for information and are not judged as mismatches"
                    k (cyc_text cycle) v (List.length mms),
                  "DIFF" )
            | None when !first = None ->
              first := Some (k, List.map (fun x -> x.item) mms);
              first_cycle := cyc_text cycle;
              Some (sp "FIRST-MISMATCH row=%d cycle=%s items=%d" k (cyc_text cycle) (List.length mms), "MISMATCH")
            | None -> None
        in
        (match block_head with
         | None -> ()
         | Some (head, tag) ->
          out head;
          List.iter
            (fun x ->
               out
                 (sp "  %s row=%d cycle=%s item=%s model=%s rtl=%s rtl-source=%s" tag k (cyc_text cycle) x.item (hex x.model)
                    (match x.rtl with Some v -> hex v | None -> "none") x.source))
            mms;
          let rp nd = match rtl.Rtl.read_pre nd with Some v -> hex v | None -> "-" in
          out
            (sp "  PADS model uo_out=%s uio_out=%s uio_oe=%s | rtl uo_out=%s uio_out=%s uio_oe=%s" (hex (o.Model.uo_out land 0x7F))
               (hex o.Model.uio_out) (hex o.Model.uio_oe) (rp "uo_out_lo") (rp "uio_out") (rp "uio_oe"));
          for c = 0 to 2 do
            let dv = match List.assoc_opt (sp "core%d.DOUT" c) ex with Some (Model.V d) -> Some d | _ -> None in
            let mo = o.Model.mons.(c) in
            out
              (sp "  CORE %d pc model=%s rtl=%s DOUT=%s instr=%s mon model refetch=%d issue=%d stall=%d retire=%d trap=%d hold=%d halted=%d" c
                 (hex o.Model.pcs.(c)) (rp (sp "core%d_pc" c))
                 (match dv with Some d -> hex d | None -> "X")
                 (match dv with Some d -> (try Decode.class_name (Decode.decode d) with _ -> "?") | None -> "-")
                 (b2i mo.Model.refetch) (b2i mo.Model.issue) (b2i mo.Model.stall) (b2i mo.Model.retire) (b2i mo.Model.trap)
                 (b2i mo.Model.hold) (b2i mo.Model.halted_c))
          done;
          Queue.iter
            (fun (kk, (rr : Stim.row), mm, warn) ->
               out
                 (sp "  CONTEXT row=%d R=%s V=%04X M=%04X OP=%s%s" kk (Stim.rst_to_string rr.Stim.rst) rr.Stim.v mm (Stim.op_to_string rr.Stim.op)
                    (if warn = [] then "" else " warn=" ^ String.concat " | " warn)))
            ctx);
        if mms <> [] && compare_row && stop_kind = None then incr mismatch_cycles;
        (* hooks *)
        let info =
          { Cover.row = k; cycle; rst = r.Stim.rst; v = r.Stim.v; m; op = r.Stim.op; before; after = Lazy.from_val ex_raw; outputs = o;
            compared = compare_row && !row_error = None && !row_invalid = None; valid;
            (* README H.8.1 (W4-N hook writer): a mismatch row as mismatch_cycles counts it; the model stopped after the step *)
            mismatched = mms <> [] && compare_row && stop_kind = None; stopped = s.Model.stopped <> None }
        in
        List.iter
          (fun (h : Cover.hook) ->
             try h.Cover.on_row info with e -> raise (Stop (Cover.Error (sp "row %d: hook %s raised %s" k h.Cover.name (Printexc.to_string e)))))
          hooks;
        (match !row_error, !row_invalid with
         | Some e, _ -> raise (Stop (Cover.Error e))
         | None, Some i -> raise (Stop (Cover.Invalid i))
         | None, None -> ());
        if cfg.stop_at_first && !first <> None then raise Exit
      done;
      None
    with
    | Stop v -> Some v
    | Exit -> None
  in
  let fields_text = if !compared = 0 then "0" else if !per_min = !per_max then string_of_int !per_min else sp "%d..%d" !per_min !per_max in
  out
    (sp "COUNTS compared_cycles=%d model_only_cycles=%d items_total=%d items_per_cycle_min=%d items_per_cycle_max=%d dout_compares=%d mismatch_cycles=%d%s"
       !compared !model_only !items_total (if !compared = 0 then 0 else !per_min) !per_max !dout !mismatch_cycles
       (match scope with
        | Some sc -> sp " scope=%s left_out_items=%d left_out_compares=%d" sc.Scope.name (List.length sc.Scope.left_out) !left_out_compares
        | None -> ""));
  let verdict =
    match verdict with
    | Some (Cover.Error e) -> Cover.Error e
    | _ when probs <> [] -> Cover.Error (sp "self-check failed (%d problems: %s)" (List.length probs) (List.hd probs))
    | Some v -> v
    | None ->
      if !compared = 0 then Cover.Invalid "0 compared rows (rule 12)"
      else if !mismatch_cycles > 0 then Cover.Mismatch
      else if !model_only > 0 then Cover.Model_only
      else Cover.Pass
  in
  (* a scope run prints every RESULT line with "scope=<name> " after "RESULT ", has its own pass line and exit 5, and
     never prints the RESULT text of a full run (README H.10) *)
  let rp = match scope with Some sc -> sp "RESULT scope=%s " sc.Scope.name | None -> "RESULT " in
  let result, code =
    match verdict with
    | Cover.Pass -> (
        match scope with
        | None -> (sp "RESULT 0 mismatches (%d cycles, %s fields per cycle, %d DOUT compares)" !compared fields_text !dout, 0)
        | Some sc ->
          ( sp "%s0 mismatches in the compared subset (%d cycles, %s fields per cycle, %d DOUT compares; %d items left out; not a full V2 result)" rp
              !compared fields_text !dout (List.length sc.Scope.left_out),
            5 ))
    | Cover.Mismatch ->
      let k = match !first with Some (k, _) -> k | None -> -1 in
      (sp "%sMISMATCH (first at row %d, cycle %s; %d mismatching cycles of %d compared)" rp k !first_cycle !mismatch_cycles !compared, 1)
    | Cover.Error e -> (rp ^ "ERROR: " ^ e, 2)
    | Cover.Invalid e -> (rp ^ "INVALID: " ^ e, 3)
    | Cover.Model_only ->
      let k, c, msg = match !model_only_from with Some x -> x | None -> (-1, "-", "") in
      (sp "%sMODEL-ONLY from cycle %s (row %d): %s; %d cycles compared, %d model-only" rp c k msg !compared !model_only, 4)
  in
  (* on_end: an exception raised by a hook is RESULT ERROR (README H.8) *)
  let hook_err =
    List.find_map
      (fun (h : Cover.hook) -> match h.Cover.on_end verdict with () -> None | exception e -> Some (sp "hook %s raised %s at the end" h.Cover.name (Printexc.to_string e)))
      hooks
  in
  let verdict, result, code = match hook_err with Some e -> (Cover.Error e, rp ^ "ERROR: " ^ e, 2) | None -> (verdict, result, code) in
  out result;
  { verdict; result; exit_code = code; compared = !compared; model_only = !model_only; items_total = !items_total;
    per_min = (if !compared = 0 then 0 else !per_min); per_max = !per_max; dout = !dout; mismatch_cycles = !mismatch_cycles;
    first_mismatch = !first; selfcheck = probs; scope = Option.map (fun sc -> sc.Scope.name) scope }
