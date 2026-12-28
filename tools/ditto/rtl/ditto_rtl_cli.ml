(* ditto_rtl_cli: the RTL replay of W6-C2 (docs/plans/w6-c2/README.md §2-§4). Judge: self-model.
     ditto_rtl_cli.exe replay TAPE --registry REG --ref REFPADS --cfg0 HEX [--family default|spi-fast]
                                [--standin good|comb_read|ren_no_hold|no_write_through] [--seed N]
                                [--flip NAME:BIT:CYCLE] [--vcd FILE] [--period NS]
     ditto_rtl_cli.exe boot3 [--kstep K] [--cont N]
     ditto_rtl_cli.exe id
   replay prints detail lines and, last, "R1REPLAY RESULT PASS|MISMATCH|FAIL|REFUSED|UNIMPLEMENTED ... judge=self-model";
   exit 0 only for PASS, 1 otherwise, 2 on a usage error. boot3 prints "BOOT3 RESULT PASS|FAIL ..."; exit 0 iff PASS. *)
module R = Ditto_rtl.Rreplay

let sp = Printf.sprintf

let usage () =
  prerr_endline
    "usage: ditto_rtl_cli.exe replay TAPE --registry REG --ref REFPADS --cfg0 HEX [--family F] [--standin V] [--seed N] [--flip NAME:BIT:CYCLE] [--vcd FILE] [--period NS]\n       ditto_rtl_cli.exe boot3 [--kstep K] [--cont N]\n       ditto_rtl_cli.exe id";
  exit 2

let rec opts acc = function
  | k :: v :: rest when String.length k > 2 && String.sub k 0 2 = "--" -> opts ((k, v) :: acc) rest
  | [] -> acc
  | x :: _ -> prerr_endline ("unexpected argument " ^ x); usage ()

let int_opt o k d = match List.assoc_opt k o with Some v -> (match int_of_string_opt v with Some x -> x | None -> usage ()) | None -> d

let () =
  match Array.to_list Sys.argv |> List.tl with
  | [ "id" ] -> Printf.printf "DITTO-RTL design-id 0x%08X stub=%b\n" R.compiled_id R.stub
  | "boot3" :: rest ->
    let o = opts [] rest in
    let ok, lines = R.boot3 ~kstep:(int_opt o "--kstep" 5000) ~n_cont:(int_opt o "--cont" 400) () in
    List.iter print_endline lines;
    exit (if ok then 0 else 1)
  | "replay" :: tape :: rest ->
    let o = opts [] rest in
    let get k = List.assoc_opt k o in
    let need k = match get k with Some v -> v | None -> prerr_endline ("missing " ^ k); usage () in
    let cfg0 = match int_of_string_opt (need "--cfg0") with Some x -> x | None -> usage () in
    let flip =
      match get "--flip" with
      | None -> None
      | Some s -> (
          match String.split_on_char ':' s with
          | [ n; b; c ] -> (
              match int_of_string_opt b, int_of_string_opt c with
              | Some b, Some c -> Some { R.f_name = n; f_bit = b; f_cycle = c }
              | _ -> usage ())
          | _ -> usage ())
    in
    let res =
      try
        R.replay ?standin:(get "--standin") ?seed:(Option.map int_of_string (get "--seed")) ?flip ?vcd:(get "--vcd")
          ?period_ns:(Option.map int_of_string (get "--period")) ~tape_path:tape ~registry_path:(need "--registry")
          ~ref_path:(need "--ref") ~cfg0 ~family:(Option.value (get "--family") ~default:"default") ()
      with R.Refused m ->
        { R.verdict = "REFUSED"; detail = [ "refused: " ^ m ];
          summary = sp "R1REPLAY RESULT REFUSED tape=%s why=%S judge=self-model" tape m }
    in
    List.iter print_endline res.R.detail;
    print_endline res.R.summary;
    exit (if res.R.verdict = "PASS" then 0 else 1)
  | _ -> usage ()
