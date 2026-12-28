(* The fault hook (README H.6 table). W4-C fix 2026-11-19: model-add, model-rename, model-dup (rule 9 at run level). *)
open Modelrun_model

type rows = { lo : int; hi : int option }

type t =
  | Flip of string * int * rows
  | Add of string * int * rows
  | Set of string * int * rows
  | Fifo_tail of int * string
  | Drop_op of int
  | V_flip of int * int
  | Map_swap of string * string
  | Map_drop of string
  | Extra_reg of string
  | Rtl_build of string
  | Model_invalid of rows
  | Model_x of string * rows
  | Model_set of string * int * rows
  | Model_drop of string * rows
  | Model_add of string * int * rows
  | Model_rename of string * string * rows
  | Model_dup of string * int option * rows

let sp = Printf.sprintf
let all_rows = { lo = 0; hi = None }
let covers r k = k >= r.lo && match r.hi with None -> true | Some h -> k <= h

let rows_to_string r =
  if r = all_rows then "" else match r.hi with None -> sp "@%d-" r.lo | Some h when h = r.lo -> sp "@%d" r.lo | Some h -> sp "@%d-%d" r.lo h

let to_string = function
  | Flip (n, b, r) -> sp "flip:%s:%d%s" n b (rows_to_string r)
  | Add (n, d, r) -> sp "add:%s:%d%s" n d (rows_to_string r)
  | Set (n, v, r) -> sp "set:%s:%d%s" n v (rows_to_string r)
  | Fifo_tail (c, f) -> sp "fifo-tail:%d:%s" c f
  | Drop_op k -> sp "drop-op@%d" k
  | V_flip (b, k) -> sp "v-flip:%d@%d" b k
  | Map_swap (a, b) -> sp "map-swap:%s:%s" a b
  | Map_drop a -> sp "map-drop:%s" a
  | Extra_reg n -> sp "extra-reg:%s" n
  | Rtl_build kv -> sp "rtl-build:%s" kv
  | Model_invalid r -> sp "model-invalid%s" (rows_to_string r)
  | Model_x (i, r) -> sp "model-x:%s%s" i (rows_to_string r)
  | Model_set (i, v, r) -> sp "model-set:%s:%d%s" i v (rows_to_string r)
  | Model_drop (i, r) -> sp "model-drop:%s%s" i (rows_to_string r)
  | Model_add (n, v, r) -> sp "model-add:%s:%d%s" n v (rows_to_string r)
  | Model_rename (i, n, r) -> sp "model-rename:%s:%s%s" i n (rows_to_string r)
  | Model_dup (i, None, r) -> sp "model-dup:%s%s" i (rows_to_string r)
  | Model_dup (i, Some v, r) -> sp "model-dup:%s:%d%s" i v (rows_to_string r)

let of_string spec =
  let fail fmt = Printf.ksprintf (fun m -> failwith (sp "%s: %s" spec m)) fmt in
  let nat what s = match int_of_string_opt s with Some x when x >= 0 && s <> "" && s.[0] <> '-' && s.[0] <> '+' -> x | _ -> fail "%s %S is not a number >= 0" what s in
  let int what s = match int_of_string_opt s with Some x -> x | None -> fail "%s %S is not a number" what s in
  let body, rows =
    match String.rindex_opt spec '@' with
    | None -> (spec, None)
    | Some i ->
      let r = String.sub spec (i + 1) (String.length spec - i - 1) in
      let rows =
        match String.index_opt r '-' with
        | None -> let k = nat "row" r in { lo = k; hi = Some k }
        | Some j ->
          let a = String.sub r 0 j and b = String.sub r (j + 1) (String.length r - j - 1) in
          let lo = nat "row" a in
          if b = "" then { lo; hi = None }
          else
            let hi = nat "row" b in
            if hi < lo then fail "rows %d-%d: the end is before the start" lo hi;
            { lo; hi = Some hi }
      in
      (String.sub spec 0 i, Some rows)
  in
  let rows_or_all () = Option.value ~default:all_rows rows in
  let one_row () = match rows with Some { lo; hi = Some h } when h = lo -> lo | _ -> fail "needs one row @K" in
  let no_rows () = if rows <> None then fail "takes no rows" in
  let nonempty what s = if s = "" then fail "empty %s" what; s in
  match String.split_on_char ':' body with
  | [ "flip"; n; b ] -> let b = nat "bit" b in if b > 62 then fail "bit %d" b; Flip (nonempty "node" n, b, rows_or_all ())
  | [ "add"; n; d ] -> Add (nonempty "node" n, int "delta" d, rows_or_all ())
  | [ "set"; n; v ] -> Set (nonempty "node" n, int "value" v, rows_or_all ())
  | [ "fifo-tail"; c; f ] ->
    no_rows ();
    let c = nat "core" c in
    if c > 2 then fail "core %d" c;
    if f <> "TXF" && f <> "RXF" then fail "TXF or RXF";
    Fifo_tail (c, f)
  | [ "drop-op" ] -> Drop_op (one_row ())
  | [ "v-flip"; b ] -> let b = nat "bit" b in if b > 12 then fail "bit %d: V has 13 bits" b; V_flip (b, one_row ())
  | [ "map-swap"; a; b ] -> no_rows (); Map_swap (nonempty "item" a, nonempty "item" b)
  | [ "map-drop"; a ] -> no_rows (); Map_drop (nonempty "item" a)
  | [ "extra-reg"; n ] -> no_rows (); Extra_reg (nonempty "name" n)
  | [ "rtl-build"; kv ] ->
    no_rows ();
    (try ignore (Stim.edit_build Stim.w4w5_build kv) with Stim.Bad m -> fail "%s" m);
    Rtl_build kv
  | [ "model-invalid" ] -> Model_invalid (rows_or_all ())
  | [ "model-x"; i ] -> Model_x (nonempty "item" i, rows_or_all ())
  | [ "model-set"; i; v ] -> Model_set (nonempty "item" i, int "value" v, rows_or_all ())
  | [ "model-drop"; i ] -> Model_drop (nonempty "item" i, rows_or_all ())
  | [ "model-add"; n; v ] -> Model_add (nonempty "name" n, int "value" v, rows_or_all ())
  | [ "model-rename"; i; n ] ->
    let i = nonempty "item" i and n = nonempty "name" n in
    if i = n then fail "renames %s to itself" i;
    Model_rename (i, n, rows_or_all ())
  | [ "model-dup"; i ] -> Model_dup (nonempty "item" i, None, rows_or_all ())
  | [ "model-dup"; i; v ] -> Model_dup (nonempty "item" i, Some (int "value" v), rows_or_all ())
  | _ -> fail "unknown fault (README H.6 table)"

let apply_mapping faults m =
  List.fold_left
    (fun m f -> match f with Map_swap (a, b) -> Mapping.swap m a b | Map_drop a -> Mapping.drop m a | _ -> m)
    m faults

let rtl_build faults b =
  List.fold_left
    (fun b f -> match f with Rtl_build kv -> (try Stim.edit_build b kv with Stim.Bad m -> failwith ("rtl-build: " ^ m)) | _ -> b)
    b faults

let model_invalid faults k = List.exists (function Model_invalid r -> covers r k | _ -> false) faults

let model_export faults ~row ex =
  List.fold_left
    (fun ex f ->
       match f with
       | Model_x (i, r) when covers r row -> List.map (fun (n, v) -> if n = i then (n, Model.X) else (n, v)) ex
       | Model_set (i, x, r) when covers r row -> List.map (fun (n, v) -> if n = i then (n, Model.V x) else (n, v)) ex
       | Model_drop (i, r) when covers r row -> List.filter (fun (n, _) -> n <> i) ex
       | Model_add (n, x, r) when covers r row -> ex @ [ (n, Model.V x) ]
       | Model_rename (i, n, r) when covers r row -> List.map (fun (m, v) -> if m = i then (n, v) else (m, v)) ex
       | Model_dup (i, x, r) when covers r row ->
         List.concat_map (fun (m, v) -> if m = i then [ (m, v); (m, match x with Some y -> Model.V y | None -> v) ] else [ (m, v) ]) ex
       | _ -> ex)
    ex faults

let wrap faults ~(mapping : Mapping.t) (rtl : Rtl.t) : Rtl.t =
  if faults = [] then rtl
  else
    let row = ref 0 in
    let read_fault name v =
      List.fold_left
        (fun v f ->
           match f, v with
           | Flip (n, b, r), Some x when n = name && covers r !row -> Some (x lxor (1 lsl b))
           | Add (n, d, r), Some x when n = name && covers r !row -> Some (x + d)
           | Set (n, x, r), _ when n = name && covers r !row -> Some x
           | _ -> v)
        v faults
    in
    let extra = List.filter_map (function Extra_reg n -> Some n | _ -> None) faults in
    let tails =
      List.filter_map
        (function
          | Fifo_tail (c, f) -> (
              match Mapping.find mapping (sp "core%d.%s" c f), Mapping.find mapping (sp "core%d.%s.COUNT" c f) with
              | Some (Mapping.Fifo (mem, rd)), Some cnt_src -> Some (mem, rd, cnt_src)
              | _ -> failwith (sp "fifo-tail:%d:%s: the mapping has no fifo row and count row for it" c f))
          | _ -> None)
        faults
    in
    let read_post n = if List.mem n extra then Some 0 else read_fault n (rtl.Rtl.read_post n) in
    let read_mem n a =
      let raw =
        match List.find_opt (fun (mem, _, _) -> mem = n) tails with
        | None -> rtl.Rtl.read_mem n a
        | Some (mem, rd, cnt_src) -> (
            let count = match cnt_src with Mapping.Node c -> rtl.Rtl.read_post c | _ -> None in
            match rtl.Rtl.read_post rd, count, rtl.Rtl.mem_size mem with
            | Some rdv, Some cnt, Some size when size > 0 ->
              let k = ((a - rdv) mod size + size) mod size in
              if k < cnt then rtl.Rtl.read_mem mem (((rdv + cnt - 1 - k) mod size + size) mod size) else rtl.Rtl.read_mem mem a
            | _ -> rtl.Rtl.read_mem mem a)
      in
      (* a register-array storage (MAPPING.md section 3): word a is also register MEM_<a>, which read faults may name *)
      match Mapping.reg_array n with
      | Some _ -> read_fault (Mapping.reg_array_name n a) (read_fault n raw)
      | None -> read_fault n raw
    in
    { rtl with
      Rtl.registers = rtl.Rtl.registers @ extra;
      resolves = (fun n -> List.mem n extra || rtl.Rtl.resolves n);
      width = (fun n -> if List.mem n extra then Some 1 else rtl.Rtl.width n);
      apply =
        (fun ~row:k ~rst ~first ~m ~op ->
           row := k;
           let op = if List.mem (Drop_op k) faults then None else op in
           let m = List.fold_left (fun m f -> match f with V_flip (b, r) when r = k -> m lxor (1 lsl b) | _ -> m) m faults in
           rtl.Rtl.apply ~row:k ~rst ~first ~m ~op);
      read_pre = (fun n -> if List.mem n extra then Some 0 else read_fault n (rtl.Rtl.read_pre n));
      read_post;
      read_mem }
