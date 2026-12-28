(* The trace port u_trace (hw/README.md 22.2; tape §9.3 L1181-1189, §10.1-§10.4; W6-A2, role 甲, 2026-12-01): the
   serializer that sends the recorder's words on TRACE[W-1:0] with FRAME in beat 0, the mapping interlock
   (may_consume) and the TRACE/FRAME legs of uo_out[6:0] (isa §9.5 codes 15-19, rule 1).

   Registers (R+C on rst_sync_n through Rst.spec, reset 0, no enable; T6′ "every trace-port register"):
     trc_word 16  the shift register; the beat on the pins is its top W bits
     trc_left  5  beats of the current word not yet finished, the current one included (0 = idle; 16/W in beat 0)
     trc_div   7  cycles left in the current beat - 1 (2^k - 1 in its first cycle, 0 in its last); it also runs while
                  the port is idle (W7-R3, hw/README.md 26.1): the beat grid continues after a word, so an idle cycle
                  with trc_div = 0 is the last cycle of an idle beat
     trc_w     2  TRACE_W in effect at the take of the current word (tape L1187, §8.6 L1046-1047)
     trc_k     3  k_trace in effect at the take of the current word
   W(x) = 1, 2, 4 for x = 0, 1, 2 (x = 3 is never held, host_if refuses it, isa A.6.10; read as 4); nb(x) = 16 / W(x).

   Cycle c (inputs as in c, registers as held in c): busy = trc_left <> 0; ser_idle = NOT busy; ser_ready = (NOT busy
   AND trc_div = 0) OR (trc_left = 1 AND trc_div = 0) (W7-R3: a take only in the last cycle of a beat, so that a word
   starts on a beat boundary, tape L1283); trace[m] = busy AND m < W(trc_w) AND trc_word[16 - W(trc_w) + m]; frame =
   busy AND trc_left = nb(trc_w); may_consume = trace_en AND has(15) AND has(16) AND (W(trace_w) >= 2 => has(17))
   AND (W(trace_w) = 4 => has(18) AND has(19)), has(s) = some pad selects s; uo_lo[k] = uo_out_lo[k] OR leg_k (FRAME
   for select 15, TRACE[s-16] for 16..19). Edge c+1: under take, load word, trace_w, k_trace, nb(trace_w),
   2^k_trace - 1; else at the end of a beat (busy AND trc_div = 0) left - 1, word << W(trc_w), div = 2^trc_k - 1;
   else idle AND trc_div = 0: div = 2^trc_k - 1; else div - 1 (busy or idle). So beat j of a word taken in t occupies
   t+1+j*2^k ... t+(j+1)*2^k, and every pad edge is a multiple of 2^trc_k cycles after the previous one while k_trace
   is unchanged.

   [variant] (tests only, 22.7): planted defects. *)

open! Base
open! Hardcaml
open! Signal

module Variant = struct
  type t =
    | Good
    | Frame_every_beat
    | Lsb_first
    | High_lines
    | Idle_in_last_beat
    | Ready_after_idle
    | W_live
    | K_live
    | No_frame_check
    | All_four
    | Start_off_grid
  [@@deriving sexp_of, equal]

  let planted =
    [ "frame_every_beat", Frame_every_beat
    ; "lsb_first", Lsb_first
    ; "high_lines", High_lines
    ; "idle_in_last_beat", Idle_in_last_beat
    ; "ready_after_idle", Ready_after_idle
    ; "w_live", W_live
    ; "k_live", K_live
    ; "no_frame_check", No_frame_check
    ; "all_four", All_four
    ; "start_off_grid", Start_off_grid
    ]
  ;;
end

module I = struct
  type 'a t =
    { clock : 'a
    ; rst_sync_n : 'a
    ; trace_en : 'a
    ; trace_w : 'a [@bits 2]
    ; k_trace : 'a [@bits 3]
    ; osel_uo : 'a [@bits 35]
    ; uo_out_lo : 'a [@bits 7]
    ; take : 'a
    ; word : 'a [@bits 16]
    }
  [@@deriving hardcaml]
end

module O = struct
  type 'a t =
    { may_consume : 'a
    ; ser_ready : 'a
    ; ser_idle : 'a
    ; trace : 'a [@bits 4]
    ; frame : 'a
    ; uo_lo : 'a [@bits 7]
    }
  [@@deriving hardcaml]
end

let name = "protoemu_trace"
let instance = "u_trace"

(* nb(x) = 16 / W(x) beats per word *)
let beats x = Mux_tree.mux x (List.map [ 16; 8; 4; 4 ] ~f:(of_int ~width:5))

(* 2^k - 1, the reload of trc_div *)
let beat_len_m1 k = Mux_tree.mux k (List.init 8 ~f:(fun j -> of_int ~width:7 ((1 lsl j) - 1)))

let create ?(variant = Variant.Good) scope (i : Signal.t I.t) : Signal.t O.t =
  let is v = Variant.equal variant v in
  let ( -- ) = Scope.naming scope in
  let spec = Rst.spec ~clock:i.clock ~rst_sync_n:i.rst_sync_n () in
  let reg_named nm w =
    let d = wire w in
    reg spec d -- nm, d
  in
  let word, word_d = reg_named "trc_word" 16 in
  let left, left_d = reg_named "trc_left" 5 in
  let div, div_d = reg_named "trc_div" 7 in
  let w_q, w_d = reg_named "trc_w" 2 in
  let k_q, k_d = reg_named "trc_k" 3 in
  (* the W and k_trace of the current word: those of its take (w_live, k_live: the held ones) *)
  let w_cur = if is W_live then i.trace_w else w_q in
  let k_cur = if is K_live then i.k_trace else k_q in
  let busy = (left <>:. 0) -- "trc_busy" in
  let beat_end = busy &: (div ==:. 0) in
  let last = (left ==:. 1) &: (div ==:. 0) in
  let ser_idle = if is Idle_in_last_beat then ~:busy |: last else ~:busy in
  (* idle and in the last cycle of an idle beat (start_off_grid: any idle cycle, the rule up to cd8edb4b) *)
  let idle_ready = if is Start_off_grid then ~:busy else ~:busy &: (div ==:. 0) in
  let ser_ready = if is Ready_after_idle then idle_ready else idle_ready |: last in
  (* TRACE[m] = word bit 16 - W + m for m < W (the top W bits, MSB chunk first); 0 for m >= W (RD-38) and when idle *)
  let line m =
    (* the bit of line m for W = 1, 2, 4 (code 3 read as 4): [b w] for m < W (called only there: word bit 16 - W + m
       exists only for m < W), [above] for a line m >= W *)
    let by_w b ~above =
      Mux_tree.mux w_cur [ (if m < 1 then b 1 else above); (if m < 2 then b 2 else above); b 4; b 4 ]
    in
    let v =
      if is Lsb_first
      then by_w (fun _ -> bit word m) ~above:gnd
      else if is High_lines
      then by_w (fun w -> bit word (16 - w + m)) ~above:(bit word m)
      else by_w (fun w -> bit word (16 - w + m)) ~above:gnd
    in
    busy &: v
  in
  let trace = concat_lsb (List.init 4 ~f:line) in
  let frame = if is Frame_every_beat then busy else busy &: (left ==: beats w_cur) in
  (* the next state *)
  let shl n = concat_msb [ select word (15 - n) 0; zero n ] in
  let shr n = concat_msb [ zero n; select word 15 n ] in
  let shifted =
    if is Lsb_first
    then Mux_tree.mux w_cur [ shr 1; shr 2; shr 4; shr 4 ]
    else Mux_tree.mux w_cur [ shl 1; shl 2; shl 4; shl 4 ]
  in
  word_d <== mux2 i.take i.word (mux2 beat_end shifted word);
  left_d <== mux2 i.take (beats i.trace_w) (mux2 beat_end (left -:. 1) left);
  div_d
  <== (if is Start_off_grid
       then mux2 i.take (beat_len_m1 i.k_trace) (mux2 beat_end (beat_len_m1 k_cur) (mux2 busy (div -:. 1) div))
       else mux2 i.take (beat_len_m1 i.k_trace) (mux2 (div ==:. 0) (beat_len_m1 k_cur) (div -:. 1)));
  w_d <== mux2 i.take i.trace_w w_q;
  k_d <== mux2 i.take i.k_trace k_q;
  (* the mapping interlock (tape §10.4), with the TRACE_W held in c (the W a take in c uses) *)
  let sel k = select i.osel_uo ((5 * k) + 4) (5 * k) in
  let has s = reduce ~f:( |: ) (List.init 7 ~f:(fun k -> sel k ==:. s)) in
  let wn1 = i.trace_w <>:. 0 (* W >= 2 *)
  and w4 = bit i.trace_w 1 (* W = 4 (codes 2, 3) *) in
  let frame_ok = if is No_frame_check then vdd else has 15 in
  let lines_ok =
    if is All_four
    then has 16 &: has 17 &: has 18 &: has 19
    else has 16 &: (~:wn1 |: has 17) &: (~:w4 |: (has 18 &: has 19))
  in
  let may_consume = (i.trace_en &: frame_ok &: lines_ok) -- "trc_may_consume" in
  (* the legs of uo_out[6:0] (isa §9.5 rule 1: the boundary's uo_out[k] is 0 on a pad whose select is 15-19) *)
  let leg s =
    Mux_tree.mux
      s
      (List.init 32 ~f:(fun c -> if c = 15 then frame else if c >= 16 && c <= 19 then bit trace (c - 16) else gnd))
  in
  let uo_lo = concat_lsb (List.init 7 ~f:(fun k -> bit i.uo_out_lo k |: leg (sel k))) in
  { O.may_consume; ser_ready; ser_idle; trace; frame; uo_lo }
;;

let hierarchical ?variant scope i =
  let module H = Hierarchy.In_scope (I) (O) in
  H.hierarchical ~scope ~name ~instance (create ?variant) i
;;

(* flattened, every port of 22.2 a circuit port: the V1 unit circuit *)
let circuit ?variant () =
  let module C = Circuit.With_interface (I) (O) in
  C.create_exn ~name (create ?variant (Scope.create ~flatten_design:true ()))
;;
