(* mthru.exe (W4-J, role 乙, 2026-11-22; docs/plans/w4-j/README.md 9, W4 plan 定14): the reference model's throughput.
     mthru.exe idle OUT.stim N   writes a stimulus: one chip reset (Conv.Builder.reset) and N idle rows (R = 0, V = 0,
                                 no OP): the workload of the long-count bins (an idle chip reaching 2^31 or 2^32 cycles)
     mthru.exe run STIM...       per stimulus, Model.step over its rows (a fresh model per pass, passes repeated for at
                                 least 2 s), once with step only and once with step + Model.export per row (what a
                                 lockstep run calls); lines
                                 "THRU model-step|model-step-export stim=<name> rows=<n> passes=<p> cycles=<c>
                                 wall_s=<s> cycles_per_s=<r>"
   Exit 0, or 2 on a bad argument or stimulus. *)
module L = Lockstep
open Modelrun_model

let () =
  match List.tl (Array.to_list Sys.argv) with
  | [ "idle"; out; n ] ->
    let n = match int_of_string_opt n with Some n when n > 0 -> n | _ -> prerr_endline "mthru: N must be > 0"; exit 2 in
    let module B = L.Conv.Builder in
    let b = B.create () in
    B.reset b;
    B.idle b n;
    let t = B.to_stim b in
    L.Stim.write out t;
    Printf.printf "MTHRU idle %s rows=%d\n" out (Array.length t.L.Stim.rows)
  | "run" :: files when files <> [] ->
    List.iter
      (fun f ->
         let t = try L.Stim.read f with L.Stim.Bad m -> prerr_endline ("mthru: " ^ f ^ ": " ^ m); exit 2 in
         let rows = t.L.Stim.rows in
         let n = Array.length rows in
         let pass export =
           let s = Model.create ~build:t.L.Stim.build () in
           Array.iter
             (fun (r : L.Stim.row) ->
                ignore (Model.step s ~rst:(r.L.Stim.rst <> L.Stim.Run) ~v:r.L.Stim.v ?op:r.L.Stim.op ());
                if export then ignore (Model.export s))
             rows
         in
         List.iter
           (fun (kind, export) ->
              let t0 = Unix.gettimeofday () in
              let passes = ref 0 in
              while !passes = 0 || Unix.gettimeofday () -. t0 < 2.0 do pass export; incr passes done;
              let dt = Unix.gettimeofday () -. t0 in
              let c = !passes * n in
              Printf.printf "THRU %s stim=%s rows=%d passes=%d cycles=%d wall_s=%.3f cycles_per_s=%.0f\n%!" kind
                (Filename.remove_extension (Filename.basename f)) n !passes c dt (float_of_int c /. dt))
           [ ("model-step", false); ("model-step-export", true) ])
      files
  | _ ->
    prerr_endline "usage: mthru.exe idle OUT.stim N | mthru.exe run STIM...";
    exit 2
