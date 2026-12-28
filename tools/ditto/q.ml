(* Q(c), the fold vector of tape.md 6.2, and the MISR of 6.3. The driver (the recorded run, drive.ml) and the
   replay (replay.ml) both form Q with [form]; the encoder (encode.py) folds the driver's Q with its own MISR,
   the replay with [misr_step], so a checkpoint matches only if the two MISR implementations agree.

   Q (N_Q = 23 + 3 PCW = 47 bits, PCW = 8):
     [6:0]   uo_out[6:0]; bit j forced to 0 while uo_out[j] selects TRACE[0-3] or FRAME (codes 15-19)
     [14:7]  uio_out[7:0]
     [22:15] uio_oe[7:0]
     [30:23] PC of core0, [38:31] core1, [46:39] core2 (the registered PC held during the cycle)
   The values are the model's outputs of cycle c (Model.step's result: pads of cycle c, PCs before the step).
   osel_uo is the uo_out select array in effect during cycle c (read before the step).

   MISR (Galois, CRC-32 polynomial 0x04C11DB7):
     u(c)   = Q[31:0] XOR zero_extend(Q[46:32])
     m(c+1) = ((m(c) << 1) mod 2^32) XOR (m(c)[31] ? 0x04C11DB7 : 0) XOR u(c) *)
open Modelrun_model
module M = Model

let pcw = 8
let n_q = 23 + (3 * pcw)
let poly = 0x04C11DB7
let mask32 = 0xFFFF_FFFF

let form ~(osel_uo : int array) (o : M.outputs) =
  let uo = ref (o.M.uo_out land 0x7F) in
  for j = 0 to 6 do
    let code = osel_uo.(j) in
    if code >= 15 && code <= 19 then uo := !uo land lnot (1 lsl j)
  done;
  !uo
  lor ((o.M.uio_out land 0xFF) lsl 7)
  lor ((o.M.uio_oe land 0xFF) lsl 15)
  lor ((o.M.pcs.(0) land 0xFF) lsl 23)
  lor ((o.M.pcs.(1) land 0xFF) lsl 31)
  lor ((o.M.pcs.(2) land 0xFF) lsl 39)

let fold q = (q land mask32) lxor ((q lsr 32) land mask32)

let misr_step m q =
  (((m lsl 1) land mask32) lxor (if (m lsr 31) land 1 = 1 then poly else 0)) lxor fold q

let bit_name k =
  if k < 7 then Printf.sprintf "uo_out[%d]" k
  else if k < 15 then Printf.sprintf "uio_out[%d]" (k - 7)
  else if k < 23 then Printf.sprintf "uio_oe[%d]" (k - 15)
  else Printf.sprintf "PC%d[%d]" ((k - 23) / pcw) ((k - 23) mod pcw)

(* the lowest Q bit in which a and b differ *)
let first_diff a b =
  let x = a lxor b in
  let rec go k = if k >= n_q then None else if (x lsr k) land 1 = 1 then Some k else go (k + 1) in
  go 0
