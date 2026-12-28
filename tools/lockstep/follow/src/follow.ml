(* tools/lockstep/follow/follow.ml: the top-level observe-and-follow lockstep (docs/plans/w4-h-v2/README.md sections
   2-8; role 乙, 2026-11-21). Two passes over the same build (Obs_chip ~observe:true, Fside, same power-up seed): the
   observe pass derives the lockstep rows (R, V, OP) from the chip; the follow pass runs Lockstep.Run.run (unchanged)
   on those rows against a second Cyclesim driven by the same pads, with a guard that the chip shows in every row
   exactly the V, OP and reset the model is stepped with. *)
open Modelrun_model
module L = Lockstep

let sp = Printf.sprintf

type obs_row = { rst_n : int; rst_sync_n : int; v : int; op : Model.op option; miso : int }

let variants = Obs_chip.variants
let build ~host_variant = Obs_chip.circuit ~host_variant ~observe:true ()

let read_op s =
  if Fside.out_before s "obs_op_valid" = 1 then
    Some
      { Model.typ = Fside.out_before s "obs_op_type"; addr = Fside.out_before s "obs_op_addr"; data = Fside.out_before s "obs_op_data" }
  else None

let falls (p : Pads.t) k = p.Pads.rst_n.(k) = 0 && (k = 0 || p.Pads.rst_n.(k - 1) = 1)

(* Asynchronous reset in Cyclesim (README section 4, amendment 2): Cyclesim applies an asynchronous reset only through
   Cyclesim.reset. Before the first row of a reset block (rst_n falls) it is applied as in the boundary runs (H.4); in
   addition after the clock edge of EVERY row with rst_n = 0, because the reset synchroniser's flops have only the
   asynchronous reset on rst_n (no synchronous clear): in silicon rst_n held low keeps them, and every R+C flip-flop,
   at the reset value across the edge. Without it, rst_sync_n rose in the first row with rst_n = 1 (run a1: "the reset
   block ends after 0 R = 1 rows"). *)

let observe ?(seed = 1) ?(host_variant = "good") (p : Pads.t) =
  let s = Fside.create ~seed (build ~host_variant) in
  Array.init (Pads.length p) (fun k ->
      if falls p k then Fside.reset s;
      let rst_n = p.Pads.rst_n.(k) in
      Fside.set_pads s ~rst_n ~ui:p.Pads.ui.(k) ~uio:p.Pads.uio.(k);
      Fside.settle s;
      let r =
        { rst_n; rst_sync_n = Fside.out_before s "obs_rst_sync_n"; v = Fside.out_before s "obs_v"; op = read_op s;
          miso = (Fside.out_before s "uo_out" lsr 7) land 1 }
      in
      Fside.edge s;
      if rst_n = 0 then Fside.reset s;
      r)

let derive (p : Pads.t) (o : obs_row array) =
  let rows =
    Array.map
      (fun r ->
         { L.Stim.rst = (if r.rst_n = 0 then L.Stim.Low else if r.rst_sync_n = 0 then L.Stim.Sync else L.Stim.Run); v = r.v; op = r.op })
      o
  in
  let t =
    { L.Stim.sources = p.Pads.sources @ [ "derived by the follow observe pass (docs/plans/w4-h-v2/README.md section 4)" ];
      period = p.Pads.period; build = L.Stim.w4w5_build; rows; dout_preset = None }
  in
  L.Stim.check t;
  t

type obs_fault = Op_late | Op_drop of int | V_sync1

let obs_fault_of_string s =
  match s with
  | "op-late" -> Op_late
  | "v-sync1" -> V_sync1
  | _ ->
    let pre = "op-drop:" in
    let n = String.length pre in
    if String.length s > n && String.sub s 0 n = pre then
      match int_of_string_opt (String.sub s n (String.length s - n)) with
      | Some i when i >= 0 -> Op_drop i
      | _ -> failwith (sp "bad obs-fault %S" s)
    else failwith (sp "unknown obs-fault %S (op-late, op-drop:<i>, v-sync1)" s)

let obs_fault_to_string = function Op_late -> "op-late" | Op_drop i -> sp "op-drop:%d" i | V_sync1 -> "v-sync1"

let apply_obs_fault f (t : L.Stim.t) =
  let rows = t.L.Stim.rows in
  let n = Array.length rows in
  let is_run k = rows.(k).L.Stim.rst = L.Stim.Run in
  let rows' =
    match f with
    | Op_late ->
      Array.mapi (fun k (r : L.Stim.row) -> if is_run k then { r with L.Stim.op = (if k > 0 && is_run (k - 1) then rows.(k - 1).L.Stim.op else None) } else r) rows
    | Op_drop i ->
      let c = ref (-1) in
      Array.map
        (fun (r : L.Stim.row) ->
           match r.L.Stim.op with
           | Some _ -> incr c; if !c = i then { r with L.Stim.op = None } else r
           | None -> r)
        rows
    | V_sync1 ->
      (* rows R and R+1 after a reset block keep V = 0 (S4) *)
      let after = Array.make n 0 in
      let a = ref 0 in
      Array.iteri (fun k _ -> if is_run k then (after.(k) <- !a; incr a) else a := 0) rows;
      Array.mapi
        (fun k (r : L.Stim.row) -> if is_run k && after.(k) >= 2 && k + 1 < n && is_run (k + 1) then { r with L.Stim.v = rows.(k + 1).L.Stim.v } else r)
        rows
  in
  let first = ref None in
  Array.iteri (fun k r -> if !first = None && r <> rows.(k) then first := Some k) rows';
  ({ t with L.Stim.rows = rows' }, !first)

exception Guard of int * string

let side ?(seed = 1) ?(host_variant = "good") ~guard ~mapping ~(pads : Pads.t) ~(stim : L.Stim.t) () =
  let s = Fside.create ~seed (build ~host_variant) in
  let n = Pads.length pads in
  let cur = ref 0 in
  let apply ~row ~rst ~first ~m:_ ~op =
    if row < 0 || row >= n then raise (Guard (row, sp "row %d is outside the pads (%d rows)" row n));
    cur := row;
    if first then Fside.reset s;
    let pad_rst = pads.Pads.rst_n.(row) in
    Fside.set_pads s ~rst_n:pad_rst ~ui:pads.Pads.ui.(row) ~uio:pads.Pads.uio.(row);
    Fside.settle s;
    if guard then begin
      let fail fmt = Printf.ksprintf (fun w -> raise (Guard (row, w))) fmt in
      if first <> falls pads row then fail "first row of a reset block %b, but the rst_n pad falls here %b" first (falls pads row);
      let rs = Fside.out_before s "obs_rst_sync_n" in
      let want = match rst with L.Stim.Low -> (0, 0) | L.Stim.Sync -> (1, 0) | L.Stim.Run -> (1, 1) in
      if (pad_rst, rs) <> want then fail "R = %s, but the rst_n pad is %d and rst_sync_n %d" (L.Stim.rst_to_string rst) pad_rst rs;
      let v = Fside.out_before s "obs_v" in
      let mv = stim.L.Stim.rows.(row).L.Stim.v in
      if v <> mv then fail "V: chip_sync2 = 0x%04X, the model is stepped with 0x%04X" v mv;
      let o = read_op s in
      if o <> op then fail "OP: the bus carries %s, the model is stepped with %s" (L.Stim.op_to_string o) (L.Stim.op_to_string op)
    end
  in
  Fside.rtl s ~mapping
    ~after_edge:(fun () -> if pads.Pads.rst_n.(!cur) = 0 then Fside.reset s)
    ~input_ports:[ "obs_rst_sync_n"; "obs_v"; "obs_m"; "obs_op_valid"; "obs_op_type"; "obs_op_addr"; "obs_op_data" ]
    ~apply

type latency = {
  pad_v_holds : int list;
  pad_v_rows : int;
  v_changes : int;
  sck_op : (int * (int * int) list) list;
  csn_fall : (int * int) list;
  csn_rise : (int * int) list;
}

let hist l =
  let t = Hashtbl.create 8 in
  List.iter (fun x -> Hashtbl.replace t x (1 + Option.value ~default:0 (Hashtbl.find_opt t x))) l;
  List.sort compare (Hashtbl.fold (fun k c acc -> (k, c) :: acc) t [])

let latency (p : Pads.t) (o : obs_row array) =
  let n = Array.length o in
  let all = List.init n Fun.id in
  let run k = o.(k).rst_n = 1 && o.(k).rst_sync_n = 1 in
  let window = List.filter (fun k -> k >= 4 && List.for_all run [ k; k - 1; k - 2; k - 3; k - 4 ]) all in
  let holds l = List.for_all (fun k -> o.(k).v = Pads.v_pads p (k - l)) window in
  let pad_v_holds = List.filter holds [ 0; 1; 2; 3; 4 ] in
  let v_changes = List.length (List.filter (fun k -> Pads.v_pads p k <> Pads.v_pads p (k - 1)) window) in
  let rise k = k >= 1 && Pads.sck p k = 1 && Pads.sck p (k - 1) = 0 && Pads.cs_n p k = 0 in
  let ops =
    List.filter_map
      (fun k ->
         match o.(k).op with
         | None -> None
         | Some op ->
           let rec back e = if e < 0 || k - e > 64 then -1 else if rise e then k - e else back (e - 1) in
           Some (op.Model.typ, back k))
      all
  in
  let types = List.sort_uniq compare (List.map fst ops) in
  let sck_op = List.map (fun t -> (t, hist (List.filter_map (fun (t', l) -> if t' = t then Some l else None) ops))) types in
  let first_from k pred =
    let rec go j = if j >= n || j - k > 16 then -1 else if pred j then j - k else go (j + 1) in
    go k
  in
  let fall_rows = List.filter (fun k -> k >= 1 && Pads.cs_n p (k - 1) = 1 && Pads.cs_n p k = 0 && run k && o.(k).miso = 0) all in
  let rise_rows = List.filter (fun k -> k >= 1 && Pads.cs_n p (k - 1) = 0 && Pads.cs_n p k = 1 && run k && o.(k).miso = 1) all in
  { pad_v_holds; pad_v_rows = List.length window; v_changes; sck_op;
    csn_fall = hist (List.map (fun k -> first_from k (fun j -> o.(j).miso = 1)) fall_rows);
    csn_rise = hist (List.map (fun k -> first_from k (fun j -> o.(j).miso = 0)) rise_rows) }

let hist_text = function [] -> "none" | h -> String.concat " " (List.map (fun (l, c) -> sp "%d:%d" l c) h)

let latency_lines l =
  (* README 10 amendment 5: "<L>:<window rows>" per L of the measured set (v_changes is on the FOLLOW OBSERVE line) *)
  sp "FOLLOW LATENCY pad->V %s" (hist_text (List.map (fun lat -> (lat, l.pad_v_rows)) (List.sort_uniq compare l.pad_v_holds)))
  :: List.map (fun (t, h) -> sp "FOLLOW LATENCY sck->op type=%d %s" t (hist_text h)) l.sck_op
  @ [ sp "FOLLOW LATENCY csn_fall->miso_s7 %s" (hist_text l.csn_fall); sp "FOLLOW LATENCY csn_rise->miso_0 %s" (hist_text l.csn_rise) ]

type opts = {
  seed : int;
  host_variant : string;
  obs_fault : obs_fault option;
  guard : bool;
  mapping : L.Mapping.t;
  stim_out : string option;
  op_trace : string option;
  context : int;
  stop_at_first : bool;
  out : string -> unit;
}

let default_opts ~mapping =
  { seed = 1; host_variant = "good"; obs_fault = None; guard = true; mapping; stim_out = None; op_trace = None; context = 16;
    stop_at_first = false; out = print_endline }

type outcome = { code : int; result : string; first_altered : int option; detect_row : int option; ops : int }

let op_trace_lines (o : obs_row array) =
  List.filter_map (fun k -> match o.(k).op with Some _ -> Some (sp "%d %s" k (L.Stim.op_to_string o.(k).op)) | None -> None)
    (List.init (Array.length o) Fun.id)

let opdiff a b =
  let rec go i a b =
    match a, b with
    | [], [] -> None
    | x :: a', y :: b' -> if x = y then go (i + 1) a' b' else Some (i, x, y)
    | x :: _, [] -> Some (i, x, "-")
    | [], y :: _ -> Some (i, "-", y)
  in
  go 0 a b

let write_file path s =
  let oc = open_out_bin path in
  output_string oc s;
  close_out oc

(* the pad file's expect line on the observed OPs and the model's retire monitors of the derived stimulus *)
let check_expect (e : Pads.expect) (o : obs_row array) (stim : L.Stim.t) =
  let ops = Array.fold_left (fun a r -> if r.op <> None then a + 1 else a) 0 o in
  let seen t = Array.exists (fun r -> match r.op with Some op -> op.Model.typ = t | None -> false) o in
  let model = Model.create ~build:stim.L.Stim.build () in
  let retire = Array.make 3 0 in
  Array.iter
    (fun (r : L.Stim.row) ->
       let out = Model.step model ~rst:(r.L.Stim.rst <> L.Stim.Run) ~v:r.L.Stim.v ?op:r.L.Stim.op () in
       if r.L.Stim.rst = L.Stim.Run then
         Array.iteri (fun c (m : Model.mon) -> if c < 3 && m.Model.retire then retire.(c) <- retire.(c) + 1) out.Model.mons)
    stim.L.Stim.rows;
  let probs =
    (if ops < e.Pads.ops then [ sp "ops %d < %d" ops e.Pads.ops ] else [])
    @ List.filter_map (fun t -> if seen t then None else Some (sp "OP type %d never observed" t)) e.Pads.types
    @ List.concat (List.init 3 (fun c -> if retire.(c) < e.Pads.retire.(c) then [ sp "core%d retires %d < %d" c retire.(c) e.Pads.retire.(c) ] else []))
  in
  (probs, sp "ops=%d retire=%d,%d,%d" ops retire.(0) retire.(1) retire.(2))

let run (o : opts) ~path (p : Pads.t) =
  let out = o.out in
  let md5 = Digest.to_hex (Digest.file path) in
  let fault_text = match o.obs_fault with None -> "none" | Some f -> obs_fault_to_string f in
  out
    (sp "FOLLOW START stim=%s md5=%s pads=%d seed=%d host_variant=%s obs_fault=%s guard=%s" path md5 (Pads.length p) o.seed
       o.host_variant fault_text (if o.guard then "on" else "off"));
  let obs = observe ~seed:o.seed ~host_variant:o.host_variant p in
  let nops = Array.fold_left (fun a r -> if r.op <> None then a + 1 else a) 0 obs in
  (match o.op_trace with Some f -> write_file f (String.concat "" (List.map (fun l -> l ^ "\n") (op_trace_lines obs))) | None -> ());
  let finish ?first_altered ?detect_row code what text =
    let result = sp "FOLLOW RESULT %s%s" what text in
    out result;
    { code; result; first_altered; detect_row; ops = nops }
  in
  match derive p obs with
  | exception L.Stim.Bad m -> finish 3 "INVALID" (": the derived lockstep stimulus breaks S1-S5: " ^ m)
  | stim ->
    let text = L.Stim.to_string stim in
    (match o.stim_out with Some f -> write_file f text | None -> ());
    let types =
      hist (List.filter_map (fun r -> match r.op with Some op -> Some op.Model.typ | None -> None) (Array.to_list obs))
    in
    let blocks = List.length (List.filter (fun k -> L.Stim.first_of_block stim k) (List.init (Array.length obs) Fun.id)) in
    let lat = latency p obs in
    out
      (sp "FOLLOW OBSERVE rows=%d reset_blocks=%d ops=%d types=%s v_changes=%d derived_md5=%s" (Array.length obs) blocks nops
         (String.concat "," (List.map (fun (t, c) -> sp "%d:%d" t c) types)) lat.v_changes (Digest.to_hex (Digest.string text)));
    List.iter out (latency_lines lat);
    let stim', first_altered = match o.obs_fault with None -> (stim, None) | Some f -> apply_obs_fault f stim in
    if o.obs_fault <> None && first_altered = None then finish 2 "ERROR" ": the obs-fault changes no row (it would never act)"
    else begin
      (match first_altered with Some k -> out (sp "FOLLOW OBS-FAULT %s first_altered_row=%d" fault_text k) | None -> ());
      let rtl = side ~seed:o.seed ~host_variant:o.host_variant ~guard:o.guard ~mapping:o.mapping ~pads:p ~stim:stim' () in
      let mapping =
        if o.host_variant = "good" then o.mapping
        else
          let extra = List.filter (fun r -> Fside.contains ~sub:"hif_v_" r) rtl.L.Rtl.registers in
          { o.mapping with
            L.Mapping.internal =
              o.mapping.L.Mapping.internal
              @ List.map (fun r -> (r, "register of the planted host_if variant (hw/rtl/host_if.ml header; README 5)")) extra }
      in
      let label =
        sp "run=%s stim=%s md5=%s rtl=follow(chip, host_if %s%s) seed=%d" (Filename.remove_extension (Filename.basename path)) path md5
          o.host_variant (if o.guard then "" else ", no guard") o.seed
      in
      let detect by row =
        match first_altered with
        | Some a ->
          out
            (sp "FOLLOW DETECT obs_fault=%s first_altered_row=%d detected_row=%s by=%s latency_rows=%s" fault_text a
               (match row with Some r -> string_of_int r | None -> "-") by
               (match row with Some r -> string_of_int (r - a) | None -> "-"))
        | None -> ()
      in
      match
        L.Run.run { L.Run.rtl; mapping; faults = []; stop_at_first = o.stop_at_first; context = o.context; hooks = []; label; out } stim'
      with
      | exception Guard (k, what) ->
        out (sp "FOLLOW GUARD FAIL row %d: %s" k what);
        detect "guard" (Some k);
        finish ?first_altered ~detect_row:k 2 "ERROR" (sp ": guard at row %d (%s)" k what)
      | s ->
        let mrow = Option.map fst s.L.Run.first_mismatch in
        if o.obs_fault <> None then detect (if mrow = None then "none" else "comparator") mrow;
        let eprobs =
          match p.Pads.expect with
          | None -> None
          | Some e ->
            let probs, counts = check_expect e obs stim in
            (match probs with
             | [] -> out (sp "FOLLOW EXPECT OK %s" counts)
             | l -> out (sp "FOLLOW EXPECT FAIL %s (%s)" (String.concat "; " l) counts));
            Some probs
        in
        let tail = " | " ^ s.L.Run.result in
        (match s.L.Run.exit_code, eprobs with
         | 0, Some (_ :: _) -> finish ?first_altered 3 "INVALID" (": expect not met" ^ tail)
         | 0, _ -> finish ?first_altered 0 "PASS" tail
         | 1, _ -> finish ?first_altered ?detect_row:mrow 1 "MISMATCH" tail
         | 3, _ -> finish ?first_altered 3 "INVALID" tail
         | 4, _ -> finish ?first_altered 4 "MODEL-ONLY" tail
         | _, _ -> finish ?first_altered 2 "ERROR" tail)
    end
