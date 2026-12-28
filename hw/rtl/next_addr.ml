(* The isa §5.8 next-address, stall and condition equations ("template for the RTL decoder"),
   hw/README.md section 11.2. The term structure is written by hand from §5.8 (it is NOT the legal-row
   structure: the OUTB stall term, for example, covers OUTB.rsvWT too, 03s §12.4), so that ADDR and REN
   follow the raw template in trap cycles as well (isa §5.8, §3.3.6). Every bit position comes from the
   encoding module hw/isa: region terms from the fixed bits of the named rows at TW = 8 (where no target
   bit is fixed, so that at TW = 7 a JMP or DJNZ with t[7] = 1 still selects), the target slice from the
   build's TW. Semantics inside a field (vpin o[3:2] and level o[1] of the WAIT operand, the WAIT modes
   m = 00 / 01, mask bit n = vpin n) are the field value tables of isa §5.5.
   [Variant.Outb_row_mask] is a planted defect for the negative control only (the OUTB stall entry built
   from the OUTB row's own mask, bit 7 included). Since W4-D step D1 the multiplexers are mux2 trees
   (Mux_tree) and the two unread cond bits are tied into their leaf, for the product lint (hw/README.md
   section 15.7); the equations are unchanged. *)

open! Base
open Hardcaml
open Signal
module E = Protoemu_isa.Encoding
module G = E.Gates (Signal)

module Variant = struct
  type t =
    | Good
    | Outb_row_mask
  [@@deriving sexp_of]
end

type inputs =
  { d : Signal.t (* 16: DOUT *)
  ; cond : Signal.t (* 32: condition source k on bit k; bits EDGE and CHG are not read *)
  ; vis : Signal.t (* 4: VIS of vpins 0-3 through the current input select *)
  ; vis_prev : Signal.t (* 4: VIS_PREV of vpins 0-3 through the current input select *)
  ; xne1 : Signal.t
  ; texp : Signal.t
  ; outb_blk : Signal.t
  ; inb_blk : Signal.t
  ; tx_empty_b : Signal.t
  ; rx_full_b : Signal.t
  ; evt : Signal.t (* 8 *)
  ; init_hold : Signal.t
  ; halt : Signal.t
  ; n1 : Signal.t (* TW *)
  ; n2 : Signal.t (* TW *)
  }

type outputs =
  { q00 : Signal.t
  ; q01 : Signal.t
  ; edge : Signal.t
  ; chg : Signal.t
  ; c : Signal.t
  ; sel_t : Signal.t
  ; sel_s : Signal.t
  ; stall : Signal.t
  ; ren : Signal.t
  ; addr : Signal.t
  }

let fail fmt = Printf.ksprintf (fun s -> Stdlib.invalid_arg ("Next_addr: " ^ s)) fmt

(* bits fixed with equal values in every row: (mask, value) *)
let common (rows : E.row list) =
  let mask =
    List.fold rows ~init:0xFFFF ~f:(fun m (r : E.row) -> m land r.E.mask)
    land List.fold rows ~init:0xFFFF ~f:(fun m (r : E.row) ->
      let r0 = List.hd_exn rows in
      m land Stdlib.lnot (r.E.value lxor r0.E.value))
  in
  mask, (List.hd_exn rows).E.value land mask
;;

(* bits fixed in every row where at least two rows differ *)
let differing (rows : E.row list) =
  let fixed_all = List.fold rows ~init:0xFFFF ~f:(fun m (r : E.row) -> m land r.E.mask) in
  fixed_all land Stdlib.lnot (fst (common rows))
;;

let match_bits d (mask, value) = (d &: of_int ~width:16 mask) ==: of_int ~width:16 value

let same_pos (rows : E.row list) f =
  match List.filter_map rows ~f:(fun (r : E.row) -> List.Assoc.find r.E.field_pos ~equal:Char.equal f) with
  | [] -> fail "no row has field '%c'" f
  | p :: rest ->
    if not (List.for_all rest ~f:(fun q -> Poly.equal p q))
    then fail "field '%c' is not at the same position in every row" f
;;

let create ?(variant = Variant.Good) ~tw (i : inputs) =
  let r8 = E.row ~tw:8 in
  let rt = E.row ~tw in
  let d = i.d in
  if width d <> 16 then fail "d of width %d, not 16" (width d);
  if width i.n1 <> tw || width i.n2 <> tw then fail "n1, n2 must be %d bits" tw;
  (* the condition field and its invert bit: one position in every row that has them (isa §5.1) *)
  same_pos (E.layout ~tw:8 @ E.layout ~tw) 'c';
  same_pos (E.layout ~tw:8 @ E.layout ~tw) 'i';
  let jmp = r8 "JMP" in
  (* EDGE and CHG: the WAIT operand o (isa §5.5: vpin o[3:2], level o[1]; CHG mask bit n = vpin n) *)
  let o = G.field (r8 "WAIT") 'o' d in
  if width o <> 4 || width i.vis <> 4 || width i.vis_prev <> 4 then fail "WAIT.o, vis, vis_prev must be 4 bits";
  let changed = i.vis ^: i.vis_prev in
  let edge =
    Mux_tree.mux (select o 3 2) (List.init 4 ~f:(fun k -> bit changed k &: (bit i.vis k ==: bit o 1)))
  in
  let chg = reduce ~f:( |: ) (bits_lsb (o &: changed)) in
  (* the single condition multiplexer, invert after it *)
  let cidx = G.field jmp 'c' d in
  let n_src = Array.length E.cond_names in
  if n_src <> 1 lsl width cidx then fail "JMP.c selects among %d, not %d sources" (1 lsl width cidx) n_src;
  if width i.cond <> n_src then fail "cond must be %d bits" n_src;
  let e_idx = E.condition_index "EDGE"
  and c_idx = E.condition_index "CHG" in
  (* cond bits EDGE and CHG are not sources; they are read through an AND with 0 that is not folded, so
     that no bit of the cond vector is left unread in the generated Verilog (lint UNUSEDSIGNAL,
     hw/README.md section 15.7). The value of the leaf is edge (chg) in every simulator. *)
  let unread k = Signal.Unoptimized.( &: ) (bit i.cond k) gnd in
  let sources =
    List.init n_src ~f:(fun k ->
      if k = e_idx
      then edge |: unread k
      else if k = c_idx
      then chg |: unread k
      else bit i.cond k)
  in
  let c = Mux_tree.mux cidx sources ^: G.field jmp 'i' d in
  (* regions *)
  let q00 = G.fixed jmp d in
  let q01 =
    match_bits d (common (List.map [ "WAIT"; "WAIT.rsvTR2"; "INBC"; "INBC.rsv"; "ASSERT" ] ~f:r8))
  in
  let wait = G.fixed (r8 "WAIT") d in
  let m = G.field (r8 "WAIT") 'm' d in
  (* selT, selS *)
  let sel_t = q00 &: c |: (G.fixed (r8 "DJNZ") d &: i.xne1) in
  let sel_s = wait &: c &: (m <>:. 0) in
  (* the stall group of misc ops: P & mux4(S) over OUTB, INB, PULLPUSH, EVTW *)
  let group_rows = List.map [ "OUTB"; "INB"; "PULLPUSH"; "EVTW" ] ~f:r8 in
  let s_mask = differing group_rows in
  let s_lsb = Int.ctz s_mask in
  if s_mask <> 3 lsl s_lsb then fail "the stall-group select is not 2 contiguous bits (mask 0x%04x)" s_mask;
  let entry_of (r : E.row) = (r.E.value lsr s_lsb) land 3 in
  let entries = Array.create ~len:4 None in
  let outb_term =
    match variant with
    | Variant.Good -> i.outb_blk
    | Variant.Outb_row_mask -> i.outb_blk &: G.fixed (r8 "OUTB") d
  in
  let pp = r8 "PULLPUSH"
  and evtw = r8 "EVTW" in
  List.iter2_exn
    group_rows
    [ outb_term
    ; i.inb_blk
    ; mux2 (G.field pp 'd' d) i.rx_full_b i.tx_empty_b
    ; (i.evt &: G.field evtw 'm' d) ==:. 0
    ]
    ~f:(fun r term ->
      let k = entry_of r in
      if Option.is_some entries.(k) then fail "two stall-group rows share the select value %d" k;
      entries.(k) <- Some term);
  let group =
    match_bits d (common group_rows)
    &: Mux_tree.mux (select d (s_lsb + 1) s_lsb) (Array.to_list (Array.map entries ~f:(fun e -> Option.value_exn e)))
  in
  let stall =
    wait &: ~:c &: (m ==:. 0 |: (m ==:. 1 &: ~:(i.texp)))
    |: (G.fixed (r8 "INBC") d &: i.inb_blk)
    |: group
    |: i.init_hold
  in
  let ren = ~:stall &: ~:(i.halt) in
  (* the target: [TW-1:0] in JMP and DJNZ at the build's TW (isa §5.1) *)
  let tpos = E.field_pos (rt "JMP") 't' in
  if not (Poly.equal tpos (E.field_pos (rt "DJNZ") 't')) then fail "JMP.t and DJNZ.t differ";
  let t = G.field (rt "JMP") 't' d in
  let addr = mux2 sel_t t (mux2 sel_s i.n2 i.n1) in
  { q00; q01; edge; chg; c; sel_t; sel_s; stall; ren; addr }
;;

let circuit ?variant ~tw () =
  let i =
    { d = input "d" 16
    ; cond = input "cond" 32
    ; vis = input "vis" 4
    ; vis_prev = input "vis_prev" 4
    ; xne1 = input "xne1" 1
    ; texp = input "texp" 1
    ; outb_blk = input "outb_blk" 1
    ; inb_blk = input "inb_blk" 1
    ; tx_empty_b = input "tx_empty_b" 1
    ; rx_full_b = input "rx_full_b" 1
    ; evt = input "evt" 8
    ; init_hold = input "init_hold" 1
    ; halt = input "halt" 1
    ; n1 = input "n1" tw
    ; n2 = input "n2" tw
    }
  in
  let o = create ?variant ~tw i in
  Circuit.create_exn
    ~name:"protoemu_next_addr"
    [ output "q00" o.q00
    ; output "q01" o.q01
    ; output "edge" o.edge
    ; output "chg" o.chg
    ; output "c" o.c
    ; output "sel_t" o.sel_t
    ; output "sel_s" o.sel_s
    ; output "stall" o.stall
    ; output "ren" o.ren
    ; output "addr" o.addr
    ]
;;
