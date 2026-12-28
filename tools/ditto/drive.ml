(* The driver (W3 WP8a): runs a tools/modelrun script on the reference model and records, per cycle, V, M, OP
   and Q (trace.ml). It is the "chip" side of the record/replay loop; encode.py turns its M, OP and Q into tape
   words.

   1. OP respacing ([respace ~gap]). host_if never issues two host actions closer than 4 cycles (L1; tape.md
      9.5: at least 72 apart except an XFER push/pop pair), and C4 refuses host records closer than 4 cycles;
      the modelrun scripts (and the USB cases) issue OPs in consecutive cycles. Each OP that is less than [gap]
      cycles after the previous one is moved to previous + gap; every later OP and every pad event after it moves
      by the same number of cycles (pad events by that many periods, so their position against the clock edges
      is kept), and the run is lengthened by the final shift. A pad event in cycle e moves with the last OP in a
      cycle <= e. gap 1 changes nothing. Default 72 (tape.md 9.5).
   2. The run ([record]): Modelrun.run on the (respaced) script gives V(c) per cycle (modelrun's synchronizer
      convention) and the pad outputs; then a second, own run of a fresh model with the same V and OPs records
      the trace, and its outputs must equal modelrun's in every cycle (else Drive_error).
      - V(R) = V(R+1) = 0: both synchronizer stages are reset (tape.md 9.6, 5.7: M(R) = 0, the first live V is in
        R+2); modelrun gives V(0) = V(1) = the level at time 0. The cores are in the scrub then and nothing of
        the boundary depends on V(0), V(1) beyond the scrub, which the output comparison above checks.
      - mask(c) = sd(c-2) (tape.md 2.3, isa 1.5 SD): sd(c) is the self-drive mask of Model.pads in cycle c,
        delayed here by two cycles; it must equal the model's own readback stage rbe2 in every cycle (else
        Drive_error). M(c) = V(c) AND NOT (mask(c) << 5).
      - Q(c) = Q.form of the outputs of cycle c with the uo_out selects in effect during c. *)
open Modelrun_model
module M = Model
module R = Modelrun

exception Drive_error of string

let sp = Printf.sprintf

let respace ~(gap : int) (sc : R.script) : R.script * int =
  if gap < 1 then invalid_arg "Drive.respace: gap >= 1";
  let ops = Array.of_list sc.R.ops in
  let k = Array.length ops in
  let cyc = Array.make k 0 and shift = Array.make k 0 in
  for j = 0 to k - 1 do
    let o = ops.(j).R.cycle in
    let prev_shift = if j = 0 then 0 else shift.(j - 1) in
    let c = if j = 0 then o else max (o + prev_shift) (cyc.(j - 1) + gap) in
    cyc.(j) <- c;
    shift.(j) <- c - o
  done;
  let final = if k = 0 then 0 else shift.(k - 1) in
  (* the shift in force in cycle e: that of the last OP in a cycle <= e *)
  let shift_at e =
    let s = ref 0 in
    Array.iteri (fun j (o : R.timed_op) -> if o.R.cycle <= e then s := shift.(j)) ops;
    !s
  in
  let ops' = Array.to_list (Array.mapi (fun j (o : R.timed_op) -> { o with R.cycle = cyc.(j) }) ops) in
  let pads' =
    List.map (fun (e : R.pad_event) -> { e with R.t_ns = e.R.t_ns + (shift_at (e.R.t_ns / sc.R.period_ns) * sc.R.period_ns) })
      sc.R.pads
  in
  ({ sc with R.ops = ops'; pads = pads'; cycles = sc.R.cycles + final }, final)

let record ?(gap = 72) ?(meta = []) (sc : R.script) : Trace.t =
  let sc, shift = respace ~gap sc in
  let n = sc.R.cycles in
  let vs = Array.make n 0 and outs = Array.make n (0, 0, 0) in
  ignore (R.run ~on_cycle:(fun c v (o : M.outputs) -> vs.(c) <- v; outs.(c) <- (o.M.uo_out, o.M.uio_out, o.M.uio_oe)) sc);
  let ops = Array.make n None in
  List.iter (fun (o : R.timed_op) -> ops.(o.R.cycle) <- Some o.R.op) sc.R.ops;
  let s = M.create () in
  ignore (M.step s ~rst:true ());
  let sd1 = ref 0 and sd2 = ref 0 in
  let rows = Array.make n { Trace.v = 0; m = 0; op = None; q = 0 } in
  for c = 0 to n - 1 do
    let v = if c < 2 then 0 else vs.(c) in
    let mask = !sd2 in
    if mask <> s.M.rbe2 then
      raise (Drive_error (sp "cycle %d: delayed self-drive mask 0x%02X <> the model's readback stage 0x%02X" c mask s.M.rbe2));
    let m = v land lnot (mask lsl 5) land 0x1FFF in
    let _, _, _, sd = M.pads s v in
    let osel = Array.copy s.M.osel_uo in
    let o = M.step s ~v ?op:ops.(c) () in
    if not o.M.valid then raise (Drive_error (sp "cycle %d: model outputs invalid" c));
    if (o.M.uo_out, o.M.uio_out, o.M.uio_oe) <> outs.(c) then
      raise (Drive_error (sp "cycle %d: outputs differ from modelrun's run of the same script" c));
    rows.(c) <- { Trace.v; m; op = ops.(c); q = Q.form ~osel_uo:osel o };
    sd2 := !sd1;
    sd1 := sd
  done;
  { Trace.period_ns = sc.R.period_ns; rows;
    meta = meta @ [ sp "driver: tools/ditto/drive.ml, OP gap %d, shift %d cycles, %d cycles" gap shift n ] }
