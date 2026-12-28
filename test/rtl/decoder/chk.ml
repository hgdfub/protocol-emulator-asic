(* Assertion helper of the W4-B tests (same output format as test/rtl/check.ml). *)
let failures = ref 0
let checks = ref 0
let test_name = ref "?"

let start name =
  test_name := name;
  Printf.printf "== %s\n%!" name

let check cond fmt =
  incr checks;
  if cond
  then Printf.ikfprintf (fun () -> ()) () fmt
  else
    Printf.ksprintf
      (fun msg ->
        incr failures;
        if !failures <= 25 then Printf.printf "ASSERT FAIL: %s\n%!" msg)
      fmt

(* stimulus-strength check: a green run must have exercised the named situation *)
let covered name count =
  check (count > 0) "coverage: %s never happened (stimulus too weak)" name;
  Printf.printf "   cover %-52s %d\n%!" name count

let finish () =
  Printf.printf "RESULT %s: checks=%d failures=%d %s\n%!" !test_name !checks !failures
    (if !failures = 0 then "PASS" else "FAIL");
  exit (if !failures = 0 then 0 else 1)

(* the planted-defect argument: none or "good" -> None *)
let variant_arg ~known =
  match Sys.argv with
  | [| _ |] | [| _; "good" |] -> None
  | [| _; v |] when List.mem v known -> Some v
  | _ ->
    Printf.eprintf "usage: %s [good|%s]\n" Sys.argv.(0) (String.concat "|" known);
    exit 2

(* run [f]; an exception is a failed assertion (so a crash is red, never green) *)
let guard what f =
  match f () with
  | () -> ()
  | exception e -> check false "%s: exception %s" what (Printexc.to_string e)
