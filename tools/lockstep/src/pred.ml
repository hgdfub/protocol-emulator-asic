(* The bin-predicate interface of the V2 coverage (W4-N hook writer, role 乙, 2026-11-21; contract
   tools/coverage/pred/README.md P.2-P.4 and tools/lockstep/README.md H.8.2, H.8.5). *)
open Modelrun_model

type view = {
  row : int;
  cycle : int option;
  rst : bool;
  v : int;
  m : int;
  op : Model.op option;
  before : (string * Model.field) list Lazy.t;
  after : (string * Model.field) list Lazy.t;
  outputs : Model.outputs;
  get_before : string -> Model.field option;
  get_after : string -> Model.field option;
  dout_preset : int option;
}

type cases = Single | Labels of string list | Dec of int * int | Hex of int * int * int
type pred = { id : string; cases : cases; make : unit -> view -> string list }
type expectation = First of int | Rows of int list | Never
type expect = { stim : string; bin : string; label : string; want : expectation }
type plant = { plant : string; target : string; wrong : unit -> view -> string list }

type batch = {
  batch : string;
  preds : pred list;
  stims : (string * Stim.t Lazy.t) list;
  expects : expect list;
  plants : plant list;
}

let sp = Printf.sprintf
let one = [ "-" ]
let dec n = string_of_int n
let hex ~width n = sp "0x%0*X" width n

let cases_to_string = function
  | Single -> "none"
  | Labels l -> "list:" ^ String.concat "," l
  | Dec (lo, hi) -> sp "range:%d..%d" lo hi
  | Hex (lo, hi, w) -> sp "range:%s..%s" (hex ~width:w lo) (hex ~width:w hi)

let count = function Single -> 1 | Labels l -> List.length l | Dec (lo, hi) | Hex (lo, hi, _) -> max 0 (hi - lo + 1)

let labels = function
  | Single -> one
  | Labels l -> l
  | Dec (lo, hi) -> List.init (max 0 (hi - lo + 1)) (fun i -> dec (lo + i))
  | Hex (lo, hi, w) -> List.init (max 0 (hi - lo + 1)) (fun i -> hex ~width:w (lo + i))

let is_digit c = c >= '0' && c <= '9'
let is_uhex c = is_digit c || (c >= 'A' && c <= 'F')

let index c l =
  match c with
  | Single -> if l = "-" then Some 0 else None
  | Labels ls ->
    let rec go i = function [] -> None | x :: r -> if x = l then Some i else go (i + 1) r in
    go 0 ls
  | Dec (lo, hi) ->
    (* canonical decimal: digits only, no leading zero *)
    if l = "" || not (String.for_all is_digit l) || (String.length l > 1 && l.[0] = '0') then None
    else (match int_of_string_opt l with Some n when n >= lo && n <= hi -> Some (n - lo) | _ -> None)
  | Hex (lo, hi, w) ->
    if String.length l <> w + 2 || String.sub l 0 2 <> "0x" || not (String.for_all is_uhex (String.sub l 2 w)) then None
    else (match int_of_string_opt l with Some n when n >= lo && n <= hi -> Some (n - lo) | _ -> None)

let mem c l = index c l <> None

(* a C.3 word: bytes 0x21-0x7E, at least one *)
let word s = s <> "" && String.for_all (fun ch -> ch >= '\x21' && ch <= '\x7e') s

let check_cases = function
  | Single -> None
  | Labels [] -> Some "list: no label"
  | Labels l -> (
      match List.find_opt (fun s -> not (word s) || String.contains s ',') l with
      | Some s -> Some (sp "list: label %S is not a word without ','" s)
      | None ->
        let rec dup = function a :: (b :: _ as r) -> if a = b then Some a else dup r | _ -> None in
        (match dup (List.sort compare l) with Some d -> Some (sp "list: label %s twice" d) | None -> None))
  | Dec (lo, hi) -> if lo < 0 || lo > hi then Some (sp "range:%d..%d: needs 0 <= LO <= HI" lo hi) else None
  | Hex (lo, hi, w) ->
    if w < 1 || w > 8 then Some (sp "hex range: width %d is not 1..8" w)
    else if lo < 0 || lo > hi || hi >= 1 lsl (4 * w) then Some (sp "hex range 0x%X..0x%X width %d: needs 0 <= LO <= HI < 16^%d" lo hi w w)
    else None

let value_before v n = match v.get_before n with Some (Model.V x) -> Some x | _ -> None
let value_after v n = match v.get_after n with Some (Model.V x) -> Some x | _ -> None
