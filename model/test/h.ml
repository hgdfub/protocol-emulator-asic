(* Test harness: a tiny runner plus helpers that drive the model through its step interface only. *)
open Protoemu_model
module M = Model

let results : (string * string option) list ref = ref []

exception Check of string

let eq what got want =
  if got <> want then raise (Check (Printf.sprintf "%s: got %d (0x%X), want %d (0x%X)" what got got want want))

let eqb what got want =
  if got <> want then raise (Check (Printf.sprintf "%s: got %b, want %b" what got want))

let eqs what got want =
  if got <> want then raise (Check (Printf.sprintf "%s: got %s, want %s" what got want))

let ok what cond = if not cond then raise (Check what)

let test name f =
  let r =
    try f (); None with
    | Check m -> Some m
    | M.Not_modelled m -> Some ("Not_modelled: " ^ m)
    | e -> Some ("exception " ^ Printexc.to_string e)
  in
  results := (name, r) :: !results

let report () =
  let l = List.rev !results in
  List.iter (function
    | n, None -> Printf.printf "PASS %s\n" n
    | n, Some m -> Printf.printf "FAIL %s: %s\n" n m) l;
  let f = List.length (List.filter (fun (_, r) -> r <> None) l) in
  Printf.printf "SUMMARY: %d tests, %d passed, %d failed\n" (List.length l) (List.length l - f) f;
  if f > 0 then exit 1

(* ---- OP constructors (isa A.8) ---- *)
let wprog core pc w = { M.typ = 0; addr = (core lsl 8) lor pc; data = w }
let wcfg unit a d = { M.typ = 1; addr = (unit lsl 8) lor a; data = d }
let ctrl unit sub = { M.typ = 2; addr = (unit lsl 8) lor sub; data = 0 }
let push core w = { M.typ = 3; addr = core lsl 8; data = w }
let pop core = { M.typ = 4; addr = core lsl 8; data = 0 }
let wevt ~set ~clr = { M.typ = 5; addr = 0; data = (clr lsl 8) lor set }
let wreg unit idx d = { M.typ = 6; addr = (unit lsl 8) lor idx; data = d }
let start c = ctrl c 1
let stop c = ctrl c 2
let stepop c = ctrl c 3
let creset c = ctrl c 4
let mode_drive c = ctrl c 5
let mode_shadow c = ctrl c 6
let clear_latch = ctrl 3 1

(* ---- simulation helpers ---- *)
(* V as a function of the cycle counter n(c) *)
let vfun : (int -> int) ref = ref (fun _ -> 0)

let last_out : M.outputs option ref = ref None

let step ?op s =
  let v = !vfun s.M.counter in
  let o = M.step s ~v ?op () in
  last_out := Some o;
  o

let idle s n = for _ = 1 to n do ignore (step s) done

let goto s n =
  if s.M.counter > n then raise (Check (Printf.sprintf "goto %d: already at %d" n s.M.counter));
  while s.M.counter < n do ignore (step s) done

let core s i = s.M.cores.(i)

(* fresh chip: one cycle with rst_sync asserted, then the cycle counter is 0 in R *)
let fresh ?build () =
  vfun := (fun _ -> 0);
  let s = M.create ?build () in
  ignore (M.step s ~rst:true ());
  s

(* reset, wait out the scrub, load programs, apply configuration; returns at the first cycle after
   the last setup OP; every OP is one cycle *)
let setup ?build ?(progs = []) ?(ops = []) () =
  let s = fresh ?build () in
  goto s 256;
  List.iter (fun (c, ws) -> List.iteri (fun i w -> ignore (step s ~op:(wprog c i w))) ws) progs;
  List.iter (fun o -> ignore (step s ~op:o)) ops;
  s

(* issue START of core c in the current cycle h; returns h *)
let start_core s c =
  let h = s.M.counter in
  ignore (step s ~op:(start c));
  h

let ru = function M.Halted -> "HALTED" | M.Fetch -> "FETCH" | M.Run -> "RUN"
