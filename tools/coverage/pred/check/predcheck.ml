(* predcheck.exe [--bins PATH] [--out DIR] [--model COMMIT] (tools/coverage/pred/README.md P.6): the batch check of
   Covpred.batches. Exit 0 iff "PRED-CHECK RESULT PASS", 1 on FAIL, 2 on a usage error. Written 2026-11-21 by the
   W4-N hook writer (role 乙); role 己 does not change it. *)
let () =
  let bins = ref "model/bins.tsv" and out = ref None and model = ref "-" in
  let usage () =
    prerr_endline "usage: predcheck.exe [--bins PATH] [--out DIR] [--model COMMIT]";
    print_endline "PRED-CHECK RESULT FAIL: usage";
    exit 2
  in
  let rec go = function
    | [] -> ()
    | "--bins" :: p :: r -> bins := p; go r
    | "--out" :: d :: r -> out := Some d; go r
    | "--model" :: c :: r -> model := c; go r
    | _ -> usage ()
  in
  go (List.tl (Array.to_list Sys.argv));
  let ok =
    try Lockstep.Predcheck.run ~bins:!bins ?out:!out ~model:!model ~line:print_endline Covpred.batches
    with e ->
      print_endline ("PRED-CHECK RESULT FAIL: exception " ^ Printexc.to_string e);
      false
  in
  exit (if ok then 0 else 1)
