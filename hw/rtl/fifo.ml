(* The TX and RX FIFOs of one core, PULL/PUSH's FIFO side and the UNDERRUN/OVERRUN flags (W4-D step D2;
   hw/README.md section 15.9.2; isa.md at tag s13-w4a: §2.11 L1034-1057, §3.7.1-3.7.3 L1932-1968, §4.11
   L3115-3175, §2.15.5 L1310-1323, §3.14.7 L2393-2400, RD-02, RD-09).

   Each FIFO holds FIFO_DEPTH words in R+C registers core<n>_txf_mem_<k> / core<n>_rxf_mem_<k> (k < FIFO_DEPTH),
   not a Hardcaml memory: every boundary flip-flop is a RESET_B type (T6, isa L1204), which a memory array is
   not. Read pointer core<n>_txf_rd (log2 FIFO_DEPTH bits), registered count core<n>_txf_count (0..FIFO_DEPTH);
   entry k from the head is mem[(rd + k) mod FIFO_DEPTH]; a push writes mem[(rd + count) mod FIFO_DEPTH].
   full = (count = FIFO_DEPTH), empty = (count = 0); the head mem[rd] is show-ahead.

   Same-cycle rule (L1042-1046): a push is accepted iff the FIFO is not full at the start of the cycle, a pop iff
   it is not empty, whatever the other side does (no fall-through); both accepted: both served.
     TX: host push (push_tx, OP type 3) accepted iff not full; core pop = a PULL retiring in this cycle (not killed
         by the per-core RESET OP), accepted iff not empty, else UNDERRUN <- 1 (reachable only with NOSTALL = 1).
     RX: core push = a PUSH retiring, accepted iff not full, else the word is dropped and OVERRUN <- 1; host pop
         (pop_rx, OP type 4) accepted iff not empty. Pushed word: r = 00 zext(ISR[THR-1:0]) with THR = ISR_THR
         (0 = 16), 01 X, 10 Y, 11 zext(PIDREG).
   The boundary rejects a host push into a full TX FIFO and a host pop from an empty RX FIFO (OP_REJ, RD-09,
   W4-G); the gating here makes the FIFO safe whatever reaches it.
   Flags (§3.7.3): sticky; flag(t+1) = 0 on the per-core RESET OP, else set(t) | (flag(t) & ~clr(t)) (an event
   wins over a clear). Clears: write-register OP index 4 FLAG_CLR[0] UNDERRUN, [1] OVERRUN, and the hook
   [flag_clr] (CTL bank 0, W4-F); sets: the PULL/PUSH events and the hook [flag_set] (engine pushes into a full RX
   FIFO, same-cycle collisions, W4-F). The per-core RESET OP empties both FIFOs (count, rd <- 0; the entries keep
   their bits, which no one can read) and clears both flags.
   Block sources for the core: txne = TX count != 0, rxnf = RX count != FIFO_DEPTH, tx_empty_b = TX empty &
   ~NOSTALL, rx_full_b = RX full & ~NOSTALL (§5.8), tx_head for PULL.

   [Variant] values other than [Good] are for test/rtl/test_core_unit.ml only: [Stub] gives the D1 tie values,
   [Push_full_with_pop] accepts an RX push into a full FIFO when the host pops in the same cycle (fall-through),
   [Clear_beats_event] lets FLAG_CLR win over a same-cycle event, [Push_isr_full_width] pushes all 16 ISR bits. *)

open! Base
open Hardcaml
open Signal
module E = Protoemu_isa.Encoding
module G = E.Gates (Signal)

module Variant = struct
  type t =
    | Good
    | Stub
    | Push_full_with_pop
    | Clear_beats_event
    | Push_isr_full_width
    | Apush_unmasked
    | Fw_push_kept
  [@@deriving sexp_of]
end

module I = struct
  type 'a t =
    { clock : 'a
    ; rst_sync_n : 'a
    ; op_reset : 'a
    ; push_tx : 'a (* accepted host push-TX OP (type 3) *)
    ; push_data : 'a [@bits 16]
    ; pop_rx : 'a (* accepted host pop-RX OP (type 4) *)
    ; op_wr : 'a (* write-register OP: FLAG_CLR[1:0] *)
    ; op_wr_idx : 'a [@bits 3]
    ; op_wr_data : 'a [@bits 16]
    ; retire : 'a
    ; dout : 'a [@bits 16]
    ; x : 'a [@bits 16]
    ; y : 'a [@bits 16]
    ; isr : 'a [@bits 16]
    ; pidreg : 'a [@bits 8]
    ; nostall : 'a (* SHIFT_CTL[12] *)
    ; isr_thr : 'a [@bits 4] (* SHIFT_CTL[7:4], 0 = 16 *)
    ; flag_set : 'a [@bits 2] (* hook (W4-F): [0] UNDERRUN, [1] OVERRUN set events *)
    ; flag_clr : 'a [@bits 2] (* hook (W4-F): CTL bank-0 clears *)
    ; apull : 'a (* W4-F step F1 (hw/README.md 18.3): an OUTB with AUTOPULL at OSR_CNT = 0 *)
    ; apush : 'a (* an INB/INBC whose insert triggers with AUTOPUSH *)
    ; apush_word : 'a [@bits 16] (* the ISR after that insert *)
    ; fw_lost : 'a (* W4-F step F2 (hw/README.md 18.10.7): a firmware ISR or RX-port action lost to the engine *)
    ; epush : 'a (* the packet engine's status word push *)
    ; epush_word : 'a [@bits 16]
    }
  [@@deriving hardcaml]
end

module O = struct
  type 'a t =
    { txne : 'a
    ; rxnf : 'a
    ; tx_empty_b : 'a
    ; rx_full_b : 'a
    ; underrun : 'a
    ; overrun : 'a
    ; tx_head : 'a [@bits 16]
    ; rx_head : 'a [@bits 16] (* RX head, show-ahead: what a host pop returns (W4-G) *)
    ; tx_count : 'a [@bits 4]
    ; rx_count : 'a [@bits 4]
    }
  [@@deriving hardcaml]
end

let count_bits depth = Int.ceil_log2 (depth + 1)
let ptr_bits depth = Int.ceil_log2 depth

let stub () =
  { O.txne = gnd
  ; rxnf = vdd
  ; tx_empty_b = vdd
  ; rx_full_b = gnd
  ; underrun = gnd
  ; overrun = gnd
  ; tx_head = zero 16
  ; rx_head = zero 16
  ; tx_count = zero 4
  ; rx_count = zero 4
  }
;;

let create ?(variant = Variant.Good) ?(params = Params.w4_w5) ~index scope (i : Signal.t I.t) : Signal.t O.t =
  let depth = params.Params.fifo_depth in
  if depth < 2 || count_bits depth > 4
  then Stdlib.invalid_arg (Printf.sprintf "Fifo.create: FIFO_DEPTH %d" depth);
  if Poly.equal variant Variant.Stub
  then stub ()
  else (
    let is v = Poly.equal variant v in
    let ( -- ) = Scope.naming scope in
    let nm s = Printf.sprintf "core%d_%s" index s in
    let spec = Rst.spec ~clock:i.clock ~rst_sync_n:i.rst_sync_n () in
    let cw = count_bits depth
    and pw = ptr_bits depth in
    let pp_row = E.row ~tw:Params.tw "PULLPUSH" in
    let pp = i.retire &: ~:(i.op_reset) &: G.fixed pp_row i.dout in
    let pp_d = G.field pp_row 'd' i.dout in
    let pp_r = G.field pp_row 'r' i.dout in
    (* (p + 1) mod depth and (p + c) mod depth, in pw bits (no truncated arithmetic, hw/README.md 15.7) *)
    let pow2 = 1 lsl pw = depth in
    let incr p = if pow2 then p +:. 1 else mux2 (p ==:. depth - 1) (zero pw) (p +:. 1) in
    let add_mod p c =
      (* c <= depth - 1 when a push is accepted; c's top bit is read by the full/empty tests *)
      let c = sel_bottom c pw in
      if pow2
      then p +: c
      else
        (* a constant table over {c, p}: every bit of every intermediate is read (hw/README.md 15.7) *)
        Mux_tree.mux
          (concat_msb [ c; p ])
          (List.init (1 lsl (2 * pw)) ~f:(fun n ->
             of_int ~width:pw (((n land ((1 lsl pw) - 1)) + (n lsr pw)) % depth)))
    in
    (* one FIFO: returns (count, head) and closes its registers; push/pop are requests, gated here *)
    let fifo name ~push ~push_data ~pop ~push_ok =
      let count = wire cw
      and rd = wire pw in
      let full = count ==:. depth
      and empty = count ==:. 0 in
      let push_acc = push &: push_ok ~full
      and pop_acc = pop &: ~:empty in
      let wp = add_mod rd count in
      let mem =
        List.init depth ~f:(fun k ->
          reg spec ~enable:(push_acc &: (wp ==:. k)) push_data -- nm (Printf.sprintf "%s_mem_%d" name k))
      in
      let padded = mem @ List.init ((1 lsl pw) - depth) ~f:(fun _ -> List.hd_exn mem) in
      let head = Mux_tree.mux rd padded in
      let count_next =
        mux2
          i.op_reset
          (zero cw)
          (mux2 push_acc (mux2 pop_acc count (count +:. 1)) (mux2 pop_acc (count -:. 1) count))
      in
      let rd_next = mux2 i.op_reset (zero pw) (mux2 pop_acc (incr rd) rd) in
      count <== reg spec count_next -- nm (name ^ "_count");
      rd <== reg spec rd_next -- nm (name ^ "_rd");
      count, full, empty, head
    in
    (* TX: host push, core pop (PULL; since W4-F also an autopulling OUTB, hw/README.md 18.4) *)
    let pull = (pp &: ~:pp_d) |: i.apull in
    let tx_count, _tx_full, tx_empty, tx_head =
      fifo "txf" ~push:i.push_tx ~push_data:i.push_data ~pop:pull ~push_ok:(fun ~full -> ~:full)
    in
    (* RX: core push (PUSH; since W4-F also an autopushing INB/INBC), host pop *)
    (* W4-F step F2: a firmware push lost to the engine is not performed (OVERRUN below); the engine's status word
       is pushed unmasked *)
    let fw_push = if is Variant.Fw_push_kept then pp &: pp_d else pp &: pp_d &: ~:(i.fw_lost) in
    let push = fw_push |: i.apush |: i.epush in
    let thr_mask =
      Mux_tree.mux
        i.isr_thr
        (List.init 16 ~f:(fun k ->
           of_int ~width:16 (if k = 0 || is Variant.Push_isr_full_width then 0xFFFF else (1 lsl k) - 1)))
    in
    let rx_data = Mux_tree.mux pp_r [ i.isr &: thr_mask; i.x; i.y; uresize i.pidreg 16 ] in
    let apush_data = if is Variant.Apush_unmasked then i.apush_word else i.apush_word &: thr_mask in
    let rx_data = mux2 i.epush i.epush_word (mux2 i.apush apush_data rx_data) in
    let rx_push_ok ~full =
      if is Variant.Push_full_with_pop then ~:full |: i.pop_rx else ~:full
    in
    let rx_count, rx_full, _rx_empty, rx_head =
      fifo "rxf" ~push ~push_data:rx_data ~pop:i.pop_rx ~push_ok:rx_push_ok
    in
    (* flags *)
    let host_clr k = i.op_wr &: (i.op_wr_idx ==:. 4) &: bit i.op_wr_data k in
    let flag name k ev =
      let set = ev |: bit i.flag_set k
      and clr = host_clr k |: bit i.flag_clr k in
      let q = wire 1 in
      let next =
        if is Variant.Clear_beats_event then (q |: set) &: ~:clr else set |: (q &: ~:clr)
      in
      q <== reg spec (mux2 i.op_reset gnd next) -- nm name;
      q
    in
    let underrun = flag "underrun" 0 (pull &: tx_empty) in
    let overrun =
      flag
        "overrun"
        1
        ((push &: (if is Variant.Push_full_with_pop then rx_full &: ~:(i.pop_rx) else rx_full)) |: i.fw_lost)
    in
    { O.txne = ~:tx_empty
    ; rxnf = ~:rx_full
    ; tx_empty_b = tx_empty &: ~:(i.nostall)
    ; rx_full_b = rx_full &: ~:(i.nostall)
    ; underrun
    ; overrun
    ; tx_head
    ; rx_head
    ; tx_count = uresize tx_count 4
    ; rx_count = uresize rx_count 4
    })
;;
