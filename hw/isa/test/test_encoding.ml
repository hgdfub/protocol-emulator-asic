(* Tests for hw/isa/encoding.ml against the golden word-class tables generated from the
   encoding panel's oracle (docs/plans/2026-09-29-isa-encoding/enc_final.py). Exit 1 on any
   failure. *)
module E = Protoemu_isa.Encoding

let failures = ref 0

let check name ok detail =
  Printf.printf "%s %s %s\n" (if ok then "PASS" else "FAIL") name detail;
  if not ok then incr failures

let golden file =
  let t = Array.make 65536 "" in
  let ic = open_in file in
  (try
     while true do
       let line = input_line ic in
       if String.length line > 0 && line.[0] <> '#'
       then Scanf.sscanf line "%x %x %s" (fun a b c -> for w = a to b do t.(w) <- c done)
     done
   with End_of_file -> close_in ic);
  t

let class_of ~tw w = match E.decode ~tw w with None -> "ILLEGAL" | Some (c, _) -> c.E.name

let test_tw tw =
  let g = golden (Printf.sprintf "golden_tw%d.rle" tw) in
  let bad = ref 0 and first = ref (-1) in
  for w = 0 to 65535 do
    if class_of ~tw w <> g.(w) then begin
      incr bad;
      if !first < 0 then first := w
    end
  done;
  check (Printf.sprintf "tw%d golden classification" tw) (!bad = 0)
    (Printf.sprintf "(%d mismatches, first 0x%04x)" !bad (max 0 !first));
  let rt_bad = ref 0 and legal = ref 0 in
  for w = 0 to 65535 do
    if g.(w) <> "ILLEGAL" then begin
      incr legal;
      match E.decode ~tw w with
      | None -> incr rt_bad
      | Some (c, f) ->
        (match E.encode ~tw c.E.name f with
         | w' when w' = w -> ()
         | _ -> incr rt_bad
         | exception Invalid_argument _ -> incr rt_bad)
    end
  done;
  check (Printf.sprintf "tw%d decode->encode round trip on every legal word" tw) (!rt_bad = 0 && !legal > 0)
    (Printf.sprintf "(%d of %d legal words fail)" !rt_bad !legal)

let () =
  test_tw 8;
  test_tw 7;
  let used = ref 0 and reserved = ref 0 and illegal = ref 0 in
  for w = 0 to 65535 do
    match E.decode ~tw:8 w with
    | None -> incr illegal
    | Some ({ E.kind = E.Used; _ }, _) -> incr used
    | Some ({ E.kind = E.Reserved; _ }, _) -> incr reserved
  done;
  check "tw8 used/reserved/illegal = 36919/5515/23102" (!used = 36919 && !reserved = 5515 && !illegal = 23102)
    (Printf.sprintf "(%d/%d/%d)" !used !reserved !illegal);
  check "0x0000 (scrubbed SRAM) is ILLEGAL" (E.decode ~tw:8 0x0000 = None) "";
  check "0xFFFF is ILLEGAL" (E.decode ~tw:8 0xFFFF = None) "";
  check "0x2500 is JMP !ALWAYS (canonical NOP)"
    (match E.decode ~tw:8 0x2500 with
     | Some (c, f) -> c.E.name = "JMP" && List.assoc_opt 'c' f = Some 5 && List.assoc_opt 'i' f = Some 1
     | None -> false) "";
  let v1_185 = [ "XZ"; "YZ"; "XNEY"; "P0"; "P1"; "P2"; "P3"; "BITC"; "J"; "K"; "SE0"; "CRCOK"; "STUFFERR";
                 "PKTEOP"; "BAREEOP"; "UNDERRUN"; "OVERRUN"; "TOUT"; "EV0"; "EV1"; "EV2"; "EV3"; "EV4";
                 "EV5"; "EV6"; "EV7" ] in
  let names = List.map (fun i -> if i >= 0 && i < 32 then E.cond_names.(i) else "?") E.jmp_conds in
  check "JMP condition set = the frozen 26 + ALWAYS"
    (List.sort compare names = List.sort compare ("ALWAYS" :: v1_185)) (String.concat "," names);
  (* N2: CFGW is legal only at the firmware-writable addresses 0x00-0x06, 0x08-0x0E (isa.md §2.15.3, §4.16). *)
  let cfgw_legal a g = match E.decode ~tw:8 (0xD000 lor (g lsl 6) lor a) with
    | Some (c, _) -> c.E.name = "CFGW" | None -> false in
  let fw = List.filter (fun a -> cfgw_legal a 0 && cfgw_legal a 1) (List.init 64 Fun.id) in
  check "CFGW legal exactly at 0x00-0x06 and 0x08-0x0E, both registers (28 words)"
    (fw = List.init 7 Fun.id @ List.init 7 (fun i -> i + 8)
     && List.for_all (fun a -> cfgw_legal a 0 = cfgw_legal a 1) (List.init 64 Fun.id))
    (String.concat "," (List.map (Printf.sprintf "%02x") fw));
  check "CFGW PKT_CTL (0x0E) from X is 0xD00E"
    (match E.encode ~tw:8 "CFGW" [ ('g', 0); ('a', 0x0E) ] with w -> w = 0xD00E | exception Invalid_argument _ -> false) "";
  check "encode rejects CFGW to 0x07 and to 0x10 (not firmware-writable)"
    (List.for_all (fun a -> match E.encode ~tw:8 "CFGW" [ ('g', 0); ('a', a) ] with
       | _ -> false | exception Invalid_argument _ -> true) [ 0x07; 0x10 ]) "";
  check "encode rejects an illegal word (JMP with WAIT-only index 0)"
    (match E.encode ~tw:8 "JMP" [ ('i', 0); ('c', 0); ('t', 0) ] with
     | _ -> false
     | exception Invalid_argument _ -> true) "";
  Printf.printf "%s (%d failures)\n" (if !failures = 0 then "ALL PASS" else "SOME FAILED") !failures;
  exit (if !failures = 0 then 0 else 1)
