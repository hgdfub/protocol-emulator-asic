(* Tests for tools/asm, the protoemu assembler (isa.md draft: docs/plans/2026-09-29-isa-draft/
   03-instructions-encoding.md, chapter 4 and §5.10). Assertion style: one PASS/FAIL line per check,
   exit 1 if any check failed.

   Expected words are the draft's own: the example tables of chapter 4, the alias table of §5.10.3 and
   the reference programs of §4.22 (the fixtures carry the listed address and hex on every line). The
   few values in the "derived" group are not printed in the draft; they were worked out by hand from the
   §5.2 bit grid and are marked as such. *)

module A = Protoemu_asm.Asm
module E = Protoemu_isa.Encoding

let failures = ref 0
let checks = ref 0

let check name ok detail =
  incr checks;
  if ok then Printf.printf "PASS %s\n%!" name
  else (
    incr failures;
    Printf.printf "FAIL %s  -- %s\n%!" name detail)

let guard name f = try f () with e -> check name false ("raised " ^ Printexc.to_string e)
let section s = Printf.printf "== %s\n%!" s
let lines l = String.concat "\n" l ^ "\n"
let opts8 = A.default_options
let opts7 = { A.default_options with A.tw = 7; A.prog_depth = 128 }
let asm ?(opts = opts8) ?(file = "t.s") text = A.assemble ~opts ~file text
let values (p : A.program) = List.map (fun (w : A.word) -> w.A.value) p.A.words
let hexs l = String.concat " " (List.map (Printf.sprintf "%04X") l)

let show r =
  match r with
  | Ok (p : A.program) ->
    Printf.sprintf "ok [%s]%s" (hexs (values p))
      (String.concat "" (List.map (fun d -> "; " ^ A.format_diag d) p.A.warnings))
  | Error ds -> "error: " ^ String.concat "; " (List.map A.format_diag ds)

let contains s sub =
  let n = String.length s
  and m = String.length sub in
  let rec at i = i + m <= n && (String.sub s i m = sub || at (i + 1)) in
  at 0

let read_file f = In_channel.with_open_bin f In_channel.input_all

(* 1-based number of the first line of [text] containing [needle] *)
let line_of text needle =
  let rec go i = function
    | [] -> failwith ("line_of: not found: " ^ needle)
    | l :: r -> if contains l needle then i else go (i + 1) r
  in
  go 1 (String.split_on_char '\n' text)

let has_diag kind line ds =
  List.exists (fun (d : A.diag) -> d.A.kind = kind && d.A.where.A.line = line) ds

(* one statement assembles to exactly one expected word *)
let word ?opts ?(tag = "") stmt expected =
  let name = Printf.sprintf "%s%-36s => 0x%04X" tag stmt expected in
  guard name (fun () ->
      let r = asm ?opts (stmt ^ "\n") in
      check name (match r with Ok p -> values p = [ expected ] | Error _ -> false) (show r))

let error ?opts name kind line src =
  guard name (fun () ->
      let r = asm ?opts src in
      check name
        (match r with Error ds -> has_diag kind line ds | Ok _ -> false)
        (Printf.sprintf "want error [%s] at line %d, got %s" (A.kind_name kind) line (show r)))

let warns ?opts name kind line src =
  guard name (fun () ->
      let r = asm ?opts src in
      check name
        (match r with Ok p -> p.A.words <> [] && has_diag kind line p.A.warnings | Error _ -> false)
        (Printf.sprintf "want warning [%s] at line %d, got %s" (A.kind_name kind) line (show r)))

let no_warn ?opts name kind src =
  guard name (fun () ->
      let r = asm ?opts src in
      check name
        (match r with
         | Ok p -> p.A.words <> [] && not (List.exists (fun (d : A.diag) -> d.A.kind = kind) p.A.warnings)
         | Error _ -> false)
        (Printf.sprintf "want no [%s] warning, got %s" (A.kind_name kind) (show r)))

(* ---------------------------------------------------------------------------------------------- *)
(* Draft data *)

(* chapter 4 example tables, one or more per class (§4.8 has no table: its word is from §4.22) *)
let ch4_examples =
  [ (* §4.2 JMP *)
    "NOP", 0x2500
  ; "JMP ALWAYS, 0x10", 0x0510
  ; "JMP !TOUT, 0x20", 0x3720
  ; "JMP EV7, 0xFF", 0x1FFF
  ; (* §4.3 WAIT idioms *)
    "WAIT TICK", 0x4000
  ; "ANCHOR", 0x4510
  ; "DELAY", 0x6520
  ; "PARK", 0x6500
  ; "WAIT TXNE, POLL", 0x4140
  ; "WAIT RXNF, POLL", 0x4240
  ; "WAIT EDGE vp0, FALL, ANC", 0x4310
  ; "WAIT EDGE vp2, RISE, ANC", 0x431A
  ; "WAIT CHG vp0|vp1", 0x4403
  ; "WAIT J, ANC", 0x4E10
  ; "WAIT !SE0, TR", 0x7020
  ; "WAIT P0, TR, ANC", 0x4930
  ; (* §4.4 INBC *)
    "INBC !CRCOK", 0x7180
  ; "INBC !P1", 0x6A80
  ; "INBC ALWAYS", 0x4580
  ; (* §4.5 ASSERT *)
    "ASSERT XNEY, #1", 0x48C1
  ; "FAIL #5", 0x65C5
  ; (* §4.6 LDI *)
    "LDI X, #8", 0x8008
  ; "LDI Y, #0x7FF", 0x8FFF
  ; "LDI TR, #125", 0x907D
  ; "LDI OSR, #0x1FE", 0x99FE
  ; (* §4.7 ALU; the draft writes the minus sign as U+2212 *)
    "ADD X, #1", 0xA001
  ; "SUB Y, #1", 0xAC01
  ; "AND X, #\xE2\x88\x92128", 0xB380
  ; "NOT X", 0xBBFF
  ; "XOR X, #0x069", 0xB869
  ; (* §4.8 DJNZ (word 06 of the §4.22 UART program) *)
    "DJNZ X, 0x04", 0xC004
  ; (* §4.9 OUTB *)
    "OUTB vp0", 0xC400
  ; "OUTB vp1, ss vp0.OUT=1", 0xC431
  ; (* §4.10 INB *)
    "INB vp3", 0xC560
  ; "INB vp1, ss vp0.OUT=0", 0xC530
  ; (* §4.11 PULLPUSH *)
    "PULL OSR", 0xC600
  ; "PULL TR", 0xC660
  ; "PULL OSR, ss vp0.OUT=1", 0xC611
  ; "PUSH ISR", 0xC680
  ; "PUSH X", 0xC6A0
  ; "PUSH PIDREG", 0xC6E0
  ; (* §4.12 EVTW, EVTS, EVTC *)
    "EVTW ev0|ev1", 0xC703
  ; "EVTS ev7", 0xCC80
  ; "EVTC ev7", 0xCD80
  ; (* §4.13 SETV, SETD, SETX *)
    "SETV vp0=0", 0xC810
  ; "SETV vp0=1", 0xC811
  ; "SETD vp0=1, vp1=1", 0xC933
  ; "SETX vp2=1", 0xCA44
  ; (* §4.14 EXT *)
    "EXT X, 11", 0xCE0A
  ; "EXT Y, 16", 0xCE1F
  ; (* §4.15 MOV *)
    "MOV X, PIDREG", 0xCF05
  ; "MOV ISR, X", 0xCF10
  ; "MOV TR, Y", 0xCF21
  ; (* §4.16 CFGW *)
    "CFGW SHIFT_CTL, X", 0xD000
  ; "CFGW NCO_PER_L, Y", 0xD042
  ; (* §4.17 CTL *)
    "CTL CLR_UNDERRUN|CLR_OVERRUN", 0xD103
  ; "CTL CLR_ISR", 0xD104
  ; "CTL CLR_PKT", 0xD110
  ; "CTL CRC_INIT", 0xD181
  ; "CTL CRC_INIT|BE_RESET", 0xD183
  ; "CTL PKT_TX_START", 0xD184
  ; "CTL PKT_TX_END", 0xD188
  ; (* §4.18 OUTCRC *)
    "OUTCRC 1", 0xD200
  ; "OUTCRC 5", 0xD204
  ; "OUTCRC 16", 0xD20F
  ; (* §4.19 INIT *)
    "INIT vp1, LOW", 0xD301
  ; "INIT vp0, HIGH, TR", 0xD30C
  ]

(* §5.10.3 alias table *)
let alias_table =
  [ "NOP", 0x2500
  ; "JMP 0x42", 0x0542 (* 0x05tt *)
  ; "ANCHOR", 0x4510
  ; "DELAY", 0x6520
  ; "PARK", 0x6500
  ; "FAIL #0", 0x65C0 (* 0x65C0 + k *)
  ; "FAIL #5", 0x65C5
  ; "FAIL #63", 0x65FF
  ; "NOT X", 0xBBFF
  ; "NOT Y", 0xBFFF
  ; "INC X", 0xA001
  ; "INC Y", 0xA401
  ; "DEC X", 0xA801
  ; "DEC Y", 0xAC01
  ; "PULL OSR", 0xC600 (* PULL/PUSH: §4.11 *)
  ; "PULL X", 0xC620
  ; "PUSH ISR", 0xC680
  ; "PUSH PIDREG", 0xC6E0
  ; "ADD X, #1", 0xA001 (* ADD/SUB/AND/XOR: §4.7 *)
  ; "SUB Y, #1", 0xAC01
  ; "AND X, #-128", 0xB380
  ; "XOR X, #0x069", 0xB869
  ]

(* every alias is 1:1 onto the spelled-out encoding of the §5.10.3 table *)
let alias_spelled =
  [ "NOP", "JMP !ALWAYS, 0"
  ; "JMP 0x42", "JMP ALWAYS, 0x42"
  ; "ANCHOR", "WAIT ALWAYS, ANC"
  ; "DELAY", "WAIT !ALWAYS, TR"
  ; "PARK", "WAIT !ALWAYS"
  ; "FAIL #7", "ASSERT !ALWAYS, #7"
  ; "NOT Y", "XOR Y, #-1"
  ; "INC Y", "ADD Y, #1"
  ; "DEC X", "SUB X, #1"
  ]

(* derived by hand from the §5.2 bit grid (not printed in the draft): range boundaries, expression
   syntax, alternative operand forms *)
let derived =
  [ "LDI X, #2047", 0x87FF
  ; "LDI OSR, #0", 0x9800
  ; "ADD X, #511", 0xA1FF
  ; "ADD X, #-512", 0xA200
  ; "AND Y, #0xFE00", 0xB600
  ; "AND X, #0xFF80", 0xB380 (* §4.7: AND #-128 = AND 0xFF80 *)
  ; "EXT X, 1", 0xCE00
  ; "EXT X, #16", 0xCE0F
  ; "OUTCRC #2", 0xD201
  ; "ASSERT XZ, #63", 0x46FF
  ; "JMP 255", 0x05FF
  ; "DJNZ X, 0xFF", 0xC0FF
  ; "CFGW CRC_RESID, Y", 0xD04C
  ; "CFGW #0x0C, Y", 0xD04C
  ; "CFGW BE_FMT, Y", 0xD04D
  ; "CFGW PKT_CTL, X", 0xD00E
  ; "SETV #0x3, #0x1", 0xC831
  ; "EVTS #0x81", 0xCC81
  ; "WAIT CHG #0xF", 0x440F
  ; "wait edge VP3, rise", 0x430E
  ; "LDI X, #(3 << 4) | 1", 0x8031
  ; "LDI Y, #0b101 + 0x10 * 2 - 1", 0x8824
  ; "LDI X, #~0 & 0x7FF", 0x87FF
  ; "LDI X, #-(-5)", 0x8005
  ]

let uart_words = [ 0xC600; 0x4510; 0xC810; 0x8008; 0x4000; 0xC400; 0xC004; 0x4000; 0xC811; 0x4000 ]

let i2c_words =
  [ 0x99FE; 0x2703; 0x99FF; 0x8009; 0xC420; 0x4000; 0xC811; 0x4930; 0x0570; 0x4000; 0xC530; 0xC004 ]

let usb_words =
  [ 0xD110; 0x5300; 0x3100; 0xCF05; 0xB869; 0x260C; 0xCE0A; 0xB880; 0x0800; 0x4140; 0x0571; 0x0572
  ; 0xB888; 0x0674; 0xB8CC; 0x0676; 0x0500
  ]

(* file, listed words, listed count, words per class read off the listing, expected warnings (kind,
   address of the word) *)
let ref_programs =
  [ ( "fixtures/uart_tx.s"
    , uart_words
    , 10
    , [ "DJNZ", 1; "LDI", 1; "OUTB", 1; "PULLPUSH", 1; "SETV", 2; "WAIT", 4 ]
    , [] )
  ; ( "fixtures/i2c_rd.s"
    , i2c_words
    , 12
    , [ "DJNZ", 1; "INB", 1; "JMP", 2; "LDI", 3; "OUTB", 1; "SETV", 1; "WAIT", 3 ]
    , [ A.W_jmp_slot, 0x08 ] )
  ; ( "fixtures/usb_token.s"
    , usb_words
    , 17
    , [ "ALU", 4; "CTL", 1; "EXT", 1; "JMP", 8; "MOV", 1; "WAIT", 2 ]
    , [ A.W_jmp_slot, 0x0A ] )
  ]

(* listed marker "; AA HHHH" of address [a] in a fixture *)
let marker a w = Printf.sprintf "; %02X %04X" a w

let assemble_file ?(opts = opts8) f = asm ~opts ~file:f (read_file f)

let get = function
  | Ok p -> p
  | Error ds -> failwith ("does not assemble: " ^ String.concat "; " (List.map A.format_diag ds))

(* ---------------------------------------------------------------------------------------------- *)

let test_examples () =
  section "chapter 4 worked examples (one or more per class)";
  List.iter (fun (s, w) -> word s w) ch4_examples;
  guard "every used class of hw/isa has a chapter-4 example above" (fun () ->
      let used =
        List.filter_map
          (fun (c : E.cls) -> if c.E.kind = E.Used then Some c.E.name else None)
          (E.classes ~tw:8)
      in
      let covered =
        List.filter_map
          (fun (_, w) -> match E.decode ~tw:8 w with Some (c, _) -> Some c.E.name | None -> None)
          ch4_examples
      in
      let missing = List.filter (fun c -> not (List.mem c covered)) used in
      check "every used class of hw/isa has a chapter-4 example above" (missing = [])
        ("missing: " ^ String.concat "," missing));
  section "§5.10.3 aliases";
  List.iter (fun (s, w) -> word ~tag:"alias " s w) alias_table;
  List.iter
    (fun (a, spelled) ->
      let name = Printf.sprintf "alias %s == %s (one word, same encoding)" a spelled in
      guard name (fun () ->
          let ra = asm (a ^ "\n")
          and rs = asm (spelled ^ "\n") in
          check name
            (match ra, rs with
             | Ok pa, Ok ps -> List.length (values pa) = 1 && values pa = values ps
             | _ -> false)
            (show ra ^ " vs " ^ show rs)))
    alias_spelled;
  section "derived (hand-computed from the §5.2 bit grid)";
  List.iter (fun (s, w) -> word ~tag:"derived " s w) derived;
  word ~opts:opts7 ~tag:"derived TW=7 " "JMP 0x7F" 0x057F;
  word ~opts:opts7 ~tag:"derived TW=7 " "DJNZ X, 0x7F" 0xC07F;
  word ~opts:{ opts8 with A.prog_depth = 100 } ~tag:"derived PROG_DEPTH=100 " "JMP 99" 0x0563

let test_reference_programs () =
  section "§4.22 reference programs";
  List.iter
    (fun (f, ws, n, per_class, ws_expected) ->
      List.iter
        (fun (tag, opts, budget) ->
          let name = Printf.sprintf "%s at %s: the %d listed words in order, count %d" f tag n n in
          guard name (fun () ->
              let r = assemble_file ~opts f in
              check name
                (match r with
                 | Ok p -> values p = ws && List.length ws = n && A.count p = n
                 | Error _ -> false)
                (show r));
          let name = Printf.sprintf "%s at %s: count row (total, words per class, headroom)" f tag in
          guard name (fun () ->
              let p = get (assemble_file ~opts f) in
              let row = A.count_row p in
              check name
                (row.A.total = n
                && List.sort compare row.A.per_class = List.sort compare per_class
                && row.A.macro_expansions = 0
                && row.A.reserved_used = 0
                && row.A.budget = budget
                && row.A.headroom = budget - n)
                (A.count_row_json row)))
        [ "TW=8", opts8, 204; "TW=7", opts7, 102 ];
      let name = Printf.sprintf "%s: warnings exactly as expected" f in
      guard name (fun () ->
          let text = read_file f in
          let p = get (assemble_file f) in
          let expect =
            List.map (fun (k, a) -> k, line_of text (marker a (List.nth ws a))) ws_expected
          in
          let got = List.map (fun (d : A.diag) -> d.A.kind, d.A.where.A.line) p.A.warnings in
          check name (List.sort compare got = List.sort compare expect) (show (Ok p))))
    ref_programs;
  guard "uart_tx.s: host configuration records are the wrap markers" (fun () ->
      let p = get (assemble_file "fixtures/uart_tx.s") in
      check "uart_tx.s: host configuration records are the wrap markers"
        (p.A.records = [ A.Rec_wrap_target 0; A.Rec_wrap 9 ]
        && A.cfg_text p = "wrap_target 0x00\nwrap 0x09\n")
        (A.cfg_text p));
  guard "usb_token.s: count row as JSON" (fun () ->
      let j = A.count_row_json (A.count_row (get (assemble_file "fixtures/usb_token.s"))) in
      check "usb_token.s: count row as JSON"
        (List.for_all (contains j)
           [ "\"program\":\"usb_token\""
           ; "\"total_words\":17"
           ; "\"words_per_class\":{"
           ; "\"JMP\":8"
           ; "\"ALU\":4"
           ; "\"macro_expansions\":0"
           ; "\"reserved_rows_used\":0"
           ; "\"budget\":204"
           ; "\"headroom\":187"
           ])
        j)

let test_errors () =
  section "errors (§5.10.6): illegal words";
  List.iter
    (fun c ->
      error (Printf.sprintf "JMP on the WAIT-only condition %s" c) A.E_illegal 1 (Printf.sprintf "JMP %s, 0x10\n" c);
      error (Printf.sprintf "JMP on the WAIT-only condition !%s" c) A.E_illegal 1 (Printf.sprintf "JMP !%s, 0\n" c))
    [ "TICK"; "TXNE"; "RXNF"; "EDGE"; "CHG" ];
  error "INBC on the WAIT-only condition TXNE" A.E_illegal 1 "INBC TXNE\n";
  error "ASSERT on the WAIT-only condition RXNF" A.E_illegal 1 "ASSERT RXNF, #1\n";
  error "WAIT CHG with an empty mask" A.E_illegal 1 "WAIT CHG #0\n";
  error "EVTS with a zero mask" A.E_illegal 1 "EVTS #0\n";
  error "EVTW with a zero mask" A.E_illegal 1 "EVTW #0\n";
  error "SETV value bit outside its mask" A.E_illegal 1 "SETV #0x1, #0x2\n";
  error "SETD with a zero mask" A.E_illegal 1 "SETD #0, #0\n";
  error "MOV to TR2 (d = 5)" A.E_illegal 1 "MOV TR2, X\n";
  error "the error names the offending line" A.E_illegal 3 (lines [ "NOP"; "  ; comment"; "JMP TICK, 0" ]);
  section "errors: reserved rows (and the same rows accepted when the build enables them)";
  List.iter
    (fun (stmt, cls, w) ->
      error (Printf.sprintf "reserved row %s: %s" cls stmt) A.E_reserved 1 (stmt ^ "\n");
      word ~opts:{ opts8 with A.enabled_reserved = [ cls ] } ~tag:("enabled " ^ cls ^ ": ") stmt w)
    [ "CALL 0x10", "CALL", 0xC210
    ; "RET", "RET", 0xC300
    ; "DJNZ Y, 0x05", "DJNZ.Y", 0xC105
    ; "MOV X, T", "MOV.rsvSRC", 0xCF06
    ; "MOV Y, CRC", "MOV.rsvSRC", 0xCF0F
    ; "WAIT TICK, TR2", "WAIT.rsvTR2", 0x4060
    ; "CFGR X, #0", "CFGR", 0xD080
    ];
  guard "an enabled reserved row is counted in reserved_rows_used" (fun () ->
      let p = get (asm ~opts:{ opts8 with A.enabled_reserved = [ "CALL"; "RET" ] } (lines [ "CALL 2"; "NOP"; "RET" ])) in
      let row = A.count_row p in
      check "an enabled reserved row is counted in reserved_rows_used"
        (row.A.reserved_used = 2 && row.A.total = 3) (A.count_row_json row));
  section "errors: fields out of range";
  List.iter
    (fun s -> error ("out of range: " ^ s) A.E_range 1 (s ^ "\n"))
    [ "LDI X, #2048"; "LDI Y, #-1"; "ADD X, #512"; "SUB Y, #-513"; "AND X, #0x3FF"; "XOR X, #0x200"
    ; "XOR Y, #0xFDFF"; "ADD X, #0x10000"; "EXT X, 0"; "EXT Y, 17"; "OUTCRC 0"; "OUTCRC 17"
    ; "ASSERT XZ, #64"; "ASSERT XZ, #-1"; "FAIL #64"; "JMP 256"; "JMP ALWAYS, 0x100"; "JMP -1"
    ; "DJNZ X, 256"; "OUTB vp4"; "EVTS ev8"; "OUTB vp0, ss vp1.OUT=2"; "SETV vp0=2"; "CFGW #64, X"
    ; "EVTW #0x100"; "SETV #0x10, #0"; "WAIT CHG #0x10"
    ];
  error ~opts:opts7 "out of range at TW=7: JMP 0x80" A.E_range 1 "JMP 0x80\n";
  error ~opts:opts7 "out of range at TW=7: DJNZ X, 0x80" A.E_range 1 "DJNZ X, 0x80\n";
  error ~opts:{ opts8 with A.prog_depth = 100 } "out of range at PROG_DEPTH=100: JMP 100" A.E_range 1 "JMP 100\n";
  error "out of range: .config value above 16 bits" A.E_range 1 ".config SHIFT_CTL, 0x10000\n";
  section "errors: CFGW to a non-writable address";
  (* isa.md §2.15.3 (merged draft): FW = 0x00-0x06 and 0x08-0x0E, 14 addresses (N2 adds BE_FMT, PKT_CTL). *)
  let fw = [ 0x00; 0x01; 0x02; 0x03; 0x04; 0x05; 0x06; 0x08; 0x09; 0x0A; 0x0B; 0x0C; 0x0D; 0x0E ] in
  guard "CFGW: the 14 FW addresses encode (derived 0xD000+a), the other 50 are rejected" (fun () ->
      let bad = ref [] in
      for a = 0 to 63 do
        let r = asm (Printf.sprintf "CFGW #%d, X\n" a) in
        let ok =
          if List.mem a fw then (match r with Ok p -> values p = [ 0xD000 + a ] | Error _ -> false)
          else match r with Error ds -> has_diag A.E_cfgw 1 ds | Ok _ -> false
        in
        if not ok then bad := a :: !bad
      done;
      check "CFGW: the 14 FW addresses encode (derived 0xD000+a), the other 50 are rejected" (!bad = [])
        ("wrong at " ^ String.concat "," (List.rev_map string_of_int !bad)));
  error "CFGW WRAP, X (host-only register)" A.E_cfgw 1 "CFGW WRAP, X\n";
  error "CFGW BE_PINS, Y (host-only register)" A.E_cfgw 1 "CFGW BE_PINS, Y\n";
  error "CFGW #0x07, X (unused address)" A.E_cfgw 1 "CFGW #0x07, X\n";
  section "errors: program longer than PROG_DEPTH";
  let nops k = List.init k (fun _ -> "NOP") in
  error ~opts:{ opts8 with A.prog_depth = 4 } "5 words at PROG_DEPTH 4" A.E_too_long 5 (lines (nops 5));
  guard "4 words plus labels and directives fit PROG_DEPTH 4" (fun () ->
      let r =
        asm ~opts:{ opts8 with A.prog_depth = 4 }
          (lines ([ ".define K 1"; "a:"; ".wrap_target" ] @ nops 4 @ [ ".wrap"; "b:" ]))
      in
      check "4 words plus labels and directives fit PROG_DEPTH 4"
        (match r with Ok p -> List.length p.A.words = 4 | Error _ -> false)
        (show r));
  error "257 words at TW=8 (PROG_DEPTH 256)" A.E_too_long 257 (lines (nops 257));
  guard "256 words at TW=8 fit" (fun () ->
      let r = asm (lines (nops 256)) in
      check "256 words at TW=8 fit" (match r with Ok p -> List.length p.A.words = 256 | Error _ -> false) "");
  error ~opts:opts7 "129 words at TW=7 (PROG_DEPTH 128)" A.E_too_long 129 (lines (nops 129));
  section "errors: symbols, syntax, directives";
  error "undefined symbol" A.E_symbol 1 "JMP nowhere\n";
  error "duplicate label" A.E_symbol 2 (lines [ "a: NOP"; "a: NOP" ]);
  error "a .define that depends on itself" A.E_symbol 1 (lines [ ".define A A+1"; "LDI X, #A" ]);
  error "unknown mnemonic" A.E_syntax 1 "FROB X\n";
  error "unknown condition" A.E_syntax 1 "JMP NOTACOND, 0\n";
  error "CTL strobes from two banks" A.E_syntax 1 "CTL CLR_ISR|CRC_INIT\n";
  error ".wrap before any instruction" A.E_directive 1 (lines [ ".wrap"; "NOP" ]);
  error ".wrap_target with no instruction after it" A.E_directive 2 (lines [ "NOP"; ".wrap_target" ]);
  error "unknown .config register" A.E_directive 1 ".config NOSUCH, 1\n";
  guard "a forward .define is resolved" (fun () ->
      let r = asm (lines [ "LDI X, #B"; ".define B 5" ]) in
      check "a forward .define is resolved" (match r with Ok p -> values p = [ 0x8005 ] | Error _ -> false) (show r))

let test_warnings () =
  section "warnings (§5.10.6), each on a minimal example, with its negative";
  (* isa.md §2.15.3 / §6.3 (merged, N4): BE_CTL TX_EN [0]; BE_PINS VP_A [1:0], DIFF [4], PKT_MODE [5];
     BE_FMT CRC_W [9:6] (width - 1). The engine TX vpin is known only from a BE_CTL record with TX_EN = 1
     together with a BE_PINS record (VP_A). *)
  warns "second OUTB to the engine TX vpin before emission" A.W_outb_overwrite 4
    (lines [ ".config BE_CTL, 0x0001"; ".config BE_PINS, 0x0000"; "OUTB vp0"; "OUTB vp0" ]);
  warns "second OUTB before emission around a DJNZ loop" A.W_outb_overwrite 4
    (lines [ ".config BE_CTL, 0x0001"; ".config BE_PINS, 0x0001"; "LDI X, #8"; "bit: OUTB vp1"; "DJNZ X, bit" ]);
  no_warn "no second-OUTB warning with WAIT TICK in between" A.W_outb_overwrite
    (lines [ ".config BE_CTL, 0x0001"; ".config BE_PINS, 0x0000"; "bit: WAIT TICK"; "OUTB vp0"; "DJNZ X, bit" ]);
  no_warn "no second-OUTB warning when the TX vpin is unknown (direct pin)" A.W_outb_overwrite
    (lines [ "OUTB vp0"; "OUTB vp0" ]);
  no_warn "no second-OUTB warning when BE_CTL.TX_EN = 0" A.W_outb_overwrite
    (lines [ ".config BE_CTL, 0x0010"; ".config BE_PINS, 0x0000"; "OUTB vp0"; "OUTB vp0" ]);
  no_warn "no second-OUTB warning from BE_PINS bit 4 (DIFF, the old TX_EN position)" A.W_outb_overwrite
    (lines [ ".config BE_PINS, 0x0010"; "OUTB vp0"; "OUTB vp0" ]);
  warns "every INBC" A.W_inbc 1 "INBC ALWAYS\n";
  no_warn "no INBC warning without an INBC" A.W_inbc "INB vp0\n";
  warns "side-set on the OUTB's own vpin and kind" A.W_sideset_outb 1 "OUTB vp1, ss vp1.OUT=1\n";
  no_warn "no side-set warning for another kind" A.W_sideset_outb "OUTB vp1, ss vp1.OE=1\n";
  no_warn "no side-set warning for another vpin" A.W_sideset_outb "OUTB vp1, ss vp0.OUT=1\n";
  warns "OUTCRC in packet mode" A.W_outcrc_packet 2 (lines [ ".config BE_PINS, 0x0020"; "OUTCRC 5" ]);
  no_warn "no packet-mode OUTCRC warning without packet mode" A.W_outcrc_packet
    (lines [ ".config BE_PINS, 0x0010"; "OUTCRC 5" ]);
  no_warn "no packet-mode OUTCRC warning from BE_PINS bit 7 (the old PKT_MODE position)" A.W_outcrc_packet
    (lines [ ".config BE_PINS, 0x0080"; "OUTCRC 5" ]);
  warns "OUTCRC width differs from the configured CRC width" A.W_outcrc_width 2
    (lines [ ".config BE_FMT, 0x0100"; "OUTCRC 16" ]);
  no_warn "no width warning when the widths agree" A.W_outcrc_width (lines [ ".config BE_FMT, 0x0100"; "OUTCRC 5" ]);
  no_warn "no width warning from BE_CTL (the old CRC_W position)" A.W_outcrc_width
    (lines [ ".config BE_CTL, 0x0040"; "OUTCRC 16" ]);
  warns "same direct pin written by two consecutive instructions" A.W_toggle 2 (lines [ "SETV vp0=1"; "SETV vp0=0" ]);
  warns "toggle: SETX then OUTB on the same vpin" A.W_toggle 2 (lines [ "SETX vp2=1"; "OUTB vp2" ]);
  no_warn "no toggle warning with an instruction in between" A.W_toggle (lines [ "SETV vp0=1"; "NOP"; "SETV vp0=0" ]);
  no_warn "no toggle warning for different pins" A.W_toggle (lines [ "SETV vp0=1"; "SETV vp1=1" ]);
  warns "toggle: side-set then SETV on the same vpin" A.W_toggle 2 (lines [ "PULL OSR, ss vp0.OUT=1"; "SETV vp0=0" ]);
  (* flow follows the wrap rule next(WRAP_END) = WRAP_START (Programmer model §2.2.3; added after mutant m10
     survived the first mutation round) *)
  warns "toggle limit across the wrap (WRAP_END -> WRAP_START)" A.W_toggle 2
    (lines [ ".wrap_target"; "SETV vp0=1"; "NOP"; "SETV vp0=0"; ".wrap" ]);
  no_warn "no toggle warning across the program end without .wrap" A.W_toggle
    (lines [ "SETV vp0=1"; "NOP"; "SETV vp0=0" ]);
  warns "JMP in the timeout slot of a WAIT at WRAP_END (the slot is WRAP_START)" A.W_jmp_slot 2
    (lines [ ".wrap_target"; "JMP 0x40"; "NOP"; "WAIT TXNE, POLL"; ".wrap" ]);
  warns "WAIT on inverted TICK" A.W_wait_form 1 "WAIT !TICK\n";
  warns "WAIT on inverted EDGE" A.W_wait_form 1 "WAIT !EDGE vp0, RISE\n";
  warns "WAIT on inverted CHG" A.W_wait_form 1 "WAIT !CHG vp1\n";
  warns "WAIT ALWAYS without timeout or anchor" A.W_wait_form 1 "WAIT ALWAYS\n";
  no_warn "no WAIT warning: WAIT TICK" A.W_wait_form "WAIT TICK\n";
  no_warn "no WAIT warning: WAIT ALWAYS, ANC" A.W_wait_form "WAIT ALWAYS, ANC\n";
  no_warn "no WAIT warning: WAIT EDGE vp0, RISE" A.W_wait_form "WAIT EDGE vp0, RISE\n";
  warns "ASSERT ALWAYS" A.W_assert_always 1 "ASSERT ALWAYS, #1\n";
  no_warn "no ASSERT warning: FAIL #1" A.W_assert_always "FAIL #1\n";
  warns "JMP in a timeout slot" A.W_jmp_slot 2 (lines [ "WAIT TXNE, POLL"; "JMP 0" ]);
  no_warn "no slot warning after a WAIT without timeout" A.W_jmp_slot (lines [ "WAIT TXNE"; "JMP 0" ]);
  guard "a program with warnings still assembles" (fun () ->
      let r = asm "INBC ALWAYS\n" in
      check "a program with warnings still assembles" (match r with Ok p -> values p = [ 0x4580 ] | Error _ -> false) (show r))

(* §5.10.7 *)
let test_counting () =
  section "counting rule (§5.10.7)";
  let self _ = 1000 in
  let std = A.standard_counter in
  check "counter: an instruction counts 1" (std self (A.Instr { mnemonic = "LDI"; alias = false }) = 1) "";
  check "counter: an alias counts 1" (std self (A.Instr { mnemonic = "NOP"; alias = true }) = 1) "";
  check "counter: label, .define, .wrap_target, .wrap, .config, macro definition count 0"
    (List.for_all
       (fun n -> std self n = 0)
       [ A.Label "l"; A.Define "d"; A.Wrap_target; A.Wrap; A.Config "SHIFT_CTL"; A.Macro_def "M" ])
    "";
  let rec real n = std real n in
  check "counter: a macro counts the words of its expansion (nested included)"
    (real
       (A.Expansion
          { name = "M"
          ; body =
              [ A.Instr { mnemonic = "LDI"; alias = false }
              ; A.Label "x"
              ; A.Instr { mnemonic = "INC"; alias = true }
              ; A.Expansion { name = "N"; body = [ A.Instr { mnemonic = "NOP"; alias = true } ] }
              ]
          })
    = 3)
    "";
  let src =
    lines
      [ ".define N 3"
      ; ".config SHIFT_CTL, N"
      ; ".macro TWO r"
      ; "        INC r"
      ; "        DEC r"
      ; ".endm"
      ; "start:"
      ; "        .wrap_target"
      ; "        TWO X"
      ; "        NOP"
      ; "        TWO Y"
      ; "        .wrap"
      ]
  in
  guard "program: 2 macro invocations of 2 words + 1 alias + directives = 5 words" (fun () ->
      let r = asm src in
      check "program: 2 macro invocations of 2 words + 1 alias + directives = 5 words"
        (match r with
         | Ok p ->
           let row = A.count_row p in
           values p = [ 0xA001; 0xA801; 0x2500; 0xA401; 0xAC01 ]
           && A.count p = 5 && row.A.total = 5 && row.A.macro_expansions = 2
           && List.sort compare row.A.per_class = [ "ALU", 4; "JMP", 1 ]
         | Error _ -> false)
        (show r));
  guard "program of directives, labels and a macro definition only counts 0" (fun () ->
      let r = asm (lines [ ".define N 3"; ".config SHIFT_CTL, 0"; ".macro M"; "  NOP"; ".endm"; "l1:"; "l2:" ]) in
      check "program of directives, labels and a macro definition only counts 0"
        (match r with Ok p -> p.A.words = [] && A.count p = 0 | Error _ -> false)
        (show r));
  section "macros: local labels, nesting, listing chain, recursion";
  let local =
    lines
      [ ".macro DLY n" (* 1 *)
      ; "        LDI X, #n" (* 2 *)
      ; "loop:   DJNZ X, loop" (* 3 *)
      ; ".endm" (* 4 *)
      ; "loop:   NOP" (* 5 *)
      ; "        DLY 3" (* 6 *)
      ; "        DLY 5" (* 7 *)
      ; "        JMP loop" (* 8 *)
      ]
  in
  guard "local labels: each expansion gets its own 'loop', the global 'loop' is untouched" (fun () ->
      let r = asm local in
      check "local labels: each expansion gets its own 'loop', the global 'loop' is untouched"
        (match r with Ok p -> values p = [ 0x2500; 0x8003; 0xC002; 0x8005; 0xC004; 0x0500 ] | Error _ -> false)
        (show r));
  guard "listing: a macro word maps to its body line and invocation" (fun () ->
      let p = get (asm local) in
      let w = List.nth p.A.words 4 in
      check "listing: a macro word maps to its body line and invocation"
        (w.A.src.A.line = 3 && w.A.chain = [ "DLY", { A.file = "t.s"; line = 7 } ])
        (A.lst_text p));
  let nested =
    lines
      [ ".macro INNER r"; "        INC r"; ".endm"; ".macro OUTER"; "        INNER X"; "        INNER Y"
      ; "        NOP"; ".endm"; "        OUTER" ]
  in
  guard "nested macros: words, expansions and the invocation chain" (fun () ->
      let r = asm nested in
      check "nested macros: words, expansions and the invocation chain"
        (match r with
         | Ok p ->
           let w0 = List.hd p.A.words in
           values p = [ 0xA001; 0xA401; 0x2500 ]
           && (A.count_row p).A.macro_expansions = 3
           && w0.A.src.A.line = 2
           && w0.A.chain = [ "INNER", { A.file = "t.s"; line = 5 }; "OUTER", { A.file = "t.s"; line = 9 } ]
         | Error _ -> false)
        (show r));
  error "recursion: a macro that invokes itself" A.E_recursion 3 (lines [ ".macro A"; "  NOP"; "  A"; ".endm"; "  A" ]);
  error "recursion: A invokes B invokes A" A.E_recursion 5
    (lines [ ".macro A"; "  B"; ".endm"; ".macro B"; "  A"; ".endm"; "  A" ]);
  error "macro invoked with the wrong number of arguments" A.E_macro 4 (lines [ ".macro M a, b"; "  NOP"; ".endm"; "  M 1" ]);
  error "macro definition without .endm" A.E_macro 1 (lines [ ".macro M"; "  NOP" ])

(* §5.10.8: known-size firmware, macros and aliases included; red first with planted miscounts *)
let test_calibration () =
  section "count-table calibration (§5.10.8)";
  let set = [ "fixtures/uart_tx.s", 10; "fixtures/i2c_rd.s", 12; "fixtures/usb_token.s", 17; "fixtures/uart_tx_macro.s", 10 ] in
  let progs () = List.map (fun (f, n) -> get (assemble_file f), n) set in
  let show_cal cal =
    String.concat "; "
      (List.map
         (fun (c : A.calibration) ->
           Printf.sprintf "%s expected %d counted %d emitted %d %s" c.A.cal_program c.A.expected c.A.counted c.A.emitted
             (if c.A.cal_ok then "ok" else "MISCOUNT"))
         cal)
  in
  guard "calibration passes with the standard counter on all four programs" (fun () ->
      let cal = A.calibrate (progs ()) in
      check "calibration passes with the standard counter on all four programs"
        (List.length cal = 4 && List.for_all (fun (c : A.calibration) -> c.A.cal_ok) cal)
        (show_cal cal));
  guard "uart_tx_macro.s: same words as uart_tx.s, 3 expansions, records in source order" (fun () ->
      let f = "fixtures/uart_tx_macro.s" in
      let text = read_file f in
      let p = get (assemble_file f) in
      let at i = List.nth p.A.words i in
      let l s = { A.file = f; line = line_of text s } in
      check "uart_tx_macro.s: same words as uart_tx.s, 3 expansions, records in source order"
        (values p = uart_words
        && (A.count_row p).A.macro_expansions = 3
        && p.A.records = [ A.Rec_config { name = "SHIFT_CTL"; addr = 0; value = 8 }; A.Rec_wrap_target 0; A.Rec_wrap 9 ]
        && (at 5).A.src = l "OUTB pin"
        && (at 5).A.chain = [ "TXBIT", l "TXBIT vp0" ]
        && (at 8).A.src = l "SETV pin=level"
        && (at 8).A.chain = [ "TICKSET", l "TICKSET pin, 1"; "STOPBIT", l "STOPBIT vp0" ])
        (A.lst_text p));
  let std = A.standard_counter in
  let planted : (string * A.counter) list =
    [ "a macro counted as one word", (fun self n -> match n with A.Expansion _ -> 1 | _ -> std self n)
    ; "a .wrap counted as a word", (fun self n -> match n with A.Wrap -> 1 | _ -> std self n)
    ; "a .wrap_target counted as a word", (fun self n -> match n with A.Wrap_target -> 1 | _ -> std self n)
    ; "a label counted as a word", (fun self n -> match n with A.Label _ -> 1 | _ -> std self n)
    ; "a .define counted as a word", (fun self n -> match n with A.Define _ -> 1 | _ -> std self n)
    ; "a .config counted as a word", (fun self n -> match n with A.Config _ -> 1 | _ -> std self n)
    ; "a macro definition counted as a word", (fun self n -> match n with A.Macro_def _ -> 1 | _ -> std self n)
    ; "an alias counted as 0 words", (fun self n -> match n with A.Instr { alias = true; _ } -> 0 | _ -> std self n)
    ]
  in
  List.iter
    (fun (what, counter) ->
      let name = Printf.sprintf "planted miscount (%s) makes the calibration FAIL" what in
      guard name (fun () ->
          let cal = A.calibrate ~counter (progs ()) in
          check name (List.exists (fun (c : A.calibration) -> not c.A.cal_ok) cal) (show_cal cal)))
    planted

let with_temp_source content f =
  let path = Filename.temp_file "pasm_test_" ".s" in
  let base = Filename.remove_extension path in
  let outs = [ base ^ ".hex"; base ^ ".lst"; base ^ ".cfg" ] in
  Out_channel.with_open_bin path (fun oc -> output_string oc content);
  Fun.protect
    ~finally:(fun () -> List.iter (fun g -> if Sys.file_exists g then Sys.remove g) (path :: outs))
    (fun () -> f path base)

let test_cli () =
  section "pasm command line (FILE.hex, FILE.lst, FILE.cfg, JSON row; errors)";
  let name = "pasm uart_tx.s: exit 0, .hex = listed words, .lst maps address to file:line, .cfg = wrap records" in
  guard name (fun () ->
      let text = read_file "fixtures/uart_tx.s" in
      with_temp_source text (fun path base ->
          let rc = A.main [| "pasm"; path |] in
          let hex = read_file (base ^ ".hex") in
          let lst = read_file (base ^ ".lst") in
          let cfg = read_file (base ^ ".cfg") in
          let lst_words = List.filter (fun l -> l <> "" && l.[0] <> ';') (String.split_on_char '\n' lst) in
          let lst_ok =
            List.length lst_words = 10
            && List.for_all2
                 (fun (i, w) l ->
                   let prefix = Printf.sprintf "%02X %04X %s:%d " i w path (line_of text (marker i w)) in
                   String.length l >= String.length prefix && String.sub l 0 (String.length prefix) = prefix)
                 (List.mapi (fun i w -> i, w) uart_words)
                 lst_words
          in
          check name
            (rc = 0
            && hex = String.concat "" (List.map (Printf.sprintf "%04X\n") uart_words)
            && lst_ok
            && cfg = "wrap_target 0x00\nwrap 0x09\n")
            (Printf.sprintf "rc=%d\nhex=%s\nlst=%s\ncfg=%s" rc hex lst cfg)));
  let name = "pasm --tw 7 usb_token.s: exit 0, same 17 words" in
  guard name (fun () ->
      with_temp_source (read_file "fixtures/usb_token.s") (fun path base ->
          let rc = A.main [| "pasm"; "--tw"; "7"; "--r"; "0.8"; path |] in
          check name (rc = 0 && read_file (base ^ ".hex") = String.concat "" (List.map (Printf.sprintf "%04X\n") usb_words)) ""));
  let name = "pasm: an error exits non-zero and writes no .hex/.lst/.cfg" in
  guard name (fun () ->
      with_temp_source "NOP\nJMP TICK, 0\n" (fun path base ->
          let rc = A.main [| "pasm"; path |] in
          check name
            (rc <> 0 && not (List.exists (fun e -> Sys.file_exists (base ^ e)) [ ".hex"; ".lst"; ".cfg" ]))
            (Printf.sprintf "rc=%d" rc)));
  let name = "pasm --prog-depth 8 on a 10-word program: exit non-zero" in
  guard name (fun () ->
      with_temp_source (read_file "fixtures/uart_tx.s") (fun path base ->
          let rc = A.main [| "pasm"; "--prog-depth"; "8"; path |] in
          check name (rc <> 0 && not (Sys.file_exists (base ^ ".hex"))) (Printf.sprintf "rc=%d" rc)));
  let name = "pasm: usage errors exit 2" in
  guard name (fun () ->
      let a = A.main [| "pasm" |]
      and b = A.main [| "pasm"; "--tw"; "9"; "x.s" |]
      and c = A.main [| "pasm"; "--prog-depth"; "300"; "x.s" |] in
      check name (a = 2 && b = 2 && c = 2) (Printf.sprintf "%d %d %d" a b c))

let () =
  test_examples ();
  test_reference_programs ();
  test_errors ();
  test_warnings ();
  test_counting ();
  test_calibration ();
  test_cli ();
  Printf.printf "%d checks, %d failed\n" !checks !failures;
  if !failures > 0 then (
    print_endline "SOME FAILED";
    exit 1)
  else print_endline "ALL PASSED"
