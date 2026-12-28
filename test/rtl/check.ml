(* Minimal assertion helper for the Cyclesim tests (copied from the P0-3 spike's test/check.ml). *)
open! Base

let failures = ref 0
let checks = ref 0
let test_name = ref "?"

let start name =
  test_name := name;
  Stdio.printf "== %s\n%!" name
;;

let check cond fmt =
  Int.incr checks;
  if cond
  then Stdlib.Printf.ikfprintf (fun () -> ()) () fmt
  else
    Stdlib.Printf.ksprintf
      (fun msg ->
        Int.incr failures;
        if !failures <= 25 then Stdio.printf "ASSERT FAIL: %s\n%!" msg)
      fmt
;;

(* stimulus-strength check: a green run must have exercised the named situation *)
let covered name count =
  check (count > 0) "coverage: %s never happened (stimulus too weak)" name;
  Stdio.printf "   cover %-44s %d\n%!" name count
;;

let finish () =
  Stdio.printf
    "RESULT %s: checks=%d failures=%d %s\n%!"
    !test_name
    !checks
    !failures
    (if !failures = 0 then "PASS" else "FAIL");
  Stdlib.exit (if !failures = 0 then 0 else 1)
;;

(* the planted-defect argument of a test executable: none or "good" -> None *)
let variant_arg ~known =
  match Stdlib.Sys.argv with
  | [| _ |] | [| _; "good" |] -> None
  | [| _; v |] when List.mem known v ~equal:String.equal -> Some v
  | _ ->
    Stdio.eprintf "usage: %s [good|%s]\n" Stdlib.Sys.argv.(0) (String.concat ~sep:"|" known);
    Stdlib.exit 2
;;
