(* Shared helpers of the batch-2 bin predicates (W4-N role 己, 2026-11-22; contract tools/coverage/pred/README.md P.3:
   a predicate reads only its view). Not a batch. Adds to Pv (batch 1) what the areas CLS, CFG, WAIT, TICK, T, SHIFT,
   INIT and REF need; written from isa 2.4, 2.15, 3.5, 3.8, 4.2-4.19, 7.2-7.8 directly, without the model's code. *)
module P = Lockstep.Pred
module B = Lockstep.Conv.Builder
open Modelrun_model
open Pv

let hit b = if b then P.one else []
let any f = List.exists f cores
let thr4 x = if x = 0 then 16 else x
let osr_thr v i = Option.map (fun s -> thr4 (fld s 3 0)) (cfg v i 0)
let isr_thr v i = Option.map (fun s -> thr4 (fld s 7 4)) (cfg v i 0)
let hb w = (w lsr 8) land 0xFF
let mask n = if n >= 16 then 0xFFFF else (1 lsl n) - 1
let sext10 n = if n land 0x200 <> 0 then n - 0x400 else n

(* an instruction that issues and retires in this row (1 cycle), not under a per-core RESET of its core *)
let ret1 v i = issue_x v i && retire_x v i
let w1 v i = if ret1 v i then cb v i "DOUT" else None

(* the word retiring in this row (any cycle count), not under a per-core RESET *)
let wret v i = if retire_x v i then cb v i "DOUT" else None

(* rows of isa 5.2 (Pv.row_of) by class *)
let rw w = row_of w
let is_ldi w = rw w = Some 7
let is_alu w = rw w = Some 8
let is_djnz w = rw w = Some 9
let is_outb w = rw w = Some 13
let is_inb w = rw w = Some 15
let is_pp w = rw w = Some 17
let is_pull w = is_pp w && not (bit w 7)
let is_push w = is_pp w && bit w 7
let is_evtw w = rw w = Some 18
let is_setv w = rw w = Some 19
let is_setd w = rw w = Some 20
let is_setx w = rw w = Some 21
let is_evts w = rw w = Some 23
let is_evtc w = rw w = Some 24
let is_ext w = rw w = Some 25
let is_mov w = rw w = Some 26
let is_cfgw w = rw w = Some 28
let is_ctl w = rw w = Some 30
let is_outcrc w = rw w = Some 32
let is_init w = rw w = Some 33

(* register value by the MOV / LDI / PULL codes: (LDI, PULL) r: 0 X, 1 Y, 2 TR, 3 OSR; MOV d/s: 0 X, 1 Y, 2 ISR, 3 OSR,
   4 TR, (s only) 5 PIDREG *)
let mov_name = function 0 -> "X" | 1 -> "Y" | 2 -> "ISR" | 3 -> "OSR" | 4 -> "TR" | 5 -> "PIDREG" | _ -> "?"
let ldi_name = function 0 -> "X" | 1 -> "Y" | 2 -> "TR" | _ -> "OSR"
let pull_name = function 0 -> "OSR" | 1 -> "X" | 2 -> "Y" | _ -> "TR"
let push_name = function 0 -> "ISR" | 1 -> "X" | 2 -> "Y" | _ -> "PIDREG"

(* the host WCFG of this row to core i address a (accepted or not): Some data *)
let wcfg_to v i a = match wcfg v with Some (u, a', d) when u = i && a' = a -> Some d | _ -> None
let host_wcfg_core v i = match wcfg v with Some (u, a, _) when u = i -> Some a | _ -> None

(* a CFGW of core i retiring in this row (not under a per-core RESET): (address, value of the source register) *)
let cfgw_ret v i =
  match wret v i with
  | Some w when is_cfgw w ->
    let a = w land 0x3F in
    Option.map (fun x -> (a, x)) (cb v i (if bit w 6 then "Y" else "X"))
  | _ -> None

(* a write of configuration address a of core i in this row: a host WCFG or a retiring CFGW *)
let cfg_written v i a = wcfg_to v i a <> None || (match cfgw_ret v i with Some (a', _) -> a' = a | None -> false)

(* isa 7.6: an NCO restart of core i in this row (a write of NCO_PER_L or NCO_PER_H, in any run state) *)
let restart v i = cfg_written v i 0x02 || cfg_written v i 0x03

(* the 16.8 values as held in the cycle, clamped (isa 7.2) *)
let nco_p v i = let* l = cfg v i 0x02 in let* h = cfg v i 0x03 in Some (max 0x100 ((h lsl 16) lor l))
let nco_h v i = let* l = cfg v i 0x04 in let* h = cfg v i 0x05 in Some (max 0x100 ((h lsl 16) lor l))
let nco_h_raw v i = let* l = cfg v i 0x04 in let* h = cfg v i 0x05 in Some ((h lsl 16) lor l)
let nco_p_raw v i = let* l = cfg v i 0x02 in let* h = cfg v i 0x03 in Some ((h lsl 16) lor l)

(* the WAIT retiring in this row on its met path (isa 4.3: m = 00 always; m = 01 / 10: the condition true in the
   retire cycle) *)
let wait_met_ret v i =
  match wret v i with
  | Some w when is_wait w -> if wait_m w = 0 then Some w else (match cval v i w with Some true -> Some w | _ -> None)
  | _ -> None

(* isa 3.5.7: an anchoring WAIT met in this row (the anchor cycle d) *)
let anchor v i = match wait_met_ret v i with Some w -> bit w 4 | None -> false

(* the end of an INIT hold in this row (INIT_HOLD 1 before, 0 after; isa 4.19) *)
let init_end v i = cb v i "INIT_HOLD" = Some 1 && ca v i "INIT_HOLD" = Some 0

(* a WAIT with m = 01 that is a timeout WAIT (TR as held >= 1) *)
let tmo_wait v i w = is_wait w && wait_m w = 1 && (match cb v i "TR" with Some t -> t >= 1 | None -> false)

let tsrc v i = cfg_bit v i 0x01 4
let k_t v i = Option.map (fun x -> x land 0xF) (cfg v i 0x01)

(* state carried per core over rows, reset by a chip reset row *)
let per_core init = Array.make 3 init
let on_rst (v : P.view) a init = if v.P.rst then Array.fill a 0 (Array.length a) init

(* the labels l1 for which a test holds *)
let sel l = List.filter_map (fun (lab, b) -> if b then Some lab else None) l

(* stimuli helpers: [seq c0 ops] puts one OP per counter from c0 *)
let seq c0 ops = List.mapi (fun k o -> (c0 + k, o)) ops
let cfgs i c0 l = List.mapi (fun k (a, d) -> (c0 + k, B.wcfg i a d)) l

let tick_d = mf (fun m -> m.Model.tick_d)
let v16 x = x land 0xFFFF
let cfgn a = sp "CFG.0x%02X" a

(* the ALU result (isa 4.7) as an unbounded integer: R op sext(imm10) *)
let alu_res w r =
  let n = sext10 (w land 0x3FF) in
  match fld w 12 11 with 0 -> r + n | 1 -> r - n | 2 -> r land v16 n | _ -> r lxor v16 n

(* the stored bits of a per-core configuration address (isa 2.15.3; PCW = 8): the possible masks (NCO_CTL.FOLLOW_EN
   reads 0 unless FOLLOW is in RTL); [] for an unused address *)
let cfg_masks a =
  match a with
  | 0x00 -> [ 0x3FFF ]
  | 0x01 -> [ 0x1F ]
  | 0x02 | 0x04 | 0x09 | 0x0A | 0x0B | 0x0C | 0x10 | 0x11 | 0x19 -> [ 0xFFFF ]
  | 0x03 | 0x05 -> [ 0xFF ]
  | 0x06 -> [ 0xF1; 0xF3 ]
  | 0x08 | 0x18 -> [ 0x1F ]
  | 0x0D -> [ 0x3FF ]
  | 0x0E | 0x15 -> [ 1 ]
  | 0x12 -> [ 0xF ]
  | 0x13 | 0x14 -> [ 0x3F ]
  | _ -> []

let core_addrs = [ 0x00; 0x01; 0x02; 0x03; 0x04; 0x05; 0x06; 0x08; 0x09; 0x0A; 0x0B; 0x0C; 0x0D; 0x0E; 0x10; 0x11; 0x12; 0x13; 0x14; 0x15; 0x18; 0x19 ]
let stored_ok a d y = List.exists (fun m -> y = d land m) (cfg_masks a)

(* OP_REJ (isa A.8): set at the edge after the OP; "accepted" here = 0 before and after *)
let rej_after v = av v "OP_REJ" = Some 1
let rej_none v = bv v "OP_REJ" = Some 0 && av v "OP_REJ" = Some 0

(* a rejection that shows (fix 3, review docs/plans/w4-n-pred2-review/review.md Y3): OP_REJ is chip-wide and sticky,
   cleared only by WREG ERR_CLR (isa line 1123), so a rejection is visible only as OP_REJ rising, 0 before and 1 after *)
let rej_rise v = bv v "OP_REJ" = Some 0 && av v "OP_REJ" = Some 1

(* the register a firmware instruction retiring in this row writes, and its value (LDI, ALU, MOV, PULL, EXT, DJNZ;
   isa 4.6-4.15); r is "X", "Y" or "TR" *)
let fw_val v i r =
  match wret v i with
  | Some w ->
    if is_ldi w && ldi_name (fld w 12 11) = r then Some (w land 0x7FF)
    else if is_alu w && (if bit w 10 then "Y" else "X") = r then Option.map (fun x -> v16 (alu_res w x)) (cb v i r)
    else if is_mov w && fld w 5 3 <= 4 && mov_name (fld w 5 3) = r then cb v i (mov_name (fld w 2 0))
    else if is_pull w && pull_name (fld w 6 5) = r && (match cb v i "TXF.COUNT" with Some n -> n > 0 | None -> false) then cb v i "TXF.0"
    else if is_ext w && (if bit w 4 then "Y" else "X") = r then Option.map (fun x -> x land mask (fld w 3 0 + 1)) (cb v i "ISR")
    else if is_djnz w && r = "X" then Option.map (fun x -> v16 (x - 1)) (cb v i "X")
    else None
  | None -> None

(* the case-5 tick of isa 7.3.1 (s = ACC + 256 >= p), as it would be in this row, from ACC and p as held *)
let raw_tick v i = match cb v i "ACC", nco_p v i with Some a, Some p -> a + 256 >= p | _ -> false

(* a B1 configuration address (isa 2.15.3 effect column "B1"; BE_PINS for the engine) *)
let b1_addr a = (a >= 0x08 && a <= 0x0D) || a = 0x13
let b1_write v i =
  match wcfg v with
  | Some (u, a, _) when u = i && b1_addr a -> Some a
  | _ -> (match cfgw_ret v i with Some (a, _) when b1_addr a -> Some a | _ -> None)

(* the red step of a new batch (test first): every predicate of the list replaced by one that never hits; a batch
   registers [stub preds] for its red run and [preds] after it (W4-N batch 2) *)
let stub (l : P.pred list) = List.map (fun (p : P.pred) -> { p with P.make = (fun () _ -> []) }) l
