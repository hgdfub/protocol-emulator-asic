(* USB line helpers for the batch stimuli of tools/coverage/pred (W4-N role 己, fixes after review, 2026-11-21). Not a
   batch. Copied from model/test/usb.ml (the software line model of the model's engine tests, written from isa
   6.7-6.13; it shares no code with the model) and reduced to what the packet-receive stimuli need: CRC16, bit
   stuffing, NRZI, the line states of a packet and the V function of a state list. Levels: 0 = J, 1 = K (pair); D+ on
   V bit [dp_bit], D- on V bit [dp_bit + 1]. Added here: [state_at] and [first_cycle], which use the same float
   arithmetic as [v_of_states], so a row computed from them is the row of the V the stimulus carries. *)

let crc_step w poly r b =
  let mask = (1 lsl w) - 1 in
  let fb = ((r lsr (w - 1)) land 1) lxor b in
  ((r lsl 1) land mask) lxor (if fb = 1 then poly land mask else 0)

(* the transmitted check field, first bit first *)
let crc_out ~w ~poly ~init ~xorout bits =
  let mask = (1 lsl w) - 1 in
  let r = List.fold_left (crc_step w poly) (init land mask) bits in
  let r = (r lxor xorout) land mask in
  List.init w (fun k -> (r lsr (w - 1 - k)) land 1)

let crc16 bits = crc_out ~w:16 ~poly:0x8005 ~init:0xFFFF ~xorout:0xFFFF bits
let lsb_bits n v = List.init n (fun k -> (v lsr k) land 1)
let byte_bits b = lsb_bits 8 b
let bytes_bits l = List.concat_map byte_bits l
let sync = [ 0; 0; 0; 0; 0; 0; 0; 1 ]

(* insert a 0 after six consecutive 1s; the inserted bit is not counted *)
let stuff bits =
  let rec go cnt acc = function
    | [] -> List.rev acc
    | b :: tl ->
      let cnt = if b = 1 then cnt + 1 else 0 in
      if cnt = 6 then go 0 (0 :: b :: acc) tl else go cnt (b :: acc) tl
  in
  go 0 [] bits

(* NRZI: 0 toggles, 1 holds *)
let nrzi bits =
  let rec go l acc = function
    | [] -> List.rev acc
    | b :: tl -> let l = if b = 0 then 1 - l else l in go l (l :: acc) tl
  in
  go 0 [] bits

type st = J | K | SE0

let st_of_level l = if l = 0 then J else K
let pins = function J -> (0, 1) | K -> (1, 0) | SE0 -> (0, 0)

(* line states of a packet: SYNC, data bits (PID, payload, check field), stuffed and NRZI-encoded from J, then EOP
   SE0 SE0 J *)
let packet_states data_bits = List.map st_of_level (nrzi (stuff (sync @ data_bits))) @ [ SE0; SE0; J ]

(* a DATA packet: PID, payload bytes, CRC16 of the payload *)
let data pid bytes = let p = bytes_bits bytes in byte_bits pid @ p @ crc16 p

(* the index of the state that cycle t shows (state k occupies [t0 + k p, t0 + (k+1) p)); None before t0 or after
   the last state *)
let state_at ~t0 ~p ~n t =
  if t < t0 then None
  else
    let k = int_of_float (floor (float_of_int (t - t0) /. p)) in
    if k >= n then None else Some k

(* V of a state list: J outside it; [dp_bit]: the V bit of D+ *)
let v_of_states ~t0 ~p ?(dp_bit = 0) states =
  let arr = Array.of_list states in
  let n = Array.length arr in
  fun t ->
    let dp, dm = match state_at ~t0 ~p ~n t with Some k -> pins arr.(k) | None -> pins J in
    (dp lsl dp_bit) lor (dm lsl (dp_bit + 1))

(* the first cycle in which state k shows *)
let first_cycle ~t0 ~p states k =
  let n = List.length states in
  let rec go t = if state_at ~t0 ~p ~n t = Some k then t else if t > t0 + int_of_float (p *. float_of_int (n + 2)) then -1 else go (t + 1) in
  go t0

(* the close cycle of a packet's state list: the first cycle of the J after the EOP's SE0 (isa 6.13.2: the line
   monitor closes in the first non-SE0 cycle after a qualified SE0) *)
let close_cycle ~t0 ~p states = first_cycle ~t0 ~p states (List.length states - 1)

(* line states of a packet sent without bit stuffing (a run of seven or more 1s is a stuff error at the receiver,
   isa 6.13.3), then EOP SE0 SE0 J *)
let raw_states data_bits = List.map st_of_level (nrzi (sync @ data_bits)) @ [ SE0; SE0; J ]

(* the receive configuration of model/test/t_engine.ml pkt_cfg: core as a USB pair device, D+ = vpin0 on input 0,
   D- = vpin1 on input 1, BE_CTL RX_EN, NCO 33.33 cycles, SE0_MIN 22, AUTOPUSH (ISR_THR 16), RX_ACCEPT [acc] *)
let pkt_cfg ?(acc = 1) () =
  [ (0x11, 0x0010); (0x13, 0x34); (0x08, 0x02); (0x02, 0x2155); (0x06, 0x70); (0x14, 22); (0x00, 0x0800); (0x0E, acc) ]

let p_usb = 33.333
