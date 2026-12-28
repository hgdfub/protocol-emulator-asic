(* Software line model for the engine tests, written from isa 6.7-6.13 and the official vectors of 6.9.3;
   it shares no code with the model. Levels: 0 = J, 1 = K (pair), D+ on V bit 0 and D- on V bit 1. *)

let crc_step w poly r b =
  let mask = (1 lsl w) - 1 in
  let fb = ((r lsr (w - 1)) land 1) lxor b in
  ((r lsl 1) land mask) lxor (if fb = 1 then poly land mask else 0)

(* the transmitted check field, first bit first *)
let crc_out ~w ~poly ~init ~xorout ?(msb = true) bits =
  let mask = (1 lsl w) - 1 in
  let r = List.fold_left (crc_step w poly) (init land mask) bits in
  let r = (r lxor xorout) land mask in
  List.init w (fun k -> if msb then (r lsr (w - 1 - k)) land 1 else (r lsr k) land 1)

let crc5 bits = crc_out ~w:5 ~poly:0x05 ~init:0x1F ~xorout:0x1F bits
let crc16 bits = crc_out ~w:16 ~poly:0x8005 ~init:0xFFFF ~xorout:0xFFFF bits

let bits_of_string s = List.map (fun ch -> if ch = '1' then 1 else 0) (List.of_seq (String.to_seq s))
let string_of_bits l = String.concat "" (List.map string_of_int l)
let lsb_bits n v = List.init n (fun k -> (v lsr k) land 1)
let byte_bits b = lsb_bits 8 b
let bytes_bits l = List.concat_map byte_bits l
let value_of_bits l = List.fold_left (fun (acc, k) b -> (acc lor (b lsl k), k + 1)) (0, 0) l |> fst

let sync = [ 0; 0; 0; 0; 0; 0; 0; 1 ]

(* insert iv after n consecutive bits equal to rv; the inserted bit is not counted *)
let stuff ?(n = 6) ?(rv = 1) ?(iv = 0) bits =
  let rec go cnt acc = function
    | [] -> List.rev acc
    | b :: tl ->
      let cnt = if b = rv then cnt + 1 else 0 in
      if cnt = n then go 0 (iv :: b :: acc) tl else go cnt (b :: acc) tl
  in
  go 0 [] bits

(* NRZI: 0 toggles, 1 holds *)
let nrzi ?(start = 0) bits =
  let rec go l acc = function
    | [] -> List.rev acc
    | b :: tl -> let l = if b = 0 then 1 - l else l in go l (l :: acc) tl
  in
  go start [] bits

type st = J | K | SE0 | SE1

let st_of_level l = if l = 0 then J else K
let pins = function J -> (0, 1) | K -> (1, 0) | SE0 -> (0, 0) | SE1 -> (1, 1)
let st_of_pins dp dm = match (dp, dm) with 0, 1 -> J | 1, 0 -> K | 0, 0 -> SE0 | _ -> SE1

(* line states of a packet: SYNC, data bits (PID, payload, check field), optional dribble 1s, stuffed and
   NRZI-encoded from J, then EOP SE0 SE0 J *)
let packet_states ?(dribble = 0) ?(stuffed = true) ?(sync_bits = sync) data_bits =
  let raw = sync_bits @ data_bits @ List.init dribble (fun _ -> 1) in
  let s = if stuffed then stuff raw else raw in
  List.map st_of_level (nrzi s) @ [ SE0; SE0; J ]

let pid_packet pid = byte_bits pid
let token pid payload11 = byte_bits pid @ payload11 @ crc5 payload11
let data pid bytes = let p = bytes_bits bytes in byte_bits pid @ p @ crc16 p

(* V of a state list: state k occupies cycles [t0 + floor(k p), t0 + floor((k+1) p)); J outside. skew > 0
   delays D+ by skew cycles, skew < 0 delays D- *)
let v_of_states ~t0 ~p ?(skew = 0) ?(base = 0) states =
  let arr = Array.of_list states in
  let level t which =
    let x = float_of_int (t - t0) in
    if x < 0. then (if which = 0 then 0 else 1)
    else
      let k = int_of_float (floor (x /. p)) in
      if k >= Array.length arr then (if which = 0 then 0 else 1)
      else let dp, dm = pins arr.(k) in if which = 0 then dp else dm
  in
  fun n ->
    let dp = level (n - max skew 0) 0 and dm = level (n - max (-skew) 0) 1 in
    base lor dp lor (dm lsl 1)

(* end of a state list in cycles *)
let end_cycle ~t0 ~p states = t0 + int_of_float (ceil (float_of_int (List.length states) *. p))

(* decode transmitted slot states (from the first SYNC slot): NRZI from J up to the first SE0, then remove
   the stuff bit after every run of six 1s *)
let decode_tx states =
  let rec take acc prev = function
    | [] | SE0 :: _ -> List.rev acc
    | st :: tl -> let l = if st = K then 1 else 0 in take ((if l = prev then 1 else 0) :: acc) l tl
  in
  let raw = take [] 0 states in
  let rec destuff cnt acc = function
    | [] -> List.rev acc
    | b :: tl ->
      if cnt = 6 then destuff 0 acc tl
      else let cnt = if b = 1 then cnt + 1 else 0 in destuff cnt (b :: acc) tl
  in
  destuff 0 [] raw
