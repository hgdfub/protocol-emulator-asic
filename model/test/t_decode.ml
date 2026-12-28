(* Decoder tests: hex examples of isa chapter 4 / 4.22 / 10.6.6 and the word counts of isa 5.2 / 5.6 *)
open Protoemu_model
open H
module D = Decode

let cls w = D.class_name (D.decode w)

(* (word, expected class, field check) *)
let examples : (int * string * (D.instr -> bool)) list =
  let open D in
  [ 0x2500, "JMP", (function Jmp { inv = true; c = 5; t = 0 } -> true | _ -> false);
    0x0510, "JMP", (function Jmp { inv = false; c = 5; t = 0x10 } -> true | _ -> false);
    0x3720, "JMP", (function Jmp { inv = true; c = 23; t = 0x20 } -> true | _ -> false);
    0x1FFF, "JMP", (function Jmp { inv = false; c = 31; t = 0xFF } -> true | _ -> false);
    0x0A01, "JMP", (function Jmp { inv = false; c = 10; t = 1 } -> true | _ -> false);
    0x2A11, "JMP", (function Jmp { inv = true; c = 10; t = 0x11 } -> true | _ -> false);
    0x4000, "WAIT", (function Wait { inv = false; c = 0; m = 0; a = false; o = 0 } -> true | _ -> false);
    0x4510, "WAIT", (function Wait { inv = false; c = 5; m = 0; a = true; o = 0 } -> true | _ -> false);
    0x6520, "WAIT", (function Wait { inv = true; c = 5; m = 1; a = false; o = 0 } -> true | _ -> false);
    0x6500, "WAIT", (function Wait { inv = true; c = 5; m = 0; a = false } -> true | _ -> false);
    0x4140, "WAIT", (function Wait { c = 1; m = 2 } -> true | _ -> false);
    0x4240, "WAIT", (function Wait { c = 2; m = 2 } -> true | _ -> false);
    0x4310, "WAIT", (function Wait { c = 3; m = 0; a = true; o = 0 } -> true | _ -> false);
    0x431A, "WAIT", (function Wait { c = 3; a = true; o = 0xA } -> true | _ -> false);
    0x4403, "WAIT", (function Wait { c = 4; o = 3 } -> true | _ -> false);
    0x4E10, "WAIT", (function Wait { c = 14; a = true } -> true | _ -> false);
    0x7020, "WAIT", (function Wait { inv = true; c = 16; m = 1 } -> true | _ -> false);
    0x4930, "WAIT", (function Wait { c = 9; m = 1; a = true } -> true | _ -> false);
    0x5330, "WAIT", (function Wait { c = 19; m = 1; a = true } -> true | _ -> false);
    0x6A10, "WAIT", (function Wait { inv = true; c = 10; m = 0; a = true } -> true | _ -> false);
    0x6E00, "WAIT", (function Wait { inv = true; c = 14; m = 0 } -> true | _ -> false);
    0x7180, "INBC", (function Inbc { inv = true; c = 17; e = false; s = 0 } -> true | _ -> false);
    0x6A80, "INBC", (function Inbc { inv = true; c = 10 } -> true | _ -> false);
    0x4580, "INBC", (function Inbc { inv = false; c = 5 } -> true | _ -> false);
    0x6580, "INBC", (function Inbc { inv = true; c = 5 } -> true | _ -> false);
    0x48C1, "ASSERT", (function Assert { inv = false; c = 8; k = 1 } -> true | _ -> false);
    0x65C5, "ASSERT", (function Assert { inv = true; c = 5; k = 5 } -> true | _ -> false);
    0x8008, "LDI", (function Ldi { r = 0; n = 8 } -> true | _ -> false);
    0x8FFF, "LDI", (function Ldi { r = 1; n = 0x7FF } -> true | _ -> false);
    0x907D, "LDI", (function Ldi { r = 2; n = 125 } -> true | _ -> false);
    0x99FE, "LDI", (function Ldi { r = 3; n = 0x1FE } -> true | _ -> false);
    0xA001, "ALU", (function Alu { p = 0; g = 0; n = 1 } -> true | _ -> false);
    0xAC01, "ALU", (function Alu { p = 1; g = 1; n = 1 } -> true | _ -> false);
    0xB380, "ALU", (function Alu { p = 2; g = 0; n = 0x380 } -> true | _ -> false);
    0xBBFF, "ALU", (function Alu { p = 3; g = 0; n = 0x3FF } -> true | _ -> false);
    0xAA00, "ALU", (function Alu { p = 1; g = 0; n = 0x200 } -> true | _ -> false);
    0xC004, "DJNZ", (function Djnz { t = 4 } -> true | _ -> false);
    0xC400, "OUTB", (function Outb { v = 0; e = false; s = 0 } -> true | _ -> false);
    0xC431, "OUTB", (function Outb { v = 1; e = true; s = 1 } -> true | _ -> false);
    0xC560, "INB", (function Inb { v = 3; e = false } -> true | _ -> false);
    0xC530, "INB", (function Inb { v = 1; e = true; s = 0 } -> true | _ -> false);
    0xC600, "PULLPUSH", (function Pull { r = 0; e = false } -> true | _ -> false);
    0xC660, "PULLPUSH", (function Pull { r = 3 } -> true | _ -> false);
    0xC611, "PULLPUSH", (function Pull { r = 0; e = true; s = 1 } -> true | _ -> false);
    0xC680, "PULLPUSH", (function Push { r = 0 } -> true | _ -> false);
    0xC6A0, "PULLPUSH", (function Push { r = 1 } -> true | _ -> false);
    0xC6E0, "PULLPUSH", (function Push { r = 3 } -> true | _ -> false);
    0xC703, "EVTW", (function Evtw { m = 3 } -> true | _ -> false);
    0xCC80, "EVTS", (function Evts { m = 0x80 } -> true | _ -> false);
    0xCD80, "EVTC", (function Evtc { m = 0x80 } -> true | _ -> false);
    0xC810, "SETV", (function Set { kind = 0; m = 1; v = 0 } -> true | _ -> false);
    0xC811, "SETV", (function Set { kind = 0; m = 1; v = 1 } -> true | _ -> false);
    0xC933, "SETD", (function Set { kind = 1; m = 3; v = 3 } -> true | _ -> false);
    0xCA44, "SETX", (function Set { kind = 2; m = 4; v = 4 } -> true | _ -> false);
    0xCE0A, "EXT", (function Ext { g = 0; n = 10 } -> true | _ -> false);
    0xCE1F, "EXT", (function Ext { g = 1; n = 15 } -> true | _ -> false);
    0xCF05, "MOV", (function Mov { d = 0; s = 5 } -> true | _ -> false);
    0xCF10, "MOV", (function Mov { d = 2; s = 0 } -> true | _ -> false);
    0xCF21, "MOV", (function Mov { d = 4; s = 1 } -> true | _ -> false);
    0xD000, "CFGW", (function Cfgw { g = 0; a = 0 } -> true | _ -> false);
    0xD040, "CFGW", (function Cfgw { g = 1; a = 0 } -> true | _ -> false);
    0xD042, "CFGW", (function Cfgw { g = 1; a = 2 } -> true | _ -> false);
    0xD103, "CTL", (function Ctl { b = 0; s = 3 } -> true | _ -> false);
    0xD110, "CTL", (function Ctl { b = 0; s = 0x10 } -> true | _ -> false);
    0xD181, "CTL", (function Ctl { b = 1; s = 1 } -> true | _ -> false);
    0xD188, "CTL", (function Ctl { b = 1; s = 8 } -> true | _ -> false);
    0xD200, "OUTCRC", (function Outcrc { n = 0 } -> true | _ -> false);
    0xD20F, "OUTCRC", (function Outcrc { n = 15 } -> true | _ -> false);
    0xD301, "INIT", (function Init { o = false; p = 0; v = 1 } -> true | _ -> false);
    0xD30C, "INIT", (function Init { o = true; p = 1; v = 0 } -> true | _ -> false);
  ]

let illegal_words =
  [ 0x0000; 0xFFFF; 0x0100; 0x2400; 0x4060; 0x7F7F; 0x40A0; 0x4080; 0x40C0; 0x4001; 0x4301; 0x4400;
    0x4581; 0xC100; 0xC200; 0xC300; 0xC301; 0xC480; 0xC401; 0xC580; 0xC501; 0xC601; 0xC700; 0xC800;
    0xC812; 0xC905; 0xCB00; 0xCC00; 0xCD00; 0xCE20; 0xCF40; 0xCF28; 0xCF06; 0xCF27; 0xD007; 0xD010;
    0xD053; 0xD080; 0xD100; 0xD180; 0xD121; 0xD190; 0xD210; 0xD310; 0xD400; 0xE000 ]

(* legal word count per class at TW = 8 (isa 5.2 "Words", 5.6) *)
let class_counts =
  [ "JMP", 13824; "WAIT", 636; "INBC", 918; "ASSERT", 3456; "LDI", 8192; "ALU", 8192; "DJNZ", 256;
    "OUTB", 68; "INB", 68; "PULLPUSH", 136; "EVTW", 255; "SETV", 80; "SETD", 80; "SETX", 80;
    "EVTS", 255; "EVTC", 255; "EXT", 32; "MOV", 30; "CFGW", 28; "CTL", 46; "OUTCRC", 16; "INIT", 16 ]

let run () =
  List.iter (fun (w, c, f) ->
      test (Printf.sprintf "decode.example.0x%04X.%s" w c) (fun () ->
          eqs "class" (cls w) c;
          ok "fields" (f (D.decode w))))
    examples;
  test "decode.illegal_words" (fun () ->
      List.iter (fun w -> ok (Printf.sprintf "0x%04X must be illegal (got %s)" w (cls w))
                    (not (D.is_legal w))) illegal_words);
  test "decode.class_counts_5_2" (fun () ->
      let tbl = Hashtbl.create 32 in
      for w = 0 to 0xFFFF do
        let c = cls w in
        Hashtbl.replace tbl c (1 + try Hashtbl.find tbl c with Not_found -> 0)
      done;
      List.iter (fun (c, n) -> eq ("count " ^ c) (try Hashtbl.find tbl c with Not_found -> 0) n) class_counts);
  test "decode.totals_5_6" (fun () ->
      let used = ref 0 in
      for w = 0 to 0xFFFF do if D.is_legal w then incr used done;
      eq "used words" !used 36919;
      eq "illegal words (reserved + free)" (65536 - !used) (5515 + 23102));
  test "decode.cfgw_fw_mask" (fun () ->
      for a = 0 to 63 do
        let legal = D.is_legal (0xD000 lor a) in
        eqb (Printf.sprintf "CFGW a=0x%02X legal" a) legal (a <= 6 || (a >= 8 && a <= 14))
      done)
