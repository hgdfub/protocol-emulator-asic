(* ft_cli: freeze-test (tools/ditto/ft/ft.ml; docs/specs/tape.md 13.6), STREAM tapes only.

     ft_cli.exe freeze-test TAPE --registry REG --name NAME --out DIR
   TAPE is a file of tape words (one STREAM tape closed by RECCLOSE), REG the design-ID registry (tape.md 7).
   The tape is replayed on the RTL of this tree. When every checkpoint matches, the new directory DIR receives a
   dune expect test (a dune file and ft_NAME.ml with the tape's words) whose expected text is "all N checkpoints
   match", N being the number of checkpoints in the tape; DIR must be inside the dune workspace for
   "dune runtest DIR" to run it, and must not exist. Otherwise nothing is written.
     exit 0  "FREEZE-TEST WROTE dir=DIR library=ft_NAME tape=TAPE id=0x... words=W cycles=C checkpoints=N expected=..."
     exit 1  one line per checkpoint that does not match, then
             "FREEZE-TEST REFUSED tape=TAPE why=..."; or "FREEZE-TEST UNIMPLEMENTED" (the stub of the red run)
     exit 2  usage *)
module F = Ditto_ft.Ft

let usage () =
  prerr_endline "usage: ft_cli.exe freeze-test TAPE --registry REG --name NAME --out DIR";
  exit 2

let () =
  match Array.to_list Sys.argv with
  | [ _; "freeze-test"; tape; "--registry"; registry_path; "--name"; name; "--out"; out_dir ] -> (
      match F.generate ~tape_path:tape ~registry_path ~name ~out_dir with
      | Ok w ->
        Printf.printf "FREEZE-TEST WROTE dir=%s library=%s tape=%s id=0x%08X words=%d cycles=%d checkpoints=%d expected=%S\n"
          w.F.dir w.F.lib tape w.F.id w.F.n_words w.F.cycles w.F.n_cp (F.canonical w.F.n_cp);
        exit 0
      | Error lines ->
        List.iter print_endline lines;
        Printf.printf "FREEZE-TEST REFUSED tape=%s why=%S\n" tape
          (Printf.sprintf "%d checkpoint(s) of the tape do not match the replay; no test written" (List.length lines));
        exit 1
      | exception F.Refused m ->
        Printf.printf "FREEZE-TEST REFUSED tape=%s why=%S\n" tape m;
        exit 1
      | exception F.Unimplemented ->
        print_endline "FREEZE-TEST UNIMPLEMENTED (stub: nothing replayed, nothing written)";
        exit 1)
  | _ -> usage ()
