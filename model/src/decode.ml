(* Instruction decoder, written from isa.md 5.1-5.7 (bit map, field tables, legality predicates) alone.
   TW = PCW = 8 (PROG_DEPTH = 256), so no target bit is must-be-zero. *)

type instr =
  | Jmp of { inv : bool; c : int; t : int }
  | Wait of { inv : bool; c : int; m : int; a : bool; o : int }
  | Inbc of { inv : bool; c : int; e : bool; s : int }
  | Assert of { inv : bool; c : int; k : int }
  | Ldi of { r : int; n : int }
  | Alu of { p : int; g : int; n : int }
  | Djnz of { t : int }
  | Outb of { v : int; e : bool; s : int }
  | Inb of { v : int; e : bool; s : int }
  | Pull of { r : int; e : bool; s : int }
  | Push of { r : int; e : bool; s : int }
  | Evtw of { m : int }
  | Evts of { m : int }
  | Evtc of { m : int }
  | Set of { kind : int; m : int; v : int }
  | Ext of { g : int; n : int }
  | Mov of { d : int; s : int }
  | Cfgw of { g : int; a : int }
  | Ctl of { b : int; s : int }
  | Outcrc of { n : int }
  | Init of { o : bool; p : int; v : int }
  | Illegal of { row : string }

(* firmware-writable configuration addresses (isa 2.15.3): 0x00-0x06 and 0x08-0x0E *)
let fw_writable a = a <= 0x06 || (a >= 0x08 && a <= 0x0E)

let bits w hi lo = (w lsr lo) land ((1 lsl (hi - lo + 1)) - 1)
let bit w i = (w lsr i) land 1 = 1

(* side-set predicate shared by INBC, OUTB, INB, PULLPUSH: e = 1 or s = 0000 *)
let ss_ok e s = e || s = 0

let decode (w : int) : instr =
  let w = w land 0xFFFF in
  let inv = bit w 13 and c = bits w 12 8 in
  match bits w 15 14 with
  | 0b00 -> if c >= 5 then Jmp { inv; c; t = bits w 7 0 } else Illegal { row = "JMP c<5" }
  | 0b01 ->
    if not (bit w 7) then begin
      (* WAIT 01iccccc0mmaoooo *)
      let m = bits w 6 5 and a = bit w 4 and o = bits w 3 0 in
      if m = 3 then Illegal { row = "WAIT.rsvTR2" }
      else if c = 3 then (if o land 1 = 0 then Wait { inv; c; m; a; o } else Illegal { row = "WAIT EDGE o0" })
      else if c = 4 then (if o <> 0 then Wait { inv; c; m; a; o } else Illegal { row = "WAIT CHG o=0" })
      else if o = 0 then Wait { inv; c; m; a; o }
      else Illegal { row = "WAIT operand MBZ" }
    end
    else begin
      match bits w 6 5 with
      | 0b00 ->
        let e = bit w 4 and s = bits w 3 0 in
        if c >= 5 && ss_ok e s then Inbc { inv; c; e; s } else Illegal { row = "INBC predicate" }
      | 0b01 -> Illegal { row = "INBC.rsv" }
      | _ -> if c >= 5 then Assert { inv; c; k = bits w 5 0 } else Illegal { row = "ASSERT c<5" }
    end
  | 0b10 ->
    if not (bit w 13) then Ldi { r = bits w 12 11; n = bits w 10 0 }
    else Alu { p = bits w 12 11; g = bits w 10 10; n = bits w 9 0 }
  | _ -> (
      let op = bits w 13 8 and lo = bits w 7 0 in
      let e = bit w 4 and s = bits w 3 0 in
      match op with
      | 0x00 -> Djnz { t = lo }
      | 0x01 -> Illegal { row = "DJNZ.Y" }
      | 0x02 -> Illegal { row = "CALL" }
      | 0x03 -> Illegal { row = (if lo = 0 then "RET" else "free 0x03") }
      | 0x04 ->
        if bit w 7 then Illegal { row = "OUTB.rsvWT" }
        else if ss_ok e s then Outb { v = bits w 6 5; e; s }
        else Illegal { row = "OUTB e=0 s<>0" }
      | 0x05 ->
        if bit w 7 then Illegal { row = "INB.rsvWT" }
        else if ss_ok e s then Inb { v = bits w 6 5; e; s }
        else Illegal { row = "INB e=0 s<>0" }
      | 0x06 ->
        if not (ss_ok e s) then Illegal { row = "PULLPUSH e=0 s<>0" }
        else if bit w 7 then Push { r = bits w 6 5; e; s }
        else Pull { r = bits w 6 5; e; s }
      | 0x07 -> if lo <> 0 then Evtw { m = lo } else Illegal { row = "EVTW m=0" }
      | 0x08 | 0x09 | 0x0A ->
        let m = bits w 7 4 and v = bits w 3 0 in
        if m <> 0 && v land lnot m = 0 then Set { kind = op - 0x08; m; v } else Illegal { row = "SET predicate" }
      | 0x0B -> Illegal { row = "SET.rsvK3" }
      | 0x0C -> if lo <> 0 then Evts { m = lo } else Illegal { row = "EVTS m=0" }
      | 0x0D -> if lo <> 0 then Evtc { m = lo } else Illegal { row = "EVTC m=0" }
      | 0x0E -> if bits w 7 5 = 0 then Ext { g = bits w 4 4; n = bits w 3 0 } else Illegal { row = "EXT MBZ" }
      | 0x0F ->
        let d = bits w 5 3 and sr = bits w 2 0 in
        if bits w 7 6 <> 0 then Illegal { row = "MOV MBZ" }
        else if d <= 4 && sr <= 5 then Mov { d; s = sr }
        else if d <= 4 then Illegal { row = "MOV.rsvSRC" }
        else Illegal { row = "MOV d>4" }
      | 0x10 ->
        if bit w 7 then Illegal { row = "CFGR" }
        else
          let a = bits w 5 0 in
          if fw_writable a then Cfgw { g = bits w 6 6; a } else Illegal { row = "CFGW not FW" }
      | 0x11 ->
        let b = bits w 7 7 and sr = bits w 4 0 in
        if bits w 6 5 <> 0 then Illegal { row = "CTL MBZ" }
        else if sr = 0 then Illegal { row = "CTL s=0" }
        else if b = 1 && sr land 0x10 <> 0 then Illegal { row = "CTL.rsv" }
        else Ctl { b; s = sr }
      | 0x12 -> if bits w 7 4 = 0 then Outcrc { n = bits w 3 0 } else Illegal { row = "OUTCRC MBZ" }
      | 0x13 ->
        if bits w 7 4 = 0 then Init { o = bit w 3; p = bits w 2 2; v = bits w 1 0 }
        else Illegal { row = "INITF.rsv" }
      | _ -> Illegal { row = "free" })

let is_legal w = match decode w with Illegal _ -> false | _ -> true

let class_name = function
  | Jmp _ -> "JMP" | Wait _ -> "WAIT" | Inbc _ -> "INBC" | Assert _ -> "ASSERT" | Ldi _ -> "LDI"
  | Alu _ -> "ALU" | Djnz _ -> "DJNZ" | Outb _ -> "OUTB" | Inb _ -> "INB" | Pull _ | Push _ -> "PULLPUSH"
  | Evtw _ -> "EVTW" | Evts _ -> "EVTS" | Evtc _ -> "EVTC"
  | Set { kind = 0; _ } -> "SETV" | Set { kind = 1; _ } -> "SETD" | Set _ -> "SETX"
  | Ext _ -> "EXT" | Mov _ -> "MOV" | Cfgw _ -> "CFGW" | Ctl _ -> "CTL" | Outcrc _ -> "OUTCRC"
  | Init _ -> "INIT" | Illegal { row } -> "ILLEGAL:" ^ row
