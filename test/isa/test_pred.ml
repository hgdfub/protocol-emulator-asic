(* W4-B: the three predicate interpreters of hw/isa (hw/README.md section 10): eval, render and Gates.
   - render and eval of every constructor on hand-computed cases;
   - the short form of each of the 34 rows = the Predicate column of isa §5.2 (written here by hand);
   - Gates (Hardcaml.Bits) against eval and the masks, for every row and every word, at TW = 8 and 7;
   - jmp_conds = 5..31, condition_index, layout accessors.
   Prints "PASS|FAIL <check>" lines and "RESULT test_pred: checks=N failures=M PASS|FAIL"; exit 0 iff M = 0. *)
open Hardcaml
module E = Protoemu_isa.Encoding
module GB = E.Gates (Bits)

let checks = ref 0
let failures = ref 0

let check ok name detail =
  incr checks;
  if not ok then incr failures;
  if (not ok) || detail <> "" then Printf.printf "%s %s%s\n%!" (if ok then "PASS" else "FAIL") name (if detail = "" then "" else ": " ^ detail)
  else Printf.printf "PASS %s\n%!" name

let guard name f = match f () with () -> () | exception e -> check false name ("exception " ^ Printexc.to_string e)
let w4 = function 'm' -> 2 | 'o' -> 4 | 's' -> 4 | _ -> 1

let render_cases =
  E.
    [ "True", True, false, "—"
    ; "Cmp Eq Dec", Cmp (Eq, 'e', Dec 0), false, "e = 0"
    ; "Cmp Ne Bin", Cmp (Ne, 'm', Bin 3), false, "m ≠ 11"
    ; "Cmp Ne Bin 0 (4 digits)", Cmp (Ne, 'o', Bin 0), false, "o ≠ 0000"
    ; "Cmp Le", Cmp (Le, 'd', Dec 4), false, "d ≤ 4"
    ; "Cmp Ge", Cmp (Ge, 'c', Dec 5), false, "c ≥ 5"
    ; "Bit", Bit ('s', 4, 1), false, "s4 = 1"
    ; "Mem", Mem ('c', [ 3; 4 ]), false, "c ∈ {3, 4}"
    ; "Subset", Subset ('v', 'm'), false, "v ⊆ m"
    ; "Not", Not (Cmp (Eq, 'b', Dec 1)), false, "not (b = 1)"
    ; "And top", And [ Cmp (Ne, 's', Dec 0); Cmp (Le, 'd', Dec 4) ], false, "s ≠ 0; d ≤ 4"
    ; "And nested", Not (And [ Cmp (Eq, 'b', Dec 1); Bit ('s', 4, 1) ]), false, "not (b = 1 ∧ s4 = 1)"
    ; "Implies", Implies (Cmp (Eq, 'e', Dec 0), Cmp (Eq, 's', Dec 0)), false, "e = 0 ⇒ s = 0"
    ; ( "Implies with And operand"
      , Implies (And [ Cmp (Eq, 'e', Dec 0); Cmp (Eq, 'b', Dec 1) ], Cmp (Eq, 's', Dec 0))
      , false
      , "(e = 0 ∧ b = 1) ⇒ s = 0" )
    ; ( "Implies with Implies operand"
      , Implies (Cmp (Eq, 'e', Dec 0), Implies (Cmp (Eq, 'b', Dec 1), Cmp (Eq, 's', Dec 0)))
      , false
      , "e = 0 ⇒ (b = 1 ⇒ s = 0)" )
    ; "Label short", Label ("operand rules", Cmp (Eq, 'o', Bin 0)), false, "operand rules"
    ; "Label expanded", Label ("operand rules", Cmp (Eq, 'o', Bin 0)), true, "o = 0000"
    ; ( "Label expanded at top joins with ;"
      , And [ Cmp (Ne, 'm', Bin 3); Label ("L", And [ Cmp (Eq, 'e', Dec 0); Cmp (Eq, 'b', Dec 1) ]) ]
      , true
      , "m ≠ 11; e = 0; b = 1" )
    ; ( "Label short at top"
      , And [ Cmp (Ne, 'm', Bin 3); Label ("L", And [ Cmp (Eq, 'e', Dec 0); Cmp (Eq, 'b', Dec 1) ]) ]
      , false
      , "m ≠ 11; L" )
    ]

(* f = fields; each case: name, pred, fields, expected *)
let eval_cases =
  E.
    [ "True", True, [], true
    ; "Eq true", Cmp (Eq, 'e', Dec 0), [ 'e', 0 ], true
    ; "Eq false", Cmp (Eq, 'e', Dec 0), [ 'e', 1 ], false
    ; "Ne", Cmp (Ne, 'm', Bin 3), [ 'm', 3 ], false
    ; "Le edge", Cmp (Le, 'd', Dec 4), [ 'd', 4 ], true
    ; "Le above", Cmp (Le, 'd', Dec 4), [ 'd', 5 ], false
    ; "Ge edge", Cmp (Ge, 'c', Dec 5), [ 'c', 5 ], true
    ; "Ge below", Cmp (Ge, 'c', Dec 5), [ 'c', 4 ], false
    ; "Bit 1", Bit ('s', 4, 1), [ 's', 16 ], true
    ; "Bit 0 on 1", Bit ('s', 4, 0), [ 's', 31 ], false
    ; "Mem in", Mem ('a', [ 1; 7 ]), [ 'a', 7 ], true
    ; "Mem out", Mem ('a', [ 1; 7 ]), [ 'a', 2 ], false
    ; "Subset yes", Subset ('v', 'm'), [ 'v', 0b0101; 'm', 0b0111 ], true
    ; "Subset no", Subset ('v', 'm'), [ 'v', 0b1000; 'm', 0b0111 ], false
    ; "Not", Not (Cmp (Eq, 'b', Dec 1)), [ 'b', 1 ], false
    ; "And []", And [], [], true
    ; "And one false", And [ True; Cmp (Eq, 'b', Dec 1) ], [ 'b', 0 ], false
    ; "Implies false premise", Implies (Cmp (Eq, 'e', Dec 0), Cmp (Eq, 's', Dec 0)), [ 'e', 1; 's', 5 ], true
    ; "Implies broken", Implies (Cmp (Eq, 'e', Dec 0), Cmp (Eq, 's', Dec 0)), [ 'e', 0; 's', 5 ], false
    ; "Label", Label ("x", Cmp (Eq, 'b', Dec 1)), [ 'b', 0 ], false
    ]

(* isa §5.2 Predicate column, rows 1-34 *)
let short_forms =
  [ "JMP", "c ≥ 5"; "WAIT", "m ≠ 11; operand rules"; "WAIT.rsvTR2", "—"; "INBC", "c ≥ 5; e = 0 ⇒ s = 0"
  ; "INBC.rsv", "—"; "ASSERT", "c ≥ 5"; "LDI", "—"; "ALU", "—"; "DJNZ", "—"; "DJNZ.Y", "—"; "CALL", "—"
  ; "RET", "—"; "OUTB", "e = 0 ⇒ s = 0"; "OUTB.rsvWT", "—"; "INB", "e = 0 ⇒ s = 0"; "INB.rsvWT", "—"
  ; "PULLPUSH", "e = 0 ⇒ s = 0"; "EVTW", "m ≠ 0"; "SETV", "m ≠ 0; v ⊆ m"; "SETD", "m ≠ 0; v ⊆ m"
  ; "SETX", "m ≠ 0; v ⊆ m"; "SET.rsvK3", "—"; "EVTS", "m ≠ 0"; "EVTC", "m ≠ 0"; "EXT", "—"
  ; "MOV", "d ≤ 4; s ≤ 5"; "MOV.rsvSRC", "d ≤ 4"; "CFGW", "a firmware-writable"; "CFGR", "—"
  ; "CTL", "s ≠ 0; not (b = 1 ∧ s4 = 1)"; "CTL.rsv", "—"; "OUTCRC", "—"; "INIT", "—"; "INITF.rsv", "r ≠ 0"
  ]

let () =
  List.iter
    (fun (name, p, expand, want) ->
      guard ("render " ^ name) (fun () ->
          let got = E.render ~expand ~width:w4 p in
          check (got = want) ("render " ^ name) (Printf.sprintf "got '%s', want '%s'" got want)))
    render_cases;
  List.iter
    (fun (name, p, f, want) ->
      guard ("eval " ^ name) (fun () -> check (E.eval p f = want) ("eval " ^ name) ""))
    eval_cases;
  guard "eval of a missing field raises Invalid_argument" (fun () ->
      check
        (match E.eval (E.Cmp (E.Eq, 'q', E.Dec 0)) [ 'b', 0 ] with _ -> false | exception Invalid_argument _ -> true)
        "eval of a missing field raises Invalid_argument" "");
  guard "short forms" (fun () ->
      let layout = E.layout ~tw:8 in
      check (List.map (fun (r : E.row) -> r.E.cls.E.name) layout = List.map fst short_forms)
        "layout ~tw:8 has the 34 rows of isa 5.2 in order" "";
      List.iter
        (fun (r : E.row) ->
          let want = List.assoc r.E.cls.E.name short_forms in
          let got = E.render ~width:(fun f -> snd (E.field_pos r f)) r.E.pred in
          check (got = want) ("short form " ^ r.E.cls.E.name) (if got = want then "" else Printf.sprintf "got '%s', want '%s'" got want))
        layout);
  guard "full form of WAIT" (fun () ->
      let r = E.row ~tw:8 "WAIT" in
      let got = E.render ~expand:true ~width:(fun f -> snd (E.field_pos r f)) r.E.pred in
      let want = "m ≠ 11; c = 3 ⇒ o0 = 0; c = 4 ⇒ o ≠ 0000; not (c ∈ {3, 4}) ⇒ o = 0000" in
      check (got = want) "full form of WAIT (isa 5.7 operand rules)" (Printf.sprintf "got '%s'" got));
  guard "jmp_conds" (fun () ->
      check (E.jmp_conds = List.init 27 (fun i -> i + 5)) "jmp_conds = 5..31" "";
      check (E.condition_index "EDGE" = 3 && E.condition_index "CHG" = 4 && E.condition_index "ALWAYS" = 5)
        "condition_index EDGE 3, CHG 4, ALWAYS 5" "";
      check (match E.condition_index "NOPE" with _ -> false | exception Invalid_argument _ -> true)
        "condition_index of an unknown name raises" "");
  guard "layout accessors" (fun () ->
      List.iter
        (fun tw ->
          check
            (List.map (fun (r : E.row) -> r.E.cls) (E.layout ~tw) = E.classes ~tw)
            (Printf.sprintf "tw%d layout classes = classes" tw) "";
          check (E.field_pos (E.row ~tw "JMP") 't' = (tw - 1, tw)) (Printf.sprintf "tw%d JMP.t" tw) "";
          check (match E.row ~tw "NOPE" with _ -> false | exception Invalid_argument _ -> true)
            (Printf.sprintf "tw%d row of an unknown class raises" tw) "";
          check (match E.field_pos (E.row ~tw "RET") 'c' with _ -> false | exception Invalid_argument _ -> true)
            (Printf.sprintf "tw%d field_pos of a missing field raises" tw) "";
          check (E.fields_of (E.row ~tw "ALU") 0xB5A5 = [ 'p', 2; 'g', 1; 'n', 0x1A5 ])
            (Printf.sprintf "tw%d fields_of ALU 0xB5A5" tw) "")
        [ 8; 7 ]);
  (* the gate interpreter on constants against eval and the masks, every row and every word *)
  List.iter
    (fun tw ->
      guard (Printf.sprintf "tw%d Gates (Bits)" tw) (fun () ->
          let bad_fixed = ref 0 and bad_pred = ref 0 and bad_field = ref 0 and first = ref "" in
          let note s = if !first = "" then first := s in
          List.iter
            (fun (r : E.row) ->
              for w = 0 to 0xFFFF do
                let b = Bits.of_int ~width:16 w in
                let fx = Bits.to_int (GB.fixed r b) = 1 and pr = Bits.to_int (GB.pred r b) = 1 in
                let fields = E.fields_of r w in
                if fx <> (w land r.E.mask = r.E.value) then (incr bad_fixed; note (Printf.sprintf "%s fixed 0x%04x" r.E.cls.E.name w));
                if pr <> E.eval r.E.pred fields then (incr bad_pred; note (Printf.sprintf "%s pred 0x%04x" r.E.cls.E.name w));
                if w land 0x0F = 0x5 && Bits.to_int (GB.member r b) = 1 <> (fx && pr) then (incr bad_pred; note (Printf.sprintf "%s member 0x%04x" r.E.cls.E.name w));
                if w land 0xFF = 0x5A || w land 0xFF = 0xA5
                then
                  List.iter
                    (fun (f, v) -> if Bits.to_int (GB.field r f b) <> v then (incr bad_field; note (Printf.sprintf "%s.%c 0x%04x" r.E.cls.E.name f w)))
                    fields
              done)
            (E.layout ~tw);
          check (!bad_fixed = 0 && !bad_pred = 0 && !bad_field = 0)
            (Printf.sprintf "tw%d Gates (Bits) = masks and eval on every row and word" tw)
            (Printf.sprintf "%d fixed, %d pred/member, %d field mismatches; first %s" !bad_fixed !bad_pred !bad_field !first)))
    [ 8; 7 ];
  guard "Gates rejects a non-16-bit word" (fun () ->
      check
        (match GB.fixed (E.row ~tw:8 "JMP") (Bits.of_int ~width:8 0) with _ -> false | exception Invalid_argument _ -> true)
        "Gates rejects a non-16-bit word" "");
  guard "Gates rejects a constant wider than the field" (fun () ->
      let r = { (E.row ~tw:8 "JMP") with E.pred = E.Cmp (E.Ge, 'c', E.Dec 32) } in
      check
        (match GB.pred r (Bits.of_int ~width:16 0) with _ -> false | exception Invalid_argument _ -> true)
        "Gates rejects a constant wider than the field" "");
  Printf.printf "RESULT test_pred: checks=%d failures=%d %s\n" !checks !failures (if !failures = 0 then "PASS" else "FAIL");
  exit (if !failures = 0 then 0 else 1)
