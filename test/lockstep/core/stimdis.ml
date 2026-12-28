(* stimdis.exe (W4-D V2 core bench, role 乙, 2026-11-21): a reading aid for the mismatch reports of
   docs/plans/w4-d-v2/mismatch/ (not a test, not a checker; it decides nothing). For a stimulus file it prints every
   row with an OP: program writes (type 0) as "core n pc a: word w CLASS fields" with the instruction decoded by
   Modelrun_model.Decode (the decoder of isa §5.1-5.7 that the scope checker dv2.exe also uses), every other OP by its
   kind (isa A.8: types 1-6) with the field values as sent; and the reset rows. Field names are those of the isa's
   encoding tables (§4, §5): inv = the inverted-condition bit, c = condition, t = target, m/a/o of WAIT, r = register,
   n = immediate, p/g of ALU, e/s = side-set, k = ASSERT/FAIL code.
     usage: stimdis.exe STIM [--rows K-L]   (default every row) *)
open Modelrun_model
module L = Lockstep

let sp = Printf.sprintf

let instr w =
  let b x = if x then 1 else 0 in
  match Decode.decode w with
  | Decode.Jmp { inv; c; t } -> sp "JMP inv=%d c=%d t=0x%02X" (b inv) c t
  | Decode.Wait { inv; c; m; a; o } -> sp "WAIT inv=%d c=%d m=%d a=%d o=%d" (b inv) c m (b a) o
  | Decode.Inbc { inv; c; e; s } -> sp "INBC inv=%d c=%d e=%d s=0x%X" (b inv) c (b e) s
  | Decode.Assert { inv; c; k } -> sp "ASSERT inv=%d c=%d k=%d" (b inv) c k
  | Decode.Ldi { r; n } -> sp "LDI r=%d n=0x%03X" r n
  | Decode.Alu { p; g; n } -> sp "ALU p=%d g=%d n=0x%03X" p g n
  | Decode.Djnz { t } -> sp "DJNZ t=0x%02X" t
  | Decode.Outb { v; e; s } -> sp "OUTB v=%d e=%d s=0x%X" v (b e) s
  | Decode.Inb { v; e; s } -> sp "INB v=%d e=%d s=0x%X" v (b e) s
  | Decode.Pull { r; e; s } -> sp "PULL r=%d e=%d s=0x%X" r (b e) s
  | Decode.Push { r; e; s } -> sp "PUSH r=%d e=%d s=0x%X" r (b e) s
  | Decode.Evtw { m } -> sp "EVTW m=0x%02X" m
  | Decode.Evts { m } -> sp "EVTS m=0x%02X" m
  | Decode.Evtc { m } -> sp "EVTC m=0x%02X" m
  | Decode.Set { kind; m; v } -> sp "%s m=0x%X v=0x%X" (match kind with 0 -> "SETV" | 1 -> "SETD" | _ -> "SETX") m v
  | Decode.Ext { g; n } -> sp "EXT g=%d n=%d" g n
  | Decode.Mov { d; s } -> sp "MOV d=%d s=%d" d s
  | Decode.Cfgw { g; a } -> sp "CFGW g=%d a=0x%02X" g a
  | Decode.Ctl { b = bb; s } -> sp "CTL b=%d s=0x%X" bb s
  | Decode.Outcrc { n } -> sp "OUTCRC n=%d" n
  | Decode.Init { o; p; v } -> sp "INIT o=%d p=%d v=%d" (b o) p v
  | Decode.Illegal { row } -> sp "ILLEGAL (%s)" row

let op_text (o : Model.op) =
  let u = o.Model.addr lsr 8 and low = o.Model.addr land 0xFF and d = o.Model.data in
  match o.Model.typ with
  | 0 -> sp "WPROG core %d pc 0x%02X: word 0x%04X %s" u low d (instr d)
  | 1 -> sp "WCFG unit %d addr 0x%02X data 0x%04X" u low d
  | 2 ->
    sp "CTRL unit %d sub %d%s data 0x%04X" u low
      (match low with 1 -> " (START)" | 2 -> " (STOP)" | 3 -> " (STEP)" | 4 -> " (RESET)" | 5 | 6 -> " (MODE)" | _ -> "")
      d
  | 3 -> sp "PUSH unit %d low 0x%02X data 0x%04X" u low d
  | 4 -> sp "POP unit %d low 0x%02X data 0x%04X" u low d
  | 5 -> sp "WEVT addr 0x%03X set 0x%02X clear 0x%02X" o.Model.addr (d land 0xFF) (d lsr 8)
  | 6 ->
    sp "WREG unit %d index %d%s data 0x%04X" u low
      (match low with 0 -> " (X)" | 1 -> " (Y)" | 2 -> " (TR)" | 3 -> " (PC)" | 4 -> " (FLAG_CLR)" | _ -> "")
      d
  | t -> sp "type %d addr 0x%03X data 0x%04X" t o.Model.addr d

let () =
  let args = List.tl (Array.to_list Sys.argv) in
  let path, lo, hi =
    match args with
    | [ p ] -> (p, 0, max_int)
    | [ p; "--rows"; r ] -> (
        match String.split_on_char '-' r with
        | [ a; b ] -> (p, int_of_string a, int_of_string b)
        | _ -> prerr_endline "usage: stimdis.exe STIM [--rows K-L]"; exit 2)
    | _ -> prerr_endline "usage: stimdis.exe STIM [--rows K-L]"; exit 2
  in
  let t = try L.Stim.read path with L.Stim.Bad m -> prerr_endline ("STIMDIS ERROR: " ^ m); exit 2 in
  let n = Array.length t.L.Stim.rows in
  Printf.printf "STIMDIS %s rows=%d (rows with an OP or a reset; isa A.8 OP types)\n" (Filename.basename path) n;
  Array.iteri
    (fun k (r : L.Stim.row) ->
       if k >= lo && k <= hi then
         match r.L.Stim.op with
         | Some o -> Printf.printf "row %d: %s\n" k (op_text o)
         | None -> if r.L.Stim.rst <> L.Stim.Run then Printf.printf "row %d: reset %s\n" k (L.Stim.rst_to_string r.L.Stim.rst))
    t.L.Stim.rows
