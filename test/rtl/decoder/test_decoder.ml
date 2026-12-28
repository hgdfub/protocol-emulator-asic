(* W4-B: the RTL decoder generated from hw/isa (hw/rtl/decoder.ml) against Encoding.decode, by Cyclesim over
   all 65,536 words at TW = 8 and TW = 7 (hw/README.md section 11.3; 03s §12.6).
     a word that decode puts in a Used row: illegal = 0, used_<row> = 1, every other used_* = 0, and every
       f_<row>_<letter> equal to decode's field value;
     every other word (a Reserved row or no row): illegal = 1 and every used_* = 0.
   This proves the generator only (common mode with the module, isa §5.9 blind spot).
   usage: test_decoder.exe [good|mask_bit|slice|reserved_legal|cfgw07|jmp4]
   Planted defects (must FAIL): layouts given to Decoder.circuit by this test
     mask_bit        the CTL row's fixed bit 5 dropped from its mask (an MBZ bit not checked)
     slice           ALU's field p taken one bit lower
     reserved_legal  every reserved row marked Used
     cfgw07          CFGW predicate Mem ('a', 0x07 :: cfgw_fw)
     jmp4            JMP predicate c >= 4 *)
open Hardcaml
module E = Protoemu_isa.Encoding
module D = Protoemu_rtl.Decoder

let known = [ "mask_bit"; "slice"; "reserved_legal"; "cfgw07"; "jmp4" ]

let corrupt variant (layout : E.row list) : E.row list =
  List.map
    (fun (r : E.row) ->
      match variant, r.E.cls.E.name with
      | Some "mask_bit", "CTL" -> { r with E.mask = r.E.mask land lnot (1 lsl 5) }
      | Some "slice", "ALU" ->
        { r with
          E.field_pos =
            List.map (fun (c, (msb, w)) -> if c = 'p' then c, (msb - 1, w) else c, (msb, w)) r.E.field_pos
        }
      | Some "reserved_legal", _ -> { r with E.cls = { r.E.cls with E.kind = E.Used } }
      | Some "cfgw07", "CFGW" -> { r with E.pred = E.Mem ('a', 0x07 :: E.cfgw_fw) }
      | Some "jmp4", "JMP" -> { r with E.pred = E.Cmp (E.Ge, 'c', E.Dec 4) }
      | _ -> r)
    layout

let run_tw variant tw =
  let layout = corrupt variant (E.layout ~tw) in
  let circuit = D.circuit ~layout ~tw () in
  let sim = Cyclesim.create circuit in
  let d = Cyclesim.in_port sim "d" in
  let outs = Cyclesim.outputs sim in
  let port n = List.assoc_opt n outs in
  let used_ports =
    List.filter (fun (n, _) -> String.length n > 5 && String.sub n 0 5 = "used_") outs
  in
  let illegal = match port "illegal" with Some p -> p | None -> failwith "no output port illegal" in
  let lc = D.port_name in
  let bad_illegal = ref 0 and first_illegal = ref (-1) in
  let bad_onehot = ref 0 and first_onehot = ref (-1) in
  let bad_field = ref 0 and first_field = ref "" in
  let n_used = ref 0 and n_reserved = ref 0 and n_none = ref 0 in
  let per_row = Hashtbl.create 32 in
  let note r w = if !r < 0 then r := w in
  for w = 0 to 0xFFFF do
    d := Bits.of_int ~width:16 w;
    Cyclesim.cycle sim;
    let ill = Bits.to_int !illegal in
    let hot = List.filter (fun (_, p) -> Bits.to_int !p <> 0) used_ports |> List.map fst in
    match E.decode ~tw w with
    | Some ({ E.kind = E.Used; name; _ }, fields) ->
      incr n_used;
      Hashtbl.replace per_row name (1 + Option.value ~default:0 (Hashtbl.find_opt per_row name));
      if ill <> 0 then (incr bad_illegal; note first_illegal w);
      if hot <> [ "used_" ^ lc name ] then (incr bad_onehot; note first_onehot w);
      List.iter
        (fun (f, v) ->
          let pn = Printf.sprintf "f_%s_%c" (lc name) f in
          match port pn with
          | Some p when Bits.to_int !p = v -> ()
          | Some p ->
            incr bad_field;
            if !first_field = "" then first_field := Printf.sprintf "0x%04x %s = %d, decode %d" w pn (Bits.to_int !p) v
          | None ->
            incr bad_field;
            if !first_field = "" then first_field := Printf.sprintf "0x%04x %s: no such output" w pn)
        fields
    | Some ({ E.kind = E.Reserved; _ }, _) | None ->
      (match E.decode ~tw w with Some _ -> incr n_reserved | None -> incr n_none);
      if ill <> 1 then (incr bad_illegal; note first_illegal w);
      if hot <> [] then (incr bad_onehot; note first_onehot w)
  done;
  Chk.check (!bad_illegal = 0) "tw%d illegal-detection: %d words disagree with decode (first 0x%04x)" tw
    !bad_illegal (max 0 !first_illegal);
  Chk.check (!bad_onehot = 0) "tw%d row one-hot: %d words disagree with decode (first 0x%04x)" tw !bad_onehot
    (max 0 !first_onehot);
  Chk.check (!bad_field = 0) "tw%d fields: %d field values disagree with decode (first %s)" tw !bad_field
    !first_field;
  Printf.printf "   tw%d: used %d, reserved %d, in no row %d; illegal-detection %d, one-hot %d, field %d mismatches\n%!"
    tw !n_used !n_reserved !n_none !bad_illegal !bad_onehot !bad_field;
  List.iter
    (fun (r : E.row) ->
      if r.E.cls.E.kind = E.Used
      then
        Chk.covered (Printf.sprintf "tw%d words in %s" tw r.E.cls.E.name)
          (Option.value ~default:0 (Hashtbl.find_opt per_row r.E.cls.E.name)))
    (E.layout ~tw);
  Chk.covered (Printf.sprintf "tw%d illegal words" tw) (!n_reserved + !n_none);
  Chk.check (List.length used_ports = List.length (List.filter (fun (r : E.row) -> r.E.cls.E.kind = E.Used) layout))
    "tw%d: %d used_* outputs for %d used rows" tw (List.length used_ports)
    (List.length (List.filter (fun (r : E.row) -> r.E.cls.E.kind = E.Used) layout))

let () =
  let variant = Chk.variant_arg ~known in
  Chk.start
    (match variant with None -> "test_decoder" | Some v -> "test_decoder " ^ v);
  List.iter (fun tw -> Chk.guard (Printf.sprintf "tw%d" tw) (fun () -> run_tw variant tw)) [ 8; 7 ];
  Chk.finish ()
