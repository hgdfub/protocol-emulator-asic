(* The isa §5.11 checks, run on the encoding module (the source of the regenerated §5.2 table), at TW = 8
   and TW = 7 (hw/README.md section 12 (b)). Positions and sets are written here from the isa text (§5.1,
   §5.6, §5.11), independently of the module. Prints "CHECK511 PASS|FAIL <check>" per check and
   "CHECK511 RESULT PASS|FAIL"; exit 0 iff every check passes. *)
module E = Protoemu_isa.Encoding

let failures = ref 0

let report ok name detail =
  Printf.printf "CHECK511 %s %s%s\n" (if ok then "PASS" else "FAIL") name (if detail = "" then "" else ": " ^ detail);
  if not ok then incr failures

let guard name f = match f () with () -> () | exception e -> report false name ("exception " ^ Printexc.to_string e)

(* mask, value and field positions as the pattern string gives them *)
let from_pattern p =
  let mask = ref 0 and value = ref 0 and fields = ref [] in
  String.iteri
    (fun i ch ->
      let b = 15 - i in
      match ch with
      | '0' -> mask := !mask lor (1 lsl b)
      | '1' -> mask := !mask lor (1 lsl b); value := !value lor (1 lsl b)
      | _ -> fields := (ch, b) :: !fields)
    p;
  let letters = List.sort_uniq compare (List.map fst !fields) in
  let pos =
    List.map
      (fun l ->
        let bits = List.filter_map (fun (c, b) -> if c = l then Some b else None) !fields in
        let msb = List.fold_left max (-1) bits and lsb = List.fold_left min 16 bits in
        l, (msb, lsb, List.length bits))
      letters
  in
  !mask, !value, pos

let check_tw tw =
  let layout = E.layout ~tw in
  let t = Printf.sprintf "tw%d" tw in
  (* 1. patterns and the exported layout *)
  guard (t ^ " patterns and layout") (fun () ->
      let bad =
        List.filter_map
          (fun (r : E.row) ->
            let p = r.E.cls.E.pattern in
            let ok_chars = String.length p = 16 && String.for_all (fun c -> c = '0' || c = '1' || (c >= 'a' && c <= 'z')) p in
            if not ok_chars then Some (r.E.cls.E.name ^ " pattern")
            else
              let mask, value, pos = from_pattern p in
              let contiguous = List.for_all (fun (_, (msb, lsb, n)) -> msb - lsb + 1 = n) pos in
              let order l = List.sort compare l in
              let same_fields =
                order (List.map (fun (c, (msb, _, n)) -> c, (msb, n)) pos) = order r.E.field_pos
                && List.map fst r.E.field_pos
                   = List.map fst (List.sort (fun (_, (a, _)) (_, (b, _)) -> compare b a) r.E.field_pos)
              in
              if not contiguous then Some (r.E.cls.E.name ^ " non-contiguous field")
              else if mask <> r.E.mask || value <> r.E.value then Some (r.E.cls.E.name ^ " mask/value")
              else if not same_fields then Some (r.E.cls.E.name ^ " field_pos")
              else None)
          layout
      in
      report (bad = [] && List.length layout = 34) (t ^ " 34 rows, 16-char patterns, contiguous fields, layout = pattern")
        (String.concat ", " bad));
  (* 2. fixed field positions of isa §5.1 *)
  guard (t ^ " fixed positions") (fun () ->
      let want =
        List.map (fun n -> n, [ 'i', (13, 1); 'c', (12, 5) ]) [ "JMP"; "WAIT"; "WAIT.rsvTR2"; "INBC"; "INBC.rsv"; "ASSERT" ]
        @ List.map (fun n -> n, [ 't', (tw - 1, tw) ]) [ "JMP"; "DJNZ"; "DJNZ.Y"; "CALL" ]
        @ List.map (fun n -> n, [ 'e', (4, 1); 's', (3, 4) ]) [ "OUTB"; "INB"; "INBC"; "PULLPUSH" ]
        @ List.map (fun n -> n, [ 'm', (7, 4); 'v', (3, 4) ]) [ "SETV"; "SETD"; "SETX" ]
      in
      let bad =
        List.concat_map
          (fun (n, l) ->
            let r = E.row ~tw n in
            List.filter_map
              (fun (f, p) -> if List.assoc_opt f r.E.field_pos = Some p then None else Some (Printf.sprintf "%s.%c" n f))
              l)
          want
      in
      report (bad = []) (t ^ " fixed positions of isa 5.1 (condition, target, side-set, SET)") (String.concat ", " bad));
  (* 3-7 over all words *)
  guard (t ^ " exhaustive") (fun () ->
      let member (r : E.row) w = w land r.E.mask = r.E.value && E.eval r.E.pred (E.fields_of r w) in
      let two = ref 0 and first_two = ref "" in
      let used = ref 0 and reserved = ref 0 and illegal = ref 0 in
      let conds = Hashtbl.create 8 in
      let cfgw = ref [] in
      let free = Array.make 65536 false in
      for w = 0 to 0xFFFF do
        let rows = List.filter (fun r -> member r w) layout in
        (match rows with
         | _ :: _ :: _ ->
           incr two;
           if !first_two = "" then first_two := Printf.sprintf "0x%04x in %s" w (String.concat " and " (List.map (fun (r : E.row) -> r.E.cls.E.name) rows))
         | _ -> ());
        match rows with
        | r :: _ when r.E.cls.E.kind = E.Used ->
          incr used;
          let name = r.E.cls.E.name in
          if List.mem name [ "JMP"; "INBC"; "ASSERT"; "WAIT" ]
          then Hashtbl.replace conds (name, (w lsr 8) land 31) ();
          if name = "CFGW" then cfgw := w :: !cfgw
        | _ :: _ -> incr reserved
        | [] -> incr illegal; free.(w) <- true
      done;
      report (!two = 0) (t ^ " no word in two rows") (Printf.sprintf "%d words, first %s" !two !first_two);
      let set name = List.filter (fun c -> Hashtbl.mem conds (name, c)) (List.init 32 Fun.id) in
      let r527 = List.init 27 (fun i -> i + 5) in
      report
        (set "JMP" = r527 && set "INBC" = r527 && set "ASSERT" = r527 && set "WAIT" = List.init 32 Fun.id)
        (t ^ " legal condition indices 5-31 in JMP, INBC, ASSERT; 0-31 in WAIT") "";
      let is_legal w = (not free.(w)) && (match List.filter (fun r -> member r w) layout with r :: _ -> r.E.cls.E.kind = E.Used | [] -> false) in
      let nop =
        match List.filter (fun r -> member r 0x2500) layout with
        | [ r ] -> r.E.cls.E.name = "JMP" && List.assoc 'c' (E.fields_of r 0x2500) = 5 && List.assoc 'i' (E.fields_of r 0x2500) = 1
        | _ -> false
      in
      report ((not (is_legal 0x0000)) && (not (is_legal 0xFFFF)) && nop) (t ^ " 0x0000, 0xFFFF illegal; 0x2500 = JMP i=1 c=5") "";
      let want_cfgw =
        List.sort compare
          (List.concat_map (fun a -> [ 0xD000 lor a; 0xD040 lor a ]) (List.init 7 Fun.id @ List.init 7 (fun i -> i + 8)))
      in
      report (List.sort compare !cfgw = want_cfgw) (t ^ " CFGW legal exactly at a = 0x00-0x06, 0x08-0x0E, g = 0, 1 (28)")
        (Printf.sprintf "%d legal CFGW words" (List.length !cfgw));
      let want = if tw = 8 then 36919, 5515, 23102 else 29879, 5259, 30398 in
      report ((!used, !reserved, !illegal) = want) (t ^ " used/reserved/illegal counts of isa 5.6")
        (Printf.sprintf "%d/%d/%d" !used !reserved !illegal);
      if tw = 8
      then (
        (* maximal aligned all-illegal blocks of 2^k words, k >= 8 *)
        let all_free base k =
          let ok = ref true in
          for w = base to base + (1 lsl k) - 1 do if not free.(w) then ok := false done;
          !ok
        in
        let cubes = ref [] in
        for k = 8 to 16 do
          for j = 0 to (65536 lsr k) - 1 do
            let base = j lsl k in
            if all_free base k && (k = 16 || not (all_free (base land lnot ((1 lsl (k + 1)) - 1)) (k + 1)))
            then cubes := (base, k) :: !cubes
          done
        done;
        let got = List.sort compare !cubes in
        let want = [ 0x0000, 10; 0x0400, 8; 0x2000, 10; 0x2400, 8; 0xD400, 10; 0xD800, 11; 0xE000, 13 ] in
        report (got = want) (t ^ " free prefix cubes of >= 8 payload bits (isa 5.6)")
          (String.concat " " (List.map (fun (b, k) -> Printf.sprintf "0x%04X(%d)" b k) got))))

let () =
  check_tw 8;
  check_tw 7;
  Printf.printf "CHECK511 RESULT %s\n" (if !failures = 0 then "PASS" else "FAIL");
  exit (if !failures = 0 then 0 else 1)
