(* The writer of the coverage files of lockstep and model-only runs (W4-N hook writer, role 乙, 2026-11-21; contract
   tools/lockstep/README.md H.8.3-H.8.6; format tools/coverage/README.md C.3 "protoemu-coverage 1"). *)
open Modelrun_model

type header = { run : string; test : string; seed : string; model : string; design : string; stimulus : string option }
type seg = Cmp | Unc | Herr

let seg_to_string = function Cmp -> "cmp" | Unc -> "unc" | Herr -> "herr"
let seg_rank = function Cmp -> 0 | Unc -> 1 | Herr -> 2
let sp = Printf.sprintf

(* ------------------------------------------------------------------ checks (H.8.5, H.8.6 item 6) *)

let is_upper c = c >= 'A' && c <= 'Z'
let is_digit c = c >= '0' && c <= '9'

(* [A-Z]+-[0-9]{3} *)
let id_ok s =
  match String.index_opt s '-' with
  | Some i when i >= 1 && String.length s = i + 4 ->
    String.for_all is_upper (String.sub s 0 i) && String.for_all is_digit (String.sub s (i + 1) 3)
  | _ -> false

let meta_id = "META-001"

let check_preds ?(meta = true) (preds : Pred.pred list) =
  let probs = ref [] in
  let add m = probs := m :: !probs in
  let seen = Hashtbl.create 64 in
  List.iter
    (fun (p : Pred.pred) ->
       if not (id_ok p.Pred.id) then add (sp "id %s is not [A-Z]+-[0-9]{3}" p.Pred.id);
       (match Pred.check_cases p.Pred.cases with Some why -> add (sp "%s: %s" p.Pred.id why) | None -> ());
       if Hashtbl.mem seen p.Pred.id then add (sp "%s has two predicates" p.Pred.id) else Hashtbl.add seen p.Pred.id ())
    preds;
  if meta && not (Hashtbl.mem seen meta_id) then
    add (sp "no predicate for %s (a lockstep or model-only file without its declare line makes the closure report INVALID)" meta_id);
  List.rev !probs

let word s = s <> "" && String.for_all (fun ch -> ch >= '\x21' && ch <= '\x7e') s
let run_ok s =
  s <> "" && String.for_all (fun ch -> is_upper ch || is_digit ch || (ch >= 'a' && ch <= 'z') || String.contains "._:+-" ch) s

let check_header ~lockstep h =
  let words =
    [ ("test", h.test); ("seed", h.seed); ("model", h.model) ]
    @ (if lockstep then [ ("design", h.design) ] else [])
    @ match h.stimulus with Some s -> [ ("stimulus", s) ] | None -> []
  in
  if not (run_ok h.run) then Some (sp "run %s is not a C.3 run id" h.run)
  else List.find_map (fun (k, v) -> if word v then None else Some (sp "%s %s is not a C.3 word" k v)) words

(* ------------------------------------------------------------------ the collector: predicates, segments, windows *)

type acc = {
  pred : Pred.pred;
  mutable ev : Pred.view -> string list;
  lab : (string, int) Hashtbl.t option;  (** Labels lists: label -> index *)
  tbl : (int * seg, string * int ref * int) Hashtbl.t;  (** (case index, seg) -> label, COUNT, FIRST *)
  rows : (string, int list ref) Hashtbl.t;  (** label -> rows with a hit, descending *)
}

type col = {
  accs : acc list;
  mutable win : int option;  (** FROM of the open host-error window *)
  mutable wins : (int * int) list;  (** closed windows, last first *)
  mutable compared : int;
  mutable mismatches : int;
  dout_preset : int option;  (** the stimulus's (README H.2), in every view (H.8.2; W4 checker fixes 2, ruling 38) *)
}

(* README H.8.3 (W4 checker fixes 2, ruling 37, role 丁's D1): an exception E raised by the predicate of bin ID becomes
   Failure "ID: predicate raised E", so that the RESULT ERROR names the bin *)
let named_ev id ev v = try ev v with e -> failwith (sp "%s: predicate raised %s" id (Printexc.to_string e))

let new_col ?dout_preset (preds : Pred.pred list) =
  let acc (p : Pred.pred) =
    let lab =
      match p.Pred.cases with
      | Pred.Labels l ->
        let h = Hashtbl.create (List.length l) in
        List.iteri (fun i x -> Hashtbl.replace h x i) l;
        Some h
      | _ -> None
    in
    { pred = p; ev = named_ev p.Pred.id (p.Pred.make ()); lab; tbl = Hashtbl.create 16; rows = Hashtbl.create 16 }
  in
  { accs = List.map acc preds; win = None; wins = []; compared = 0; mismatches = 0; dout_preset }

let case_index a l = match a.lab with Some h -> Hashtbl.find_opt h l | None -> Pred.index a.pred.Pred.cases l

(* the first-wins lookup of an export list *)
let lookup (l : (string * Model.field) list Lazy.t) =
  let t =
    lazy
      (let h = Hashtbl.create 1024 in
       List.iter (fun (n, f) -> if not (Hashtbl.mem h n) then Hashtbl.add h n f) (Lazy.force l);
       h)
  in
  fun n -> Hashtbl.find_opt (Lazy.force t) n

(* one row (README H.8.3): the window first, then the segment, then every predicate *)
let col_row col ~row ~cycle ~rst ~v ~m ~op ~before ~after ~outputs ~valid ~stopped ~compared ~mismatched =
  (match col.win with
   | Some from when rst && valid && not stopped -> col.wins <- (from, row) :: col.wins; col.win <- None
   | _ -> ());
  if col.win = None && (stopped || not valid) then col.win <- Some row;
  if compared then col.compared <- col.compared + 1;
  if mismatched then col.mismatches <- col.mismatches + 1;
  let seg = if col.win <> None then Herr else if compared then Cmp else Unc in
  let view =
    { Pred.row; cycle; rst; v; m; op; before; after; outputs; get_before = lookup before; get_after = lookup after;
      dout_preset = col.dout_preset }
  in
  List.iter
    (fun a ->
       let ls = List.sort_uniq compare (a.ev view) in
       List.iter
         (fun l ->
            match case_index a l with
            | None ->
              failwith (sp "%s: label %s is not a declared case (%s)" a.pred.Pred.id l (Pred.cases_to_string a.pred.Pred.cases))
            | Some i ->
              (match Hashtbl.find_opt a.tbl (i, seg) with
               | Some (_, c, _) -> incr c
               | None -> Hashtbl.add a.tbl (i, seg) (l, ref 1, row));
              (match Hashtbl.find_opt a.rows l with Some r -> r := row :: !r | None -> Hashtbl.add a.rows l (ref [ row ])))
         ls)
    col.accs

let windows col = List.rev_map (fun (f, t) -> (f, Some t)) col.wins @ (match col.win with Some f -> [ (f, None) ] | None -> [])

(* the hit lines in file order: declare order, case order, then cmp, unc, herr *)
let hits col =
  List.concat_map
    (fun a ->
       let l = Hashtbl.fold (fun (i, sg) (lab, c, f) acc -> (i, seg_rank sg, (a.pred.Pred.id, lab, sg, !c, f)) :: acc) a.tbl [] in
       List.map (fun (_, _, h) -> h) (List.sort (fun (i, r, _) (j, s, _) -> compare (i, r) (j, s)) l))
    col.accs

let hit_rows col =
  List.concat_map
    (fun a ->
       let l = Hashtbl.fold (fun lab r acc -> (lab, List.rev !r) :: acc) a.rows [] in
       let key (lab, _) = match case_index a lab with Some i -> i | None -> max_int in
       List.map (fun (lab, rs) -> ((a.pred.Pred.id, lab), rs)) (List.sort (fun x y -> compare (key x) (key y)) l))
    col.accs

(* ------------------------------------------------------------------ the file (C.3) *)

let bi b = if b then 1 else 0

let write ?(pred_shas = []) ~path ~header ~source ~comment ~(stim : Stim.t) ~lock ~verdict col =
  let b = stim.Stim.build in
  let buf = Buffer.create 4096 in
  let line fields = Buffer.add_string buf (String.concat "\t" fields); Buffer.add_char buf '\n' in
  line [ "protoemu-coverage 1" ];
  line [ "# " ^ comment ];
  line [ "run"; header.run ];
  line [ "test"; header.test ];
  line [ "seed"; header.seed ];
  line [ "source"; source ];
  List.iter
    (fun (k, v) -> line [ "build"; k; string_of_int v ])
    [ ("FIFO_DEPTH", b.Model.fifo_depth); ("PKT_HW", b.Model.pkt_hw); ("LATCH_PRESENT", bi b.Model.latch_present);
      ("SHD_PRESENT", b.Model.shd_present); ("INIT_RTL", bi b.Model.init_rtl); ("FOLLOW_RTL", bi b.Model.follow_rtl);
      ("REC_DEPTH_LOG2", b.Model.rec_depth_log2) ];
  line [ "model"; header.model ];
  if lock then line [ "design"; header.design ];
  (match header.stimulus with Some s -> line [ "stimulus"; s ] | None -> ());
  (* W6-C3 round 2 (tools/coverage/README.md C.3 pred, H.8.3): the predicate sources the writer was built from *)
  List.iter (fun (n, s) -> line [ "pred"; n ^ "=" ^ s ]) pred_shas;
  line [ "cycles"; string_of_int (Array.length stim.Stim.rows) ];
  if lock then begin
    line [ "compared"; string_of_int col.compared ];
    line [ "mismatches"; string_of_int col.mismatches ]
  end;
  line [ "verdict"; verdict ];
  List.iter (fun (f, t) -> line [ "herr"; string_of_int f; (match t with Some t -> string_of_int t | None -> "end") ]) (windows col);
  List.iter (fun a -> line [ "declare"; a.pred.Pred.id; Pred.cases_to_string a.pred.Pred.cases ]) col.accs;
  let hs = hits col in
  List.iter (fun (i, l, sg, c, f) -> line [ "hit"; i; l; seg_to_string sg; string_of_int c; string_of_int f ]) hs;
  line [ "end"; string_of_int (List.length col.accs); string_of_int (List.length hs) ];
  let tmp = path ^ ".tmp" in
  Out_channel.with_open_bin tmp (fun oc -> Out_channel.output_string oc (Buffer.contents buf));
  Sys.rename tmp path

let printable s = String.map (fun ch -> if ch >= ' ' && ch <= '~' then ch else '?') s

let verdict_word = function
  | Cover.Pass | Cover.Model_only -> "PASS"
  | Cover.Mismatch -> "FAIL"
  | Cover.Invalid _ -> "INVALID"
  | Cover.Error _ -> "ERROR"

(* ------------------------------------------------------------------ the lockstep hook (H.8.3) *)

let hook ?(side = "-") ?(pred_shas = []) ~preds ~header ~stim ~path () =
  (match check_preds preds with [] -> () | ps -> invalid_arg (String.concat "; " ps));
  (match check_header ~lockstep:true header with Some m -> invalid_arg m | None -> ());
  let col = new_col ?dout_preset:stim.Stim.dout_preset preds in
  let on_row (r : Cover.row_info) =
    col_row col ~row:r.Cover.row ~cycle:r.Cover.cycle ~rst:(r.Cover.rst <> Stim.Run) ~v:r.Cover.v ~m:r.Cover.m ~op:r.Cover.op
      ~before:r.Cover.before ~after:r.Cover.after ~outputs:r.Cover.outputs ~valid:r.Cover.valid ~stopped:r.Cover.stopped
      ~compared:r.Cover.compared ~mismatched:r.Cover.mismatched
  in
  let on_end verdict =
    write ~pred_shas ~path ~header ~source:"lockstep"
      ~comment:(printable (sp "written by Lockstep.Covfile (tools/lockstep/README.md H.8.3); rtl side %s" side))
      ~stim ~lock:true ~verdict:(verdict_word verdict) col
  in
  { Cover.name = "coverage"; on_row; on_end }

(* ------------------------------------------------------------------ model-only runs (H.8.4) *)

type mo = {
  rows_run : int;
  error : string option;
  windows : (int * int option) list;
  hits : (string * string * seg * int * int) list;
  hit_rows : ((string * string) * int list) list;
}

let model_only ?(meta = true) ?(pred_shas = []) ~preds ?out (stim : Stim.t) =
  (match check_preds ~meta preds with [] -> () | ps -> invalid_arg (String.concat "; " ps));
  (match out with Some (_, h) -> (match check_header ~lockstep:false h with Some m -> invalid_arg m | None -> ()) | None -> ());
  let col = new_col ?dout_preset:stim.Stim.dout_preset preds in
  let s = Model.create ~build:stim.Stim.build () in
  let n = Array.length stim.Stim.rows in
  let rows_run = ref 0 and error = ref None in
  (try
     for k = 0 to n - 1 do
       let r = stim.Stim.rows.(k) in
       let rst = r.Stim.rst <> Stim.Run in
       let cycle = if rst then None else Some s.Model.counter in
       let before = Lazy.from_val (Model.export s) in
       let m = r.Stim.v land lnot (s.Model.rbe2 lsl 5) land 0x1FFF in
       let o = (try Model.step s ~rst ~v:r.Stim.v ?op:r.Stim.op () with e -> failwith (sp "row %d: the model raised %s" k (Printexc.to_string e))) in
       incr rows_run;
       let after = Lazy.from_val (Model.export s) in
       (try
          col_row col ~row:k ~cycle ~rst ~v:r.Stim.v ~m ~op:r.Stim.op ~before ~after ~outputs:o ~valid:o.Model.valid
            ~stopped:(s.Model.stopped <> None) ~compared:true ~mismatched:false
        with e -> failwith (sp "row %d: %s" k (match e with Failure m -> m | e -> Printexc.to_string e)))
     done
   with e -> error := Some (match e with Failure m -> m | e -> Printexc.to_string e));
  (match out with
   | Some (path, header) ->
     write ~pred_shas ~path ~header ~source:"model-only" ~comment:"written by Lockstep.Covfile.model_only (tools/lockstep/README.md H.8.4)" ~stim
       ~lock:false ~verdict:(if !error = None then "PASS" else "ERROR") col
   | None -> ());
  { rows_run = !rows_run; error = !error; windows = windows col; hits = hits col; hit_rows = hit_rows col }

(* ------------------------------------------------------------------ the command line (H.8.6) *)

let cli_hook ~preds ~pred_shas ~opts ~rtl ~stim_path ~md5 ~stim ~faults =
  let get k = List.fold_left (fun acc (k', v) -> if k' = k then Some v else acc) None opts in
  match opts with
  | [] -> Ok None
  | (k0, _) :: _ -> (
      let ( let* ) = Result.bind in
      let need c m = if c then Ok () else Error m in
      let res =
        let* () =
          need (get "coverage" <> None)
            (sp "--%s needs --coverage" (match List.find_opt (fun (k, _) -> k <> "coverage") opts with Some (k, _) -> k | None -> k0))
        in
        let* preds = match preds with Some p -> Ok p | None -> Error "--coverage: this lockstep.exe was built without tools/coverage/pred (README H.8.6)" in
        let* () = need (not faults) "--coverage with --fault: a run with planted faults is not a V2 run (README H.8.6)" in
        (* 3b (W6-C3 round 2; review section 3 1): the model adapter is not an RTL *)
        let* () = need (rtl <> "model") "--coverage under --rtl model: the model adapter is not an RTL; not a V2 run (README H.8.6)" in
        let* model = match get "cov-model" with Some m -> Ok m | None -> Error "--coverage needs --cov-model COMMIT" in
        let* design =
          match get "cov-design", rtl with
          | Some d, _ -> Ok d
          | None, ("cyclesim" | "cyclesim-g1" | "verilator") -> Error (sp "--coverage under --rtl %s needs --cov-design ID" rtl)
          | None, _ -> Ok "model-adapter"
        in
        let base = Filename.remove_extension (Filename.basename stim_path) in
        let dflt k d = match get k with Some v -> v | None -> d in
        let header =
          { run = dflt "cov-run" base; test = dflt "cov-test" base; seed = dflt "cov-seed" "-"; model; design;
            stimulus = Some (dflt "cov-stimulus" (sp "%s@md5:%s" stim_path md5)) }
        in
        let* () = match check_header ~lockstep:true header with Some m -> Error ("--coverage: " ^ m) | None -> Ok () in
        let path = Option.get (get "coverage") in
        let dir = Filename.dirname path in
        let* () = need (not (Sys.file_exists path)) (sp "--coverage %s exists; a coverage file is never overwritten" path) in
        let* () = need (Sys.file_exists dir && Sys.is_directory dir) (sp "--coverage %s: directory %s does not exist" path dir) in
        let* () =
          match check_preds preds with
          | [] -> Ok ()
          | p :: r -> Error (sp "--coverage: predicates: %s%s" p (if r = [] then "" else sp " (+%d more)" (List.length r)))
        in
        Ok (Some (hook ~side:rtl ~pred_shas ~preds ~header ~stim ~path ()))
      in
      res)
