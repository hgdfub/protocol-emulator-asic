(* tools/coverage/run038/src/pair.ml: the RUN-038 two-run check (role 乙, 2026-11-21; contract
   tools/coverage/pred/README.md P.7). Two lockstep runs (stimulus file and its coverage file each); the premises of
   P.7.2; the reference model stepped on both stimuli as Covfile.model_only steps it, the export after every row
   compared outside the isa 2.18.3 exempt set; the pair file of P.7.3; the generator of P.7.4. *)
open Modelrun_model
module S = Lockstep.Stim

let sp = Printf.sprintf

(* ------------------------------------------------------------------------------------------------ inputs *)

type cov = {
  path : string;
  run : string;
  stimulus : string;
  source : string;
  model : string;
  design : string;
  cycles : int;
  compared : int;
  mismatches : int;
  verdict : string;
  herr : int;
  meta_declared : bool;
  meta_hits : int;
}

let read_file path =
  let ic = open_in_bin path in
  Fun.protect ~finally:(fun () -> close_in ic) (fun () -> really_input_string ic (in_channel_length ic))

let read_cov path =
  match read_file path with
  | exception Sys_error m -> Error (sp "%s: cannot be read (%s)" path m)
  | text -> (
      let lines = String.split_on_char '\n' text in
      match lines with
      | "protoemu-coverage 1" :: rest -> (
          let keys = Hashtbl.create 16 in
          let herr = ref 0 and meta_d = ref false and meta_h = ref 0 in
          List.iter
            (fun l ->
               if l <> "" && l.[0] <> '#' then
                 match String.split_on_char '\t' l with
                 | "herr" :: _ -> incr herr
                 | "declare" :: "META-001" :: _ -> meta_d := true
                 | "hit" :: "META-001" :: _ -> incr meta_h
                 | [ k; v ] when not (Hashtbl.mem keys k) -> Hashtbl.replace keys k v
                 | _ -> ())
            rest;
          let str k = match Hashtbl.find_opt keys k with Some v -> Ok v | None -> Error (sp "%s: no %s line" path k) in
          let int k =
            match str k with
            | Error e -> Error e
            | Ok v -> ( match int_of_string_opt v with Some n when n >= 0 -> Ok n | _ -> Error (sp "%s: %s %s is not an int" path k v))
          in
          let ( let* ) = Result.bind in
          let* run = str "run" in
          let* stimulus = str "stimulus" in
          let* source = str "source" in
          let* model = str "model" in
          let* design = str "design" in
          let* cycles = int "cycles" in
          let* compared = int "compared" in
          let* mismatches = int "mismatches" in
          let* verdict = str "verdict" in
          Ok { path; run; stimulus; source; model; design; cycles; compared; mismatches; verdict; herr = !herr;
               meta_declared = !meta_d; meta_hits = !meta_h })
      | _ -> Error (sp "%s: line 1 is not 'protoemu-coverage 1'" path))

type run = { stim_path : string; stim : S.t; md5 : string; cov : cov }

let ends_with ~suffix s =
  let n = String.length s and k = String.length suffix in
  n >= k && String.sub s (n - k) k = suffix

let load ~stim ~cov =
  match S.read stim with
  | exception S.Bad m -> Error (sp "%s: %s" stim m)
  | exception Sys_error m -> Error (sp "%s: cannot be read (%s)" stim m)
  | st -> (
      let md5 = Digest.to_hex (Digest.file stim) in
      match read_cov cov with
      | Error e -> Error e
      | Ok c ->
        if not (ends_with ~suffix:("@md5:" ^ md5) c.stimulus) then
          Error (sp "%s: stimulus %s does not end in @md5:%s (the MD5 of %s)" cov c.stimulus md5 stim)
        else if c.cycles <> Array.length st.S.rows then
          Error (sp "%s: cycles %d, but %s has %d rows" cov c.cycles stim (Array.length st.S.rows))
        else Ok { stim_path = stim; stim = st; md5; cov = c })

(* ------------------------------------------------------------------------------------------------ decision *)

let exempt = [ "CYCLE"; "VIS_PREV"; "RBE1"; "RBE2"; "RBV1"; "RBV2" ]
let tp = [ "TP0"; "TP1" ]

type plant = { item : string; row : int }

let parse_plant s =
  match String.index_opt s '@' with
  | None -> Error (sp "plant %s is not ITEM@ROW" s)
  | Some i -> (
      let item = String.sub s 0 i and r = String.sub s (i + 1) (String.length s - i - 1) in
      match int_of_string_opt r with
      | Some row when row >= 0 && item <> "" && String.for_all (fun c -> c >= '0' && c <= '9') r -> Ok { item; row }
      | _ -> Error (sp "plant %s is not ITEM@ROW" s))

type outcome = Hit | Miss of string | Fail of string | Err of string

type report = {
  outcome : outcome;
  premises : (string * bool * string) list;
  diffs : (int * string * string * string) list;
  rows : int;
  v_rows_differ : int;
  items_compared : int;
  exempt_differ : int;
}

let string_of_field = function Model.V n -> sp "0x%X" n | Model.X -> "X" | Model.NM -> "NM"

let outcome_to_string = function
  | Hit -> "HIT"
  | Miss m -> "MISS " ^ m
  | Fail m -> "FAIL " ^ m
  | Err m -> "ERROR " ^ m

let empty_report o = { outcome = o; premises = []; diffs = []; rows = 0; v_rows_differ = 0; items_compared = 0; exempt_differ = 0 }

(* one model step of row r, as Covfile.model_only steps it (README H.8.4) *)
let step s (r : S.row) = Model.step s ~rst:(r.S.rst <> S.Run) ~v:r.S.v ?op:r.S.op ()

let halted_in (ex : (string * Model.field) list) =
  List.for_all (fun n -> List.assoc_opt (sp "core%d.RUN" n) ex = Some (Model.V 0)) [ 0; 1; 2 ]

(* the halted premise of one run on its own: (holds, detail) *)
let halted_run (st : S.t) =
  let s = Model.create ~build:st.S.build () in
  let bad = ref None in
  if not (halted_in (Model.export s)) then bad := Some "a core is not HALTED at power-up";
  let n = Array.length st.S.rows in
  let k = ref 0 in
  while !bad = None && !k < n do
    let o = step s st.S.rows.(!k) in
    if not o.Model.valid then bad := Some (sp "row %d: model outputs not valid" !k)
    else if s.Model.stopped <> None then bad := Some (sp "row %d: model stopped (host error)" !k)
    else if not (halted_in (Model.export s)) then bad := Some (sp "row %d: a core is not HALTED after the step" !k);
    incr k
  done;
  match !bad with None -> (true, "every core HALTED in every row") | Some m -> (false, m)

let decide ?plant ~model (a : run) (b : run) =
  let ca = a.cov and cb = b.cov in
  let input_err =
    if ca.source <> "lockstep" then Some (sp "%s: source %s, not lockstep" ca.path ca.source)
    else if cb.source <> "lockstep" then Some (sp "%s: source %s, not lockstep" cb.path cb.source)
    else if ca.model <> model then Some (sp "%s: model %s, not %s" ca.path ca.model model)
    else if cb.model <> model then Some (sp "%s: model %s, not %s" cb.path cb.model model)
    else if ca.design <> cb.design then Some (sp "designs differ: %s and %s" ca.design cb.design)
    else if ca.run = cb.run then Some (sp "both runs have the run id %s" ca.run)
    else
      match plant with
      | Some p when p.row >= Array.length b.stim.S.rows || p.row >= Array.length a.stim.S.rows ->
        Some (sp "plant row %d is beyond the stimuli" p.row)
      (* P.7.2 step 1 (R78, W4-J fix round 2026-11-22): an export name is a name of the fixed list or a FIFO entry
         core<n>.TXF.<k> / core<n>.RXF.<k> (MAPPING.md section 2); an entry absent at ROW is decided at ROW below *)
      | Some p when not (List.mem_assoc p.item (Model.export (Model.create ~build:b.stim.S.build ())) || Lockstep.Names.fifo_entry p.item) ->
        Some (sp "plant item %s is not an export name" p.item)
      | _ -> None
  in
  match input_err with
  | Some m -> empty_report (Err m)
  | None ->
    let na = Array.length a.stim.S.rows and nb = Array.length b.stim.S.rows in
    let passing c =
      if c.verdict <> "PASS" then Some (sp "%s verdict %s" c.run c.verdict)
      else if c.mismatches <> 0 then Some (sp "%s mismatches %d" c.run c.mismatches)
      else if c.compared <> c.cycles then Some (sp "%s compared %d of %d rows" c.run c.compared c.cycles)
      else if c.herr <> 0 then Some (sp "%s has %d herr lines" c.run c.herr)
      else if not c.meta_declared then Some (sp "%s declares no META-001" c.run)
      else if c.meta_hits <> 0 then Some (sp "%s has a META-001 hit" c.run)
      else None
    in
    let p_pass =
      match passing ca, passing cb with
      | None, None -> ("passing", true, "both runs PASS, 0 mismatches, every row compared")
      | Some m, _ | None, Some m -> ("passing", false, m)
    in
    let p_build =
      if a.stim.S.build <> b.stim.S.build then ("same-build", false, "build constants differ")
      else if a.stim.S.dout_preset <> b.stim.S.dout_preset then ("same-build", false, "dout_preset differs")
      else ("same-build", true, S.build_to_string a.stim.S.build)
    in
    let p_ops =
      if na <> nb then ("same-ops", false, sp "row counts %d and %d" na nb)
      else
        let rec go k =
          if k >= na then ("same-ops", true, sp "%d rows, equal R and OP" na)
          else
            let x = a.stim.S.rows.(k) and y = b.stim.S.rows.(k) in
            if x.S.rst <> y.S.rst then ("same-ops", false, sp "row %d: R %s and %s" k (S.rst_to_string x.S.rst) (S.rst_to_string y.S.rst))
            else if x.S.op <> y.S.op then ("same-ops", false, sp "row %d: OP %s and %s" k (S.op_to_string x.S.op) (S.op_to_string y.S.op))
            else go (k + 1)
        in
        go 0
    in
    let vd = ref 0 in
    for k = 0 to min na nb - 1 do if a.stim.S.rows.(k).S.v <> b.stim.S.rows.(k).S.v then incr vd done;
    let p_v =
      if !vd > 0 then ("v-differ", true, sp "V differs in %d rows" !vd) else ("v-differ", false, "the V streams are equal")
    in
    let ha, da = halted_run a.stim and hb, db = halted_run b.stim in
    let p_halt =
      if ha && hb then ("halted", true, da) else ("halted", false, if not ha then "A: " ^ da else "B: " ^ db)
    in
    let premises = [ p_pass; p_build; p_ops; p_v; p_halt ] in
    let base = { (empty_report Hit) with premises; rows = na; v_rows_differ = !vd } in
    match List.find_opt (fun (_, ok, _) -> not ok) premises with
    | Some (name, _, d) -> { base with outcome = Miss (sp "premise %s: %s" name d) }
    | None ->
      (* the comparison of P.7.2 item 3: the export after every row, by name *)
      let sa = Model.create ~build:a.stim.S.build () and sb = Model.create ~build:b.stim.S.build () in
      let diffs = ref [] and items = ref 0 and exd = ref 0 in
      let k = ref 0 and absent = ref None in
      while !diffs = [] && !absent = None && !k < na do
        ignore (step sa a.stim.S.rows.(!k));
        ignore (step sb b.stim.S.rows.(!k));
        let ea = Model.export sa and eb = Model.export sb in
        (match plant with Some p when p.row = !k && not (List.mem_assoc p.item eb) -> absent := Some p | _ -> ()); (* R78-ABSENT-CHECK *)
        let eb =
          match plant with
          | Some p when p.row = !k ->
            List.map
              (fun (n, f) ->
                 if n = p.item then (n, (match f with Model.V x -> Model.V (x lxor 1) | Model.X | Model.NM -> Model.V 0)) else (n, f))
              eb
          | _ -> eb
        in
        let hb = Hashtbl.create 512 in
        List.iter (fun (n, f) -> Hashtbl.replace hb n f) eb;
        let tp_ex n =
          List.mem n tp && (List.assoc_opt n ea <> Some (Model.V 0) || Hashtbl.find_opt hb n <> Some (Model.V 0))
        in
        let row_ex = ref false and row_d = ref [] in
        List.iter
          (fun (n, f) ->
             let g = Hashtbl.find_opt hb n in
             if List.mem n exempt || tp_ex n then (if g <> Some f then row_ex := true)
             else begin
               incr items;
               if g <> Some f then
                 row_d := (!k, n, string_of_field f, (match g with Some g -> string_of_field g | None -> "missing")) :: !row_d
             end)
          ea;
        let ha = Hashtbl.create 512 in
        List.iter (fun (n, _) -> Hashtbl.replace ha n ()) ea;
        List.iter (fun (n, g) -> if not (Hashtbl.mem ha n) then row_d := (!k, n, "missing", string_of_field g) :: !row_d) eb;
        if !row_ex then incr exd;
        if !row_d <> [] then diffs := List.filteri (fun i _ -> i < 20) (List.rev !row_d);
        incr k
      done;
      let base = { base with items_compared = !items; exempt_differ = !exd } in
      match !absent with
      | Some p -> { base with outcome = Err (sp "plant item %s is not in B's export at row %d" p.item p.row) }
      | None ->
      match !diffs with
      | [] -> base
      | (r, n, x, y) :: _ ->
        { base with outcome = Fail (sp "row %d: %s %s in A, %s in B (%d items differ)" r n x y (List.length !diffs)); diffs = !diffs }

(* ------------------------------------------------------------------------------------------------ pair file *)

let bi b = if b then 1 else 0

let pair_file (a : run) (b : run) =
  let n = Array.length a.stim.S.rows in
  let bd = a.stim.S.build in
  let buf = Buffer.create 1024 in
  let line l = Buffer.add_string buf (String.concat "\t" l); Buffer.add_char buf '\n' in
  let clean s = String.map (fun c -> if c >= ' ' && c <= '~' then c else '?') s in
  line [ "protoemu-coverage 1" ];
  line [ "# written by run038.exe (tools/coverage/pred/README.md P.7)" ];
  line [ clean (sp "# A run=%s stimulus=%s; B run=%s stimulus=%s" a.cov.run a.cov.stimulus b.cov.run b.cov.stimulus) ];
  line [ "run"; sp "run038.%s.%s" a.cov.run b.cov.run ];
  line [ "test"; "run038-pair" ];
  line [ "seed"; "-" ];
  line [ "source"; "lockstep" ];
  List.iter
    (fun (k, v) -> line [ "build"; k; string_of_int v ])
    [ ("FIFO_DEPTH", bd.Model.fifo_depth); ("PKT_HW", bd.Model.pkt_hw); ("LATCH_PRESENT", bi bd.Model.latch_present);
      ("SHD_PRESENT", bd.Model.shd_present); ("INIT_RTL", bi bd.Model.init_rtl); ("FOLLOW_RTL", bi bd.Model.follow_rtl);
      ("REC_DEPTH_LOG2", bd.Model.rec_depth_log2) ];
  line [ "model"; a.cov.model ];
  line [ "design"; a.cov.design ];
  line [ "stimulus"; a.cov.stimulus ^ "+" ^ b.cov.stimulus ];
  line [ "cycles"; string_of_int n ];
  line [ "compared"; string_of_int n ];
  line [ "mismatches"; "0" ];
  line [ "verdict"; "PASS" ];
  line [ "declare"; "META-001"; "none" ];
  line [ "declare"; "RUN-038"; "none" ];
  line [ "hit"; "RUN-038"; "-"; "cmp"; "1"; string_of_int (n - 1) ];
  line [ "end"; "2"; "1" ];
  Buffer.contents buf

(* ------------------------------------------------------------------------------------------------ generator *)

let reset_rows = [| { S.rst = S.Low; v = 0; op = None }; { S.rst = S.Sync; v = 0; op = None }; { S.rst = S.Sync; v = 0; op = None } |]

let stim_of ~sources ~(ops : Model.op option array) ~(v : int -> int) =
  { S.sources; period = 20; build = S.w4w5_build; dout_preset = None;
    rows = Array.append reset_rows (Array.mapi (fun c op -> { S.rst = S.Run; v = (if c < 2 then 0 else v c); op }) ops) }

(* the first row (index into rows) in which a premise or a H.5 定3 rule breaks on the model, or None *)
let first_violation (st : S.t) =
  let s = Model.create ~build:st.S.build () in
  let n = Array.length st.S.rows in
  let res = ref None and k = ref 0 in
  while !res = None && !k < n do
    let o = step s st.S.rows.(!k) in
    let ex = Model.export s in
    let nz n = match List.assoc_opt n ex with Some (Model.V 0) | None -> false | Some _ -> true in
    let bad =
      (not o.Model.valid) || s.Model.stopped <> None || (not (halted_in ex))
      || (List.assoc_opt "core0.MODE" ex = Some (Model.V 1)
          && (match List.assoc_opt "core0.CFG.0x18" ex with Some (Model.V x) -> x land 0xF <> 0 | _ -> false))
      || List.exists
           (fun (nm, _) ->
              let has p = String.length nm > 6 + String.length p && String.sub nm 6 (String.length p) = p in
              String.length nm > 6 && String.sub nm 0 4 = "core" && (has "SHD." || has "LEARN.") && nz nm)
           ex
    in
    if bad then res := Some !k;
    incr k
  done;
  !res

let gen ~ops_seed ~v_seed ~rows =
  let rng = Random.State.make [| ops_seed; 0x038; 0x0F |] in
  let ri k = Random.State.int rng k in
  let ops = Array.make rows None in
  let c = ref 400 in
  while !c < rows - 20 do
    let u3 = ri 3 in
    let op =
      match ri 100 with
      | x when x < 30 -> Lockstep.Conv.Builder.wcfg 3 (ri 64) (ri 0x10000)
      | x when x < 50 -> Lockstep.Conv.Builder.wcfg u3 (ri 64) (ri 0x10000)
      | x when x < 65 -> Lockstep.Conv.Builder.wreg (ri 4) (ri 8) (ri 0x10000)
      | x when x < 73 -> Lockstep.Conv.Builder.push u3 (ri 0x10000)
      | x when x < 80 -> Lockstep.Conv.Builder.pop u3
      | x when x < 85 -> Lockstep.Conv.Builder.wevt ~set:(ri 256) ~clr:(ri 256)
      | x when x < 90 -> Lockstep.Conv.Builder.wprog u3 (ri 256) (ri 0x10000)
      | x when x < 96 -> Lockstep.Conv.Builder.ctrl u3 (match ri 3 with 0 -> 0x02 | 1 -> 0x04 | _ -> 0x05)
      | _ -> Lockstep.Conv.Builder.clear_latch
    in
    ops.(!c) <- Some op;
    c := !c + 6 + ri 20
  done;
  (* drop the OP before the first violation, under V = 0 and V = 0x1FFF, until neither breaks (bounded) *)
  let sources = [ sp "run038.exe gen --ops-seed %d --v-seed %d --rows %d (tools/coverage/pred/README.md P.7.4)" ops_seed v_seed rows ] in
  let tries = ref 0 and fin = ref false in
  while not !fin do
    incr tries;
    if !tries > 400 then failwith "run038 gen: more than 400 OP drops";
    let viol =
      match first_violation (stim_of ~sources ~ops ~v:(fun _ -> 0)) with
      | Some r -> Some r
      | None -> first_violation (stim_of ~sources ~ops ~v:(fun _ -> 0x1FFF))
    in
    match viol with
    | None -> fin := true
    | Some r ->
      (* row r is counter r - 3; the OP that caused it is the last one at or before that counter *)
      let rec back i = if i < 0 then None else if ops.(i) <> None then Some i else back (i - 1) in
      (match back (min (rows - 1) (r - 3)) with
       | Some i -> ops.(i) <- None
       | None -> failwith (sp "run038 gen: row %d breaks a premise with no OP before it" r))
  done;
  let vr = Random.State.make [| v_seed; 0x038; 0x5A |] in
  let vs = Array.init rows (fun _ -> Random.State.int vr 0x2000) in
  let st = stim_of ~sources ~ops ~v:(fun c -> vs.(c)) in
  S.check st;
  st
