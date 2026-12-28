(* test/lockstep/f/fset.ml: the engine V2 run set "F" for the full chip (role 乙, 2026-11-21; plan row W4-F, main-session
   rulings 40 and 42). Contract: docs/plans/w4-f-v2/README.md section 4 (written before this file).

   Firmware runs: the W3 programs of fw/ (assembled here with tools/asm, unchanged), loaded and configured by host OPs
   as the W3 benches do (test/proto_model/uartcases.py, spicases.py, i2ccases.py; test/usb_model/cases.py), driven at
   the pins by causal peers. Directed stimuli: one or more per engine reading R-F1..R-F14 (hw/README.md 18.9, 18.10.10;
   the situations of docs/plans/w4-f/STATUS.txt "For the harness: engine V2") and the chip items of the package task.

   Every stimulus is built by a closed-loop builder: the reference model is stepped with every row as it is written, so
   peers and reactive host OPs depend only on earlier rows. Its expectations are checked on a fresh model run of the
   stimulus file as written.

   usage (from the root of the tree; OCaml runs only on the build machine):
     fset.exe gen OUTDIR   OUTDIR/<name>.stim, <name>.exp, sets.txt; "FSET CHECK <name> OK <n> expectations" or
                           "FSET CHECK <name> FAIL <k> of <n>: ..." or "FSET CHECK <name> ERROR <why>"; last line
                           "FGEN OK <n> stimuli" (exit 0), "FGEN CHECK-FAIL <k> of <n> stimuli" (exit 1) or
                           "FGEN ERROR: <why>" (exit 2)
     fset.exe bad          per stimulus: the first expectation negated, an expectation at a cycle never reached, and
                           the vacuous run (every START OP removed) must each fail; "FBAD OK <n> planted cases fail"
                           (exit 0) or "FBAD WRONG <k> of <n>" (exit 1) *)
open Modelrun_model
module B = Lockstep.Conv.Builder
module S = Lockstep.Stim
module A = Protoemu_asm.Asm

let sp = Printf.sprintf

exception Gen of string

let gerr fmt = Printf.ksprintf (fun m -> raise (Gen m)) fmt

(* ------------------------------------------------------------------ programs *)
type prog = { words : int list; recs : (int * int) list; wrap : int option }

let assemble name src =
  match A.assemble ~opts:A.default_options ~file:(name ^ ".s") src with
  | Error ds -> gerr "assembling %s: %s" name (String.concat " | " (List.map A.format_diag ds))
  | Ok p ->
    let wstart = ref None and wend = ref None in
    let recs =
      List.filter_map
        (fun r ->
           match r with
           | A.Rec_config { addr; value; _ } -> Some (addr, value)
           | A.Rec_wrap_target a -> wstart := Some a; None
           | A.Rec_wrap a -> wend := Some a; None)
        p.A.records
    in
    let wrap =
      match (!wstart, !wend) with
      | None, None -> None
      | s, e -> Some (((match e with Some e -> e | None -> 255) lsl 8) lor match s with Some s -> s | None -> 0)
    in
    { words = List.map (fun (w : A.word) -> w.A.value) p.A.words; recs; wrap }

let read_file path = In_channel.with_open_bin path In_channel.input_all
let fw name path = assemble name (read_file path)

(* ------------------------------------------------------------------ the closed-loop builder *)
type fb = {
  bb : B.b;
  m : Model.t;
  mutable ext : int;  (* external level of the 13 inputs (V bit order) *)
  mutable od : int;  (* V bits of the open-drain pads *)
  mutable pull1 : int;  (* pull of the previous row, V bit order *)
  mutable pull2 : int;  (* pull two rows back *)
  mutable since : int;  (* run rows since the last reset *)
  mutable last : Model.outputs option;
  mutable trace : (int * int * Model.outputs) list;  (* newest first: counter, V, outputs *)
  mutable peers : (unit -> unit) list;
}

let mk sources =
  { bb = B.create ~sources (); m = Model.create ~build:S.w4w5_build (); ext = 0; od = 0; pull1 = 0; pull2 = 0; since = 0;
    last = None; trace = []; peers = [] }

let cnt fb = fb.m.Model.counter

let reset fb =
  B.reset ~low:1 fb.bb;
  for _ = 1 to 3 do ignore (Model.step fb.m ~rst:true ()) done;
  fb.since <- 0; fb.pull1 <- 0; fb.pull2 <- 0; fb.last <- None

let op_text (o : Model.op) = sp "%d.%03X.%04X" o.Model.typ o.Model.addr o.Model.data

let row ?op fb =
  List.iter (fun p -> p ()) fb.peers;
  let v = if fb.since < 2 then 0 else fb.ext land lnot (fb.pull2 land fb.od) land 0x1FFF in
  let rej0 = fb.m.Model.op_rej in
  let k = cnt fb in
  B.cycle ~v ?op fb.bb;
  let o = Model.step fb.m ~v ?op () in
  (match op with
   | Some x when fb.m.Model.op_rej && not rej0 -> gerr "OP %s in cycle %d rejected by the model" (op_text x) k
   | _ -> ());
  fb.pull2 <- fb.pull1;
  fb.pull1 <- (o.Model.uio_oe land lnot o.Model.uio_out land 0xFF) lsl 5;
  fb.since <- fb.since + 1;
  fb.last <- Some o;
  fb.trace <- (k, v, o) :: fb.trace

let op fb o = row ~op:o fb
let ops fb l = List.iter (op fb) l
let idle fb n = for _ = 1 to n do row fb done

let goto fb k =
  if cnt fb > k then gerr "goto %d: the counter is already %d" k (cnt fb);
  while cnt fb < k do row fb done

let until ?(max = 50_000) fb what pred =
  let n = ref 0 in
  while not (pred ()) do
    if !n >= max then gerr "waited %d rows for %s (cycle %d)" max what (cnt fb);
    row fb;
    incr n
  done

let set_bit x i b = if b then x lor (1 lsl i) else x land lnot (1 lsl i)
let ext_set fb i b = fb.ext <- set_bit fb.ext i b
let bit x i = (x lsr i) land 1
let out_bit (o : Model.outputs) j = bit o.Model.uio_out j
let oe_bit (o : Model.outputs) j = bit o.Model.uio_oe j
let uo_bit (o : Model.outputs) j = bit o.Model.uo_out j
let pulls (o : Model.outputs) j = oe_bit o j = 1 && out_bit o j = 0
let core0 fb = fb.m.Model.cores.(0)
let last_o fb f = match fb.last with Some o -> f o | None -> false

(* the outputs two rows back (the trace is newest first) *)
let back2 fb = match fb.trace with _ :: (_, _, o) :: _ -> Some o | _ -> None

let load fb core (p : prog) = List.iteri (fun i w -> op fb (B.wprog core i w)) p.words

(* the program's configuration records, then the bench's values (later writes win; order of first appearance), then
   WRAP from .wrap_target/.wrap unless the bench gives one (uartcases.host_config) *)
let cfg_list (p : prog) extra =
  let order = ref [] and tbl = Hashtbl.create 16 in
  let add (a, x) = if not (Hashtbl.mem tbl a) then order := a :: !order; Hashtbl.replace tbl a x in
  List.iter add p.recs;
  List.iter add extra;
  (match p.wrap with Some w when not (List.mem_assoc 0x10 extra) -> add (0x10, w) | _ -> ());
  List.rev_map (fun a -> (a, Hashtbl.find tbl a)) !order

let configure fb core p extra = List.iter (fun (a, x) -> op fb (B.wcfg core a x)) (cfg_list p extra)
let start n = B.ctrl n 1
let stop n = B.ctrl n 2
let y_ n v = B.wreg n 1 v
let tr_ n v = B.wreg n 2 v
let nco per h = [ (0x02, per land 0xFFFF); (0x03, per lsr 16); (0x04, h land 0xFFFF); (0x05, h lsr 16) ]

(* ------------------------------------------------------------------ expectations *)
type ctx = { s : Model.t; o : Model.outputs; v : int; pv : int; b : Model.core array; k : int; op : Model.op option }
type tr = { cyc : int array; vs : int array; os : Model.outputs array }

type exp =
  | Ever of string * (ctx -> bool)
  | Never of string * (ctx -> bool)
  | Rises of string * int * (ctx -> bool)  (* at least n rows where the predicate becomes true *)
  | Fewer of string * int * (ctx -> bool)  (* fewer than n such rows *)
  | At of int * string * (ctx -> bool)  (* after the row of this counter *)
  | Final of string * (Model.t -> string option)  (* None = holds, Some what was observed *)
  | Trace of string * (tr -> string option)

let exp_text = function
  | Ever (w, _) -> "ever " ^ w
  | Never (w, _) -> "never " ^ w
  | Rises (w, n, _) -> sp "rises>=%d %s" n w
  | Fewer (w, n, _) -> sp "rises<%d %s" n w
  | At (k, w, _) -> sp "at %d %s" k w
  | Final (w, _) -> "final " ^ w
  | Trace (w, _) -> "trace " ^ w

let negate = function
  | Ever (w, f) -> Never (w, f)
  | Never (w, f) -> Ever (w, f)
  | Rises (w, n, f) -> Fewer (w, n, f)
  | Fewer (w, n, f) -> Rises (w, n, f)
  | At (k, w, f) -> At (k, "NOT " ^ w, fun c -> not (f c))
  | Final (w, f) -> Final ("NOT " ^ w, fun s -> match f s with None -> Some "it holds" | Some _ -> None)
  | Trace (w, f) -> Trace ("NOT " ^ w, fun t -> match f t with None -> Some "it holds" | Some _ -> None)

let snap (s : Model.t) = Array.map Model.copy_core s.Model.cores

let check (t : S.t) exps =
  let s = Model.create ~build:t.S.build () in
  let ea = Array.of_list exps in
  let ne = Array.length ea in
  let hit = Array.make ne false and viol = Array.make ne None and nr = Array.make ne 0 and prevp = Array.make ne false in
  let atseen = Array.make ne false and atok = Array.make ne false in
  let cyc = ref [] and vs = ref [] and os = ref [] in
  let pv = ref 0 in
  Array.iter
    (fun (r : S.row) ->
       if r.S.rst <> S.Run then begin ignore (Model.step s ~rst:true ()); pv := 0 end
       else begin
         let k = s.Model.counter in
         let b = snap s in
         let o = Model.step s ~v:r.S.v ?op:r.S.op () in
         let c = { s; o; v = r.S.v; pv = !pv; b; k; op = r.S.op } in
         Array.iteri
           (fun i e ->
              match e with
              | Ever (_, f) -> if (not hit.(i)) && f c then hit.(i) <- true
              | Never (_, f) -> if viol.(i) = None && f c then viol.(i) <- Some k
              | Rises (_, _, f) | Fewer (_, _, f) ->
                let x = f c in
                if x && not prevp.(i) then nr.(i) <- nr.(i) + 1;
                prevp.(i) <- x
              | At (kk, _, f) -> if kk = k then begin atseen.(i) <- true; atok.(i) <- f c end
              | Final _ | Trace _ -> ())
           ea;
         cyc := k :: !cyc;
         vs := r.S.v :: !vs;
         os := o :: !os;
         pv := r.S.v
       end)
    t.S.rows;
  let tr = { cyc = Array.of_list (List.rev !cyc); vs = Array.of_list (List.rev !vs); os = Array.of_list (List.rev !os) } in
  let fails = ref [] in
  Array.iteri
    (fun i e ->
       let bad m = fails := sp "%s: %s" (exp_text e) m :: !fails in
       match e with
       | Ever _ -> if not hit.(i) then bad "never held"
       | Never _ -> (match viol.(i) with Some k -> bad (sp "held in cycle %d" k) | None -> ())
       | Rises (_, n, _) -> if nr.(i) < n then bad (sp "became true %d times" nr.(i))
       | Fewer (_, n, _) -> if nr.(i) >= n then bad (sp "became true %d times" nr.(i))
       | At (kk, _, _) -> if not atseen.(i) then bad (sp "cycle %d never reached" kk) else if not atok.(i) then bad "does not hold"
       | Final (_, f) -> (match f s with Some m -> bad m | None -> ())
       | Trace (_, f) -> (match f tr with Some m -> bad m | None -> ()))
    ea;
  (List.rev !fails, ne)

let no_rej = Final ("OP_REJ = 0 (every OP accepted)", fun s -> if s.Model.op_rej then Some "OP_REJ = 1" else None)
let hex_list l = "[" ^ String.concat " " (List.map (sp "%X") l) ^ "]"

let rxf_is n want =
  Final
    ( sp "core%d RX FIFO = %s" n (hex_list want),
      fun s -> let got = s.Model.cores.(n).Model.rxf in if got = want then None else Some ("RX FIFO " ^ hex_list got) )

let stopped_at_end = Final ("the model stopped on a host error", fun s -> match s.Model.stopped with Some _ -> None | None -> Some "not stopped")
let c0 (c : ctx) = c.s.Model.cores.(0)
let halted (x : Model.core) = x.Model.run = Model.Halted

(* row index of the first row with counter >= k *)
let idx_of (t : tr) k =
  let n = Array.length t.cyc in
  let rec go i = if i >= n || t.cyc.(i) >= k then i else go (i + 1) in
  go 0

(* ------------------------------------------------------------------ UART *)
let uart_frame ~nbits ~parity ?(bad_parity = false) ch =
  let data = List.init nbits (fun i -> bit ch i) in
  let p = List.fold_left ( lxor ) 0 data in
  [ 0 ] @ data @ (if parity then [ (if bad_parity then 1 - p else p) ] else []) @ [ 1 ]

(* a line peer: frames (start cycle, bits) of [p] cycles per bit on V bit [vb]; idle 1 *)
let line_peer fb ~vb ~p frames () =
  let c = cnt fb in
  let lv =
    List.fold_left
      (fun acc (st, bits) ->
         match acc with
         | Some _ -> acc
         | None ->
           let n = List.length bits in
           if c >= st && c < st + (n * p) then Some (List.nth bits ((c - st) / p)) else None)
      None frames
  in
  ext_set fb vb (match lv with Some b -> b = 1 | None -> true)

(* decode a UART line from the outputs: start, nbits data LSB first, [parity], stop; returns (char, parity, stop) *)
let uart_decode ~level ~p ~nbits ~parity (t : tr) =
  let n = Array.length t.os in
  let lv i = level t.os.(i) in
  let res = ref [] and i = ref 1 and seen_high = ref false in
  let fl = 1 + nbits + (if parity then 1 else 0) in
  while !i < n do
    if not !seen_high then begin if lv !i = 1 then seen_high := true; incr i end
    else if lv (!i - 1) = 1 && lv !i = 0 then begin
      let at kk = let j = !i + (kk * p) + (p / 2) in if j < n then lv j else -1 in
      let ch = ref 0 in
      for b = 0 to nbits - 1 do if at (1 + b) = 1 then ch := !ch lor (1 lsl b) done;
      let pb = if parity then at (1 + nbits) else -1 in
      res := (!ch, pb, at fl) :: !res;
      i := !i + (fl * p) + (p / 2)
    end
    else incr i
  done;
  List.rev !res

let frames_text l = String.concat " " (List.map (fun (c, p, s) -> sp "%02X/p%d/s%d" c p s) l)

let uart_expect ~what ~level ~p ~nbits ~parity chars =
  let want = List.map (fun c -> (c, (if parity then List.fold_left ( lxor ) 0 (List.init nbits (fun i -> bit c i)) else -1), 1)) chars in
  Trace
    ( sp "%s decodes to %s" what (frames_text want),
      fun t -> let got = uart_decode ~level ~p ~nbits ~parity t in if got = want then None else Some ("decoded " ^ frames_text got) )

(* uartcases NCO table before W9-Q28R (now H 0x001601), 20 ns: 1 Mbaud; a fixed configuration of this set *)
let uart_nco = nco 0x003200 0x001501
let uart_p = 50

(* ------------------------------------------------------------------ SPI (fw/spi/spi_master.s pins) *)
(* uio[0] CS_n, uio[1] MOSI, uio[2] MISO (V bit 7), uio[3] SCK *)
let spi_peer fb () =
  match back2 fb with
  | None -> ext_set fb 7 true
  | Some o -> ext_set fb 7 (if oe_bit o 0 = 1 && out_bit o 0 = 0 then out_bit o 1 = 0 else true)

let spi_mosi (t : tr) =
  let n = Array.length t.os in
  let bits = ref [] in
  for i = 1 to n - 1 do
    let o = t.os.(i) and q = t.os.(i - 1) in
    if out_bit q 3 = 0 && out_bit o 3 = 1 && oe_bit o 3 = 1 && out_bit o 0 = 0 then bits := out_bit o 1 :: !bits
  done;
  let bits = List.rev !bits in
  let rec group acc cur k = function
    | [] -> List.rev acc
    | b :: tl -> let cur = (cur lsl 1) lor b in if k = 7 then group (cur :: acc) 0 0 tl else group acc cur (k + 1) tl
  in
  group [] 0 0 bits

let spi_expect words =
  Trace
    ( sp "MOSI at the SCK rising edges = %s" (hex_list words),
      fun t -> let got = spi_mosi t in if got = words then None else Some ("MOSI " ^ hex_list got) )

let spi_cfg = nco 0x000800 0x000500

(* ------------------------------------------------------------------ I2C (SCL uio[2] = V bit 7, SDA uio[3] = V bit 8) *)
type i2c_peer = {
  mutable pscl : int; mutable psda : int; mutable state : int (* 0 idle, 1 receive, 2 ack *);
  mutable nb : int; mutable byte : int; mutable got : int list; mutable stop_seen : bool;
  mutable pend : (int * bool) list;  (* (cycle, SDA external level) *)
}

let bus fb vb j = match fb.last with Some o -> if bit fb.ext vb = 1 && not (pulls o j) then 1 else 0 | None -> 1

(* the slave peer of the I2C master run: ACKs every byte (5 cycles after the 8th SCL fall, released 5 cycles after
   the 9th), records the bytes and the STOP *)
let i2c_slave_peer fb (p : i2c_peer) () =
  let c = cnt fb in
  let scl = bus fb 7 2 and sda = bus fb 8 3 in
  if p.pscl = 1 && scl = 1 && p.psda = 1 && sda = 0 then begin p.state <- 1; p.nb <- 0; p.byte <- 0 end
  else if p.pscl = 1 && scl = 1 && p.psda = 0 && sda = 1 then begin p.state <- 0; p.stop_seen <- true end
  else if p.pscl = 0 && scl = 1 && p.state = 1 then begin p.byte <- (p.byte lsl 1) lor sda; p.nb <- p.nb + 1 end
  else if p.pscl = 1 && scl = 0 then begin
    if p.state = 1 && p.nb = 8 then begin
      p.got <- p.got @ [ p.byte ];
      p.pend <- p.pend @ [ (c + 5, false) ];
      p.state <- 2
    end
    else if p.state = 2 then begin
      p.pend <- p.pend @ [ (c + 5, true) ];
      p.state <- 1; p.nb <- 0; p.byte <- 0
    end
  end;
  p.pscl <- scl;
  p.psda <- sda;
  (match p.pend with
   | (t, lv) :: tl when c >= t -> ext_set fb 8 lv; p.pend <- tl
   | _ -> ())

type mstep = Scl of bool | Sda of bool | Wait of int | Wait_scl | Sample

(* the master bench of the I2C slave run: write [bytes] (the first is the address byte) with START and STOP *)
let i2c_master_script ~h bytes =
  let q = h / 2 in
  let clock bitv = [ Sda bitv; Wait q; Scl true; Wait_scl; Wait h; Scl false; Wait q ] in
  let byte b = List.concat_map (fun i -> clock (bit b (7 - i) = 1)) [ 0; 1; 2; 3; 4; 5; 6; 7 ] in
  let ack = [ Sda true; Wait q; Scl true; Wait_scl; Wait q; Sample; Wait q; Scl false; Wait q ] in
  [ Scl true; Sda true; Wait 300; Sda false; Wait h; Scl false; Wait q ]
  @ List.concat_map (fun b -> byte b @ ack) bytes
  @ [ Sda false; Wait q; Scl true; Wait_scl; Wait h; Sda true; Wait 300 ]

let i2c_master_peer fb script acks () =
  let rec go () =
    match !script with
    | [] -> ()
    | Scl x :: tl -> ext_set fb 7 x; script := tl; go ()
    | Sda x :: tl -> ext_set fb 8 x; script := tl; go ()
    | Sample :: tl -> acks := !acks @ [ bus fb 8 3 = 0 ]; script := tl; go ()
    | Wait n :: tl -> if n <= 1 then script := tl else script := Wait (n - 1) :: tl
    | Wait_scl :: tl -> if bus fb 7 2 = 1 then begin script := tl; go () end
  in
  go ()

(* ------------------------------------------------------------------ USB low speed (D+ uio[0] V bit 5, D- uio[1] V bit 6) *)
let lsb_bits x n = List.init n (fun i -> bit x i)

let crc_bits ~w ~poly ~init bits =
  let mask = (1 lsl w) - 1 in
  let r =
    List.fold_left (fun r b -> if bit r (w - 1) lxor b = 1 then ((r lsl 1) lxor poly) land mask else (r lsl 1) land mask) init bits
  in
  let c = r lxor mask in
  List.init w (fun i -> bit c (w - 1 - i))

let crc5 bits = crc_bits ~w:5 ~poly:0x05 ~init:0x1F bits
let crc16 bits = crc_bits ~w:16 ~poly:0x8005 ~init:0xFFFF bits
let pid_setup = 0x2D
let pid_out = 0xE1
let pid_in = 0x69
let pid_data0 = 0xC3
let pid_data1 = 0x4B
let pid_ack = 0xD2
let pid_nak = 0x5A
let usb_addr = 5

let tok_bits pid addr ep = let f = lsb_bits addr 7 @ lsb_bits ep 4 in lsb_bits pid 8 @ f @ crc5 f
let payload_bits payload = List.concat_map (fun b -> lsb_bits b 8) payload
let data_bits pid payload = let f = payload_bits payload in lsb_bits pid 8 @ f @ crc16 f
let hs_bits pid = lsb_bits pid 8

(* SYNC + bits, stuffed (a 0 after six 1s), NRZI from J (0 = transition), [dribble] extra symbols, EOP SE0 SE0 J *)
let wire ?(dribble = 0) bits =
  let rec stuff ones acc = function
    | [] -> List.rev acc
    | 1 :: tl -> if ones = 5 then stuff 0 (0 :: 1 :: acc) tl else stuff (ones + 1) (1 :: acc) tl
    | b :: tl -> stuff 0 (b :: acc) tl
  in
  let buf = Buffer.create 160 in
  let prev = ref 'J' in
  List.iter
    (fun b -> if b = 0 then prev := (if !prev = 'J' then 'K' else 'J'); Buffer.add_char buf !prev)
    (stuff 0 [] ([ 0; 0; 0; 0; 0; 0; 0; 1 ] @ bits));
  for _ = 1 to dribble do Buffer.add_char buf !prev done;
  Buffer.add_string buf "00J";
  Buffer.contents buf

let usb_bits_cycles n = ((n * 100) + 2) / 3  (* n low-speed bit times at 20 ns *)

(* the host: packets (start cycle, symbols); idle J *)
let usb_host fb (q : (int * string) list ref) () =
  let c = cnt fb in
  let sym =
    List.fold_left
      (fun acc (st, s) ->
         match acc with
         | Some _ -> acc
         | None -> let i = (c - st) * 3 / 100 in if c >= st && i < String.length s then Some s.[i] else None)
      None !q
  in
  let dp, dm = match sym with Some 'K' -> (true, false) | Some '0' -> (false, false) | _ -> (false, true) in
  ext_set fb 5 dp;
  ext_set fb 6 dm

let usb_send q at s = q := !q @ [ (at, s) ]
let usb_len s = usb_bits_cycles (String.length s)

(* the device's first packet starting at row index >= i0: the bits after SYNC, unstuffed; None if none *)
let usb_decode (t : tr) i0 =
  let n = Array.length t.os in
  let rec find i = if i >= n then None else let o = t.os.(i) in if oe_bit o 0 = 1 && out_bit o 0 = 1 && out_bit o 1 = 0 then Some i else find (i + 1) in
  match find i0 with
  | None -> None
  | Some s0 ->
    let raw = ref [] and prev = ref 'J' and k = ref 0 and fin = ref false in
    while not !fin do
      let j = s0 + (((!k * 100) + 50) / 3) in
      if j >= n then fin := true
      else begin
        let o = t.os.(j) in
        let sym = if oe_bit o 0 = 0 then 'Z' else match (out_bit o 0, out_bit o 1) with 1, 0 -> 'K' | 0, 1 -> 'J' | _ -> '0' in
        if sym = 'Z' || sym = '0' then fin := true
        else begin raw := (if sym = !prev then 1 else 0) :: !raw; prev := sym; incr k end
      end
    done;
    let rec unstuff ones acc = function
      | [] -> List.rev acc
      | b :: tl -> if ones = 6 then unstuff 0 acc tl else if b = 1 then unstuff (ones + 1) (1 :: acc) tl else unstuff 0 (0 :: acc) tl
    in
    let bits = unstuff 0 [] (List.rev !raw) in
    let rec drop n l = if n = 0 then l else match l with [] -> [] | _ :: tl -> drop (n - 1) tl in
    Some (drop 8 bits)

let bits_val l = List.fold_left (fun (acc, i) b -> (acc lor (b lsl i), i + 1)) (0, 0) l |> fst

let rec take n l = if n = 0 then [] else match l with [] -> [] | x :: tl -> x :: take (n - 1) tl
let rec drop n l = if n = 0 then l else match l with [] -> [] | _ :: tl -> drop (n - 1) tl

let usb_reply_pid ~from want =
  Trace
    ( sp "the device's first packet from cycle %d has PID 0x%02X" from want,
      fun t ->
        match usb_decode t (idx_of t from) with
        | None -> Some "no device packet"
        | Some bits -> let p = bits_val (take 8 bits) in if p = want && List.length bits >= 8 then None else Some (sp "PID 0x%02X (%d bits)" p (List.length bits)) )

let usb_reply_data ~from pid payload =
  let want = lsb_bits pid 8 @ payload_bits payload @ crc16 (payload_bits payload) in
  Trace
    ( sp "the device's first packet from cycle %d is PID 0x%02X, %s, CRC16" from pid (hex_list payload),
      fun t ->
        match usb_decode t (idx_of t from) with
        | None -> Some "no device packet"
        | Some bits ->
          if bits = want then None
          else
            Some
              (sp "%d bits, PID 0x%02X, bytes %s" (List.length bits) (bits_val (take 8 bits))
                 (hex_list (List.init ((List.length bits - 8) / 8) (fun i -> bits_val (take 8 (drop (8 + (8 * i)) bits)))))) )

let usb_hw = (* fw/usb/usb_device.s HOST CONFIGURATION, 50 MHz: chip OSEL_UIO_A uio[0] <- vp0, uio[1] <- vp1 *) 0x0021
let p_setup = [ 0x80; 0x06; 0x00; 0x01; 0x00; 0x00; 0x08; 0x00 ]
let p_out = [ 0x01; 0x23; 0xFF; 0xFF; 0x80; 0x7F; 0x00; 0xFE ]
let p_in = [ 0x12; 0x01; 0xFF; 0xFF; 0x00; 0x7E; 0x81; 0x08 ]
let words_of payload = List.init (List.length payload / 2) (fun k -> List.nth payload (2 * k) lor (List.nth payload ((2 * k) + 1) lsl 8))

(* cases.in_push: bit count 8 + 8n, {byte0 << 8 | PID}, {byte2 << 8 | byte1}, ... *)
let in_push_words pid payload =
  let stream = pid :: payload in
  let stream = if List.length stream mod 2 = 1 then stream @ [ 0 ] else stream in
  (8 + (8 * List.length payload)) :: words_of stream

let first_pkt = 1000  (* cases.FIRST_PKT_NS = 20000 ns *)

(* usb_device.s loaded on core 0, configured as cases.script (records, OSEL_UIO_A, Y = address), [extra] after the
   records (bench overrides), started; returns the host queue *)
let usb_device_setup ?(extra = []) fb =
  let p = fw "usb_device" "fw/usb/usb_device.s" in
  reset fb;
  let q = ref [] in
  fb.peers <- fb.peers @ [ usb_host fb q ];
  goto fb 256;
  load fb 0 p;
  configure fb 0 p extra;
  op fb (B.wcfg 3 0x03 usb_hw);
  op fb (y_ 0 usb_addr);
  op fb (start 0);
  q

(* send a token and a data packet (gap 2 bits, cases.TOKEN_DATA_GAP) from cycle [at]; returns the end of the data EOP *)
let usb_token_data ?(dribble = 0) fb q at tokpid payload_pid payload =
  let tk = wire ~dribble (tok_bits tokpid usb_addr 0) in
  usb_send q at tk;
  let t2 = at + usb_bits_cycles (String.length tk - 1 + 2) in
  let d = wire (data_bits payload_pid payload) in
  usb_send q t2 d;
  ignore fb;
  t2 + usb_len d

(* ------------------------------------------------------------------ stimuli *)
type st = { name : string; cores : int; kind : string; src : string; build : unit -> S.t * exp list }

let finish fb tail = idle fb tail; B.to_stim fb.bb

(* --- firmware runs --- *)
let fw_uart_tx () =
  let fb = mk [ "fset f-fw-uart-tx: fw/uart/uart_tx.s 8E1 1 Mbaud, uartcases host_config/_setup" ] in
  let p = fw "uart_tx" "fw/uart/uart_tx.s" in
  reset fb;
  goto fb 256;
  load fb 0 p;
  idle fb 1;
  configure fb 0 p ([ (0x00, 0x0010); (0x13, 0x0000); (0x08, 0x0011); (0x0D, 0x0020); (0x09, 0x0001); (0x0A, 0x0000); (0x0B, 0x0000) ] @ uart_nco @ [ (0x06, 0) ]);
  op fb (B.wcfg 3 0x01 0x0020);
  op fb (y_ 0 0x0001);
  op fb (tr_ 0 8);
  let chars = [ 0x55; 0xA3; 0x0F; 0xC1 ] in
  ops fb [ B.push 0 0xA355; B.push 0 0xC10F ];
  op fb (start 0);
  let t = finish fb ((4 * 12 * uart_p) + 600) in
  ( t,
    [ uart_expect ~what:"uo_out[4]" ~level:(fun o -> uo_bit o 4) ~p:uart_p ~nbits:8 ~parity:true chars;
      (* a width-1 CRC (the parity bit) leaves TX_PH = 3 within its tick (run f1: never 3 after a step), so the
         parity slot shows as the pending OUTCRC request; the model holds the instruction's n field (width - 1,
         decode.ml Outcrc), so OUTCRC 1 is Some 0 (run b1: "= Some 1" never held) *)
      Ever ("core0 REQ.OUTCRC pending (the parity slot)", fun c -> (c0 c).Model.rq_outcrc <> None);
      Ever ("core0 tick not delivered (engine-owned slot)", fun c -> c.o.Model.mons.(0).Model.tick && not c.o.Model.mons.(0).Model.tick_d);
      Final ("core0 TX FIFO empty", fun s -> if s.Model.cores.(0).Model.txf = [] then None else Some (hex_list s.Model.cores.(0).Model.txf)) ] )

let uart_rx_cfg ~parity = [ (0x11, 0x0330); (0x00, 0x1000); (0x13, 0x0008); (0x08, if parity then 0x0012 else 0x0002); (0x0D, 0x0020); (0x09, 0x0001); (0x0A, 0x0000); (0x0C, 0x0000) ] @ uart_nco @ [ (0x06, 0) ]

let fw_uart_rx () =
  let fb = mk [ "fset f-fw-uart-rx: fw/uart/uart_rx.s 8E1 1 Mbaud on ui_in[3], uartcases host_config" ] in
  let p = fw "uart_rx" "fw/uart/uart_rx.s" in
  let t0 = 1000 in
  let fr = [ (t0, uart_frame ~nbits:8 ~parity:true 0x3C); (t0 + (13 * uart_p), uart_frame ~nbits:8 ~parity:true 0xA5);
             (t0 + (26 * uart_p), uart_frame ~nbits:8 ~parity:true ~bad_parity:true 0x81) ] in
  reset fb;
  fb.peers <- [ line_peer fb ~vb:3 ~p:uart_p fr ];
  goto fb 256;
  load fb 0 p;
  idle fb 1;
  configure fb 0 p (uart_rx_cfg ~parity:true);
  op fb (y_ 0 0x1000);
  op fb (tr_ 0 9);
  op fb (start 0);
  if cnt fb >= t0 - 100 then gerr "the set-up ends in cycle %d, too late for the first frame" (cnt fb);
  goto fb (t0 + (40 * uart_p) + 400);
  let t = B.to_stim fb.bb in
  (t, [ rxf_is 0 [ 0x078; 0x14A; 0x303 ] ])

let spi_setup fb core =
  let p = fw "spi_master" "fw/spi/spi_master.s" in
  load fb core p;
  idle fb 1;
  configure fb core p (spi_cfg @ [ (0x01, 0x0000) ]);
  op fb (tr_ core 2)

let fw_spi () =
  let fb = mk [ "fset f-fw-spi: fw/spi/spi_master.s mode 0, 8 bit MSB first, P = 8; spicases complement peer" ] in
  reset fb;
  goto fb 256;
  spi_setup fb 0;
  op fb (B.wcfg 3 0x03 0x1024);
  ops fb [ B.push 0 0x0000; B.push 0 0x0003; B.push 0 0x00A5; B.push 0 0x003C; B.push 0 0x000F ];
  fb.peers <- [ spi_peer fb ];
  op fb (start 0);
  let t = finish fb 1200 in
  ( t,
    [ spi_expect [ 0xA5; 0x3C; 0x0F ]; rxf_is 0 [ 0x5A; 0xC3; 0xF0 ];
      Final ("CS_n (core0 vp3) high", fun s -> if bit s.Model.cores.(0).Model.out 3 = 1 then None else Some "CS low") ] )

let i2c_hw = 0x2100

let fw_i2c_master () =
  let fb = mk [ "fset f-fw-i2c-master: fw/i2c/i2c_master.s 400 kHz, i2ccases host_config; slave peer ACKs" ] in
  let p = fw "i2c_master" "fw/i2c/i2c_master.s" in
  reset fb;
  fb.od <- (1 lsl 7) lor (1 lsl 8);
  fb.ext <- (1 lsl 7) lor (1 lsl 8);
  goto fb 256;
  load fb 0 p;
  idle fb 1;
  configure fb 0 p (nco 0x001900 0x002E00 @ [ (0x06, 0); (0x01, 0x0005) ]);
  op fb (B.wcfg 3 0x03 i2c_hw);
  op fb (tr_ 0 46875);
  ops fb [ B.push 0 0xA081; B.push 0 0x3C80; B.push 0 0xC582 ];
  fb.od <- (1 lsl 7) lor (1 lsl 8);
  fb.ext <- (1 lsl 7) lor (1 lsl 8);
  let pr = { pscl = 1; psda = 1; state = 0; nb = 0; byte = 0; got = []; stop_seen = false; pend = [] } in
  fb.peers <- [ i2c_slave_peer fb pr ];
  op fb (start 0);
  idle fb 6000;
  let got = pr.got and stop_seen = pr.stop_seen in
  let t = B.to_stim fb.bb in
  ( t,
    [ rxf_is 0 [ 0x140; 0x078; 0x18A ];
      Trace ("the slave peer received A0 3C C5 and a STOP (generation run)", fun _ -> if got = [ 0xA0; 0x3C; 0xC5 ] && stop_seen then None else Some (sp "peer bytes %s, STOP %b" (hex_list got) stop_seen)) ] )

let fw_i2c_slave () =
  let fb = mk [ "fset f-fw-i2c-slave: fw/i2c/i2c_slave.s, i2ccases host_config (TR = D = 20, Y = 0xA0); bench master" ] in
  let p = fw "i2c_slave" "fw/i2c/i2c_slave.s" in
  reset fb;
  fb.od <- (1 lsl 7) lor (1 lsl 8);
  fb.ext <- (1 lsl 7) lor (1 lsl 8);
  goto fb 256;
  load fb 0 p;
  idle fb 1;
  configure fb 0 p (nco 0xFFFFFF 0xFFFFFF @ [ (0x06, 0); (0x01, 0x0000) ]);
  op fb (B.wcfg 3 0x03 i2c_hw);
  op fb (tr_ 0 20);
  op fb (y_ 0 0xA0);
  fb.od <- (1 lsl 7) lor (1 lsl 8);
  fb.ext <- (1 lsl 7) lor (1 lsl 8);
  op fb (start 0);
  let script = ref (i2c_master_script ~h:150 [ 0xA0; 0x11; 0x22 ]) and acks = ref [] in
  fb.peers <- [ i2c_master_peer fb script acks ];
  until fb "the master's script" (fun () -> !script = []);
  idle fb 200;
  let a = !acks in
  let t = B.to_stim fb.bb in
  ( t,
    [ rxf_is 0 [ 0x1A0; 0x011; 0x022; 0x200 ];
      Trace ("the master saw 3 ACKs (generation run)", fun _ -> if a = [ true; true; true ] then None else Some (sp "ACKs %s" (String.concat "," (List.map string_of_bool a)))) ] )

let fw_usb_setup () =
  let fb = mk [ "fset f-fw-usb-setup: fw/usb/usb_device.s, cases.script; SETUP + DATA0 (cases U-04)" ] in
  let q = usb_device_setup fb in
  let e = usb_token_data fb q first_pkt pid_setup pid_data0 p_setup in
  goto fb (e + usb_bits_cycles 60);
  let t = B.to_stim fb.bb in
  ( t,
    [ usb_reply_pid ~from:e pid_ack; rxf_is 0 ([ 0x002D ] @ words_of p_setup @ [ 0x4800 ]);
      Final ("EV0 set", fun s -> if bit s.Model.evt 0 = 1 then None else Some (sp "EVT %02X" s.Model.evt)) ] )

let fw_usb_in () =
  let fb = mk [ "fset f-fw-usb-in: fw/usb/usb_device.s, cases.script; IN with cases.in_push(DATA1, P_IN), host ACK" ] in
  let q = usb_device_setup fb in
  ops fb (List.map (B.push 0) (in_push_words pid_data1 p_in));
  op fb (B.wevt ~set:0x20 ~clr:0);
  let tk = wire (tok_bits pid_in usb_addr 0) in
  usb_send q first_pkt tk;
  let e = first_pkt + usb_len tk in
  goto fb e;
  until fb "the device drives the line" (fun () -> last_o fb (fun o -> oe_bit o 0 = 1));
  until fb "the device releases the line" (fun () -> last_o fb (fun o -> oe_bit o 0 = 0));
  let ack = wire (hs_bits pid_ack) in
  let ta = cnt fb + usb_bits_cycles 4 in
  usb_send q ta ack;
  goto fb (ta + usb_len ack + usb_bits_cycles 40);
  let t = B.to_stim fb.bb in
  ( t,
    [ usb_reply_data ~from:e pid_data1 p_in;
      Final ("EV1 set, EV5 clear", fun s -> if bit s.Model.evt 1 = 1 && bit s.Model.evt 5 = 0 then None else Some (sp "EVT %02X" s.Model.evt)) ] )

let fw_tri () =
  let fb = mk [ "fset f-fw-tri: core0 uart_tx 8N1, core1 uart_rx 8N1 (uo_out[4] looped to ui_in[3]), core2 spi_master mode 0" ] in
  let ptx = fw "uart_tx" "fw/uart/uart_tx.s" and prx = fw "uart_rx" "fw/uart/uart_rx.s" in
  reset fb;
  goto fb 256;
  load fb 0 ptx;
  load fb 1 prx;
  spi_setup fb 2;
  configure fb 0 ptx ([ (0x00, 0x0010); (0x13, 0x0000); (0x08, 0x0011); (0x0D, 0x0020); (0x09, 0x0001); (0x0A, 0x0000); (0x0B, 0x0000) ] @ uart_nco @ [ (0x06, 0) ]);
  configure fb 1 prx (uart_rx_cfg ~parity:false);
  op fb (B.wcfg 3 0x01 0x0020);
  op fb (B.wcfg 3 0x03 0x90AC);
  ops fb [ y_ 0 0x0000; tr_ 0 8; y_ 1 0x1000; tr_ 1 8 ];
  ops fb [ B.push 0 0x3231; B.push 0 0x3433 ];
  ops fb [ B.push 2 0x0000; B.push 2 0x0003; B.push 2 0x00A5; B.push 2 0x003C; B.push 2 0x000F ];
  let hi = ref false in
  let loop () =
    match fb.last with
    | Some o -> if uo_bit o 4 = 1 then hi := true; ext_set fb 3 ((not !hi) || uo_bit o 4 = 1)
    | None -> ext_set fb 3 true
  in
  fb.peers <- [ loop; spi_peer fb ];
  ops fb [ start 1; start 2; start 0 ];
  let t = finish fb ((4 * 11 * uart_p) + 1200) in
  ( t,
    [ uart_expect ~what:"uo_out[4] (core0)" ~level:(fun o -> uo_bit o 4) ~p:uart_p ~nbits:8 ~parity:false [ 0x31; 0x32; 0x33; 0x34 ];
      rxf_is 1 [ 0x62; 0x64; 0x66; 0x68 ]; rxf_is 2 [ 0x5A; 0xC3; 0xF0 ] ] )

(* --- directed: generic transmit set-up on core 0, P = 20 cycles, TX pad uo_out[4] *)
let gen_nco = nco 0x001400 0x000A00

let directed fb name src extra =
  let p = assemble name src in
  reset fb;
  goto fb 256;
  load fb 0 p;
  idle fb 1;
  configure fb 0 p extra;
  p

let rf1 () =
  let fb = mk [ "fset f-rf1-idle: R-F1, NOSTALL underrun on the engine TX vpin, SHIFT_CTL.TX_IDLE flipped before the tick" ] in
  let src = "        SETX vp0=1\nloop:   WAIT TICK\n        OUTB vp0\n        WAIT TICK\n        WAIT TICK\n        JMP loop\n" in
  ignore (directed fb "rf1" src ([ (0x00, 0x3400); (0x13, 0x0000); (0x08, 0x0001) ] @ gen_nco @ [ (0x06, 0) ]));
  op fb (B.wcfg 3 0x01 0x0020);
  op fb (start 0);
  let idle_pending () = let h = (core0 fb).Model.txhold in h.Model.tv && h.Model.tidle in
  let cur = ref 0x3400 in
  for _ = 1 to 4 do
    until fb "an underrunning OUTB" idle_pending;
    cur := !cur lxor 0x2000;
    op fb (B.wcfg 0 0x00 !cur);
    until fb "the idle slot" (fun () -> not (idle_pending ()))
  done;
  let t = finish fb 100 in
  ( t,
    [ Rises ("a host write of SHIFT_CTL in a cycle where core0's TXHOLD holds an IDLE slot", 4, fun c ->
          let h = c.b.(0).Model.txhold in
          h.Model.tv && h.Model.tidle && (match c.op with Some o -> o.Model.typ = 1 && o.Model.addr = 0x000 | None -> false));
      Ever ("core0 TXHOLD still valid IDLE in the cycle the host changes SHIFT_CTL.TX_IDLE", fun c ->
          let h = (c0 c).Model.txhold in h.Model.tv && h.Model.tidle && bit (c0 c).Model.cfg.(0) 13 <> bit c.b.(0).Model.cfg.(0) 13);
      Final ("UNDERRUN set", fun s -> if s.Model.cores.(0).Model.underrun then None else Some "UNDERRUN 0") ] )

(* R-F1, reverse direction (README 4.3, added 2026-11-22, ruling 51): TX_IDLE 0 at every underrunning OUTB (TXHOLD.VALUE
   0), set to 1 before the emitting tick and back to 0 after it; vp0 is driven back to 0 by the program after each slot,
   so only an idle slot that emits TX_IDLE (not TXHOLD.VALUE) can drive it to 1 *)
let rf1_rev () =
  let fb = mk [ "fset f-rf1-rev: R-F1 reverse direction, TX_IDLE 0 at the underrunning OUTB, set to 1 before the tick" ] in
  let src = "        SETX vp0=0\nloop:   WAIT TICK\n        OUTB vp0\n        WAIT TICK\n        WAIT TICK\n        SETV vp0=0\n        JMP loop\n" in
  ignore (directed fb "rf1rev" src ([ (0x00, 0x1400); (0x13, 0x0000); (0x08, 0x0001) ] @ gen_nco @ [ (0x06, 0) ]));
  op fb (B.wcfg 3 0x01 0x0020);
  op fb (start 0);
  let idle_pending () = let h = (core0 fb).Model.txhold in h.Model.tv && h.Model.tidle in
  for i = 1 to 4 do
    until fb "an underrunning OUTB" idle_pending;
    let v = (core0 fb).Model.txhold.Model.tvalue in
    if v <> 0 then gerr "f-rf1-rev: TXHOLD.VALUE %d at underrun %d, want 0 (TX_IDLE 0 at the OUTB)" v i;
    op fb (B.wcfg 0 0x00 0x3400);
    until fb "the idle slot" (fun () -> not (idle_pending ()));
    op fb (B.wcfg 0 0x00 0x1400)
  done;
  let t = finish fb 100 in
  ( t,
    [ Rises ("a host write setting SHIFT_CTL.TX_IDLE = 1 in a cycle where core0's TXHOLD holds an IDLE slot with VALUE 0", 4, fun c ->
          let h = c.b.(0).Model.txhold in
          h.Model.tv && h.Model.tidle && h.Model.tvalue = 0
          && (match c.op with Some o -> o.Model.typ = 1 && o.Model.addr = 0x000 && bit o.Model.data 13 = 1 | None -> false));
      Rises ("uo_out[4] (core0 vp0, the TX vpin) = 1", 4, fun c -> uo_bit c.o 4 = 1);
      Final ("UNDERRUN set", fun s -> if s.Model.cores.(0).Model.underrun then None else Some "UNDERRUN 0") ] )

(* R-F1, pair mode (README 4.3, added 2026-11-22, ruling 51): BE_PINS DIFF = 1, VP_A = vp0 (D+, uo_out[4]), VP_B = vp1
   (D-, uo_out[5]); the program drives K before each OUTB; idle slots with TX_IDLE 0, 1, 0, 1 must all drive J *)
let rf1_pair () =
  let fb = mk [ "fset f-rf1-pair: R-F1 pair mode (DIFF = 1), the idle slot drives J whatever SHIFT_CTL.TX_IDLE is" ] in
  let src = "        SETX vp0=1, vp1=0\nloop:   WAIT TICK\n        OUTB vp0\n        WAIT TICK\n        WAIT TICK\n        SETV vp0=1, vp1=0\n        JMP loop\n" in
  ignore (directed fb "rf1pair" src ([ (0x00, 0x3400); (0x13, 0x0014); (0x08, 0x0001) ] @ gen_nco @ [ (0x06, 0) ]));
  op fb (B.wcfg 3 0x01 0x0820);
  op fb (start 0);
  let idle_pending () = let h = (core0 fb).Model.txhold in h.Model.tv && h.Model.tidle in
  let cur = ref 0x3400 in
  for _ = 1 to 4 do
    until fb "an underrunning OUTB" idle_pending;
    cur := !cur lxor 0x2000;
    op fb (B.wcfg 0 0x00 !cur);
    until fb "the idle slot" (fun () -> not (idle_pending ()))
  done;
  let t = finish fb 100 in
  let j (o : Model.outputs) = uo_bit o 4 = 0 && uo_bit o 5 = 1 in
  let txi c = bit (c0 c).Model.cfg.(0) 13 in
  ( t,
    [ Rises ("J at core0's pair pins (uo_out[4] = D+ = 0, uo_out[5] = D- = 1)", 4, fun c -> j c.o);
      Ever ("J at the pair pins with SHIFT_CTL.TX_IDLE = 1", fun c -> j c.o && txi c = 1);
      Ever ("J at the pair pins with SHIFT_CTL.TX_IDLE = 0", fun c -> j c.o && txi c = 0);
      Final ("UNDERRUN set", fun s -> if s.Model.cores.(0).Model.underrun then None else Some "UNDERRUN 0") ] )

(* packet transmit set-up (usb_device's packet configuration on core 0, D+ uio[0], D- uio[1]) *)
let pkt_cfg shift = [ (0x11, 0x0065); (0x13, 0x0034); (0x08, 0x0007); (0x00, shift); (0x01, 0x0002) ] @ nco 0x002155 0x005FFF @ [ (0x06, 0x0010); (0x14, 22); (0x0E, 0) ]

let hs_src pid = sp "        LDI  OSR, #0x%X\n        CTL  PKT_TX_START\n        LDI  X, #8\nhs:     OUTB vp0\n        WAIT TICK\n        DJNZ X, hs\n        CTL  PKT_TX_END\n        WAIT TICK\n        PARK\n" pid

let rf2 () =
  let fb = mk [ "fset f-rf2-hosterr: R-F2 (host error), PKT_MODE cleared by the host during a packet phase" ] in
  ignore (directed fb "rf2" (hs_src pid_ack) (pkt_cfg 0x1000));
  op fb (B.wcfg 3 0x03 usb_hw);
  fb.ext <- 1 lsl 6;
  op fb (start 0);
  until fb "a packet phase" (fun () -> let x = (core0 fb).Model.tx_ph in x <> 0 && x <> 3);
  op fb (B.wcfg 0 0x13 0x0014);
  let t = finish fb 200 in
  (t, [ Ever ("core0 TX_PH in 1..7 and not 3", fun c -> let x = (c0 c).Model.tx_ph in x <> 0 && x <> 3); stopped_at_end ])

let rf3 name be_ctl () =
  let fb = mk [ sp "fset %s: R-F3, CTL BE_RESET with BE_CTL 0x%04X, out[VP_A] and VIS[VP_B] different" name be_ctl ] in
  let src =
    "        SETX vp0=0\n        WAIT TICK\n        CTL  BE_RESET\n        WAIT TICK\n        WAIT TICK\n        SETV vp0=1\n        WAIT TICK\n        CTL  BE_RESET\n        WAIT TICK\n        WAIT TICK\n        PARK\n"
  in
  ignore (directed fb name src ([ (0x11, 0x0000); (0x13, 0x0004); (0x08, be_ctl) ] @ gen_nco @ [ (0x06, 0) ]));
  op fb (B.wcfg 3 0x01 0x0020);
  fb.ext <- 1;
  op fb (start 0);
  until ~max:2000 fb "the first BE_RESET request" (fun () -> (core0 fb).Model.rq_be_reset);
  idle fb 50;
  fb.ext <- 0;
  let t = finish fb 200 in
  ( t,
    [ Rises ("core0 REQ.BE_RESET", 2, fun c -> (c0 c).Model.rq_be_reset);
      Ever ("core0 REQ.BE_RESET with out[VP_A] <> VIS[VP_B] (ui_in[0])", fun c -> (c0 c).Model.rq_be_reset && bit (c0 c).Model.out 0 <> bit c.v 0) ] )

(* a pair line peer: levels (dp, dm) on V bits 5, 6 from a list of (cycle, dp, dm) changes *)
let pair_changes fb l () =
  let c = cnt fb in
  List.iter (fun (t, dp, dm) -> if c >= t then begin ext_set fb 5 dp; ext_set fb 6 dm end) l

let rf4 () =
  let fb = mk [ "fset f-rf4-lastjk: R-F4 and re-phasing on an M edge: pair receive with CLKREC_EN, J/K changes while waiting and while halted" ] in
  ignore (directed fb "rf4" "l:      WAIT TICK\n        JMP  l\n" ([ (0x11, 0x0065); (0x13, 0x0014); (0x08, 0x0006) ] @ nco 0x002155 0x001000 @ [ (0x06, 0x0001) ]));
  fb.ext <- 1 lsl 6;
  op fb (start 0);
  let t0 = cnt fb + 100 in
  let durs = [ 40; 70; 35; 90; 33; 66; 51; 38; 77; 45; 60; 34; 81; 47; 36; 92; 58; 41; 69; 37 ] in
  let changes = ref [] and t = ref t0 and k = ref true in
  for _ = 1 to 3 do
    List.iter (fun d -> changes := !changes @ [ (!t, !k, not !k) ]; t := !t + d; k := not !k) durs
  done;
  fb.peers <- [ pair_changes fb !changes ];
  goto fb (t0 + 700);
  op fb (stop 0);
  idle fb 500;
  op fb (start 0);
  goto fb (!t + 200);
  let st = B.to_stim fb.bb in
  ( st,
    [ Ever ("core0 halted while the line changes", fun c -> halted c.b.(0) && halted (c0 c) && c.v <> c.pv);
      Ever ("core0 LAST_JK changes in a running cycle", fun c -> (not (halted (c0 c))) && (c0 c).Model.last_jk <> c.b.(0).Model.last_jk);
      Ever ("a tick of core0", fun c -> c.o.Model.mons.(0).Model.tick) ] )

let rf5 () =
  let fb = mk [ "fset f-rf5-stuff: R-F5, generic pair receive with NRZI and STUFF_EN: six 1s, the stuffed 0, an SE0 at a tick" ] in
  ignore (directed fb "rf5" "        .wrap_target\n        WAIT TICK\n        INB  vp1\n        .wrap\n"
            ([ (0x11, 0x0065); (0x13, 0x0014); (0x08, 0x000E); (0x0D, 0x000D) ] @ gen_nco @ [ (0x06, 0) ]));
  fb.ext <- 1 lsl 6;
  op fb (start 0);
  (* NRZI symbols from J for the bits 0 1 1 1 1 1 1 0 1 0 0, then SE0, then J; one symbol per tick, changed 10 cycles
     after each tick of core 0 *)
  let bits = [ 0; 1; 1; 1; 1; 1; 1; 0; 1; 0; 0; 0; 1; 1; 1; 1; 1; 1; 0; 1 ] in
  let syms = ref [] and prev = ref 'J' in
  List.iter (fun b -> if b = 0 then prev := (if !prev = 'J' then 'K' else 'J'); syms := !syms @ [ !prev ]) bits;
  let syms = ref (!syms @ [ '0'; 'J'; 'J'; 'J' ]) in
  let next_at = ref (-1) in
  let peer () =
    let c = cnt fb in
    (match fb.last with Some o when o.Model.mons.(0).Model.tick -> next_at := c + 9 | _ -> ());
    if c = !next_at then
      match !syms with
      | s :: tl ->
        syms := tl;
        let dp, dm = match s with 'K' -> (true, false) | '0' -> (false, false) | _ -> (false, true) in
        ext_set fb 5 dp; ext_set fb 6 dm
      | [] -> ()
  in
  idle fb 60;
  fb.peers <- [ peer ];
  until fb "the line symbols" (fun () -> !syms = []);
  let t = finish fb 200 in
  ( t,
    [ Ever ("core0 STUFF_CNT >= 5", fun c -> (c0 c).Model.stuff_cnt >= 5);
      Ever ("core0 RXBIT changes", fun c -> (c0 c).Model.rxbit <> c.b.(0).Model.rxbit);
      Ever ("an SE0 on the pair in a tick cycle of core0", fun c -> c.o.Model.mons.(0).Model.tick && bit c.v 5 = 0 && bit c.v 6 = 0);
      Ever ("core0 ISR changes", fun c -> (c0 c).Model.isr <> c.b.(0).Model.isr); Ever ("core0 PC moves (the program runs)", fun c -> (c0 c).Model.pc <> c.b.(0).Model.pc) ] )

let rf6 () =
  let fb = mk [ "fset f-rf6-outcrc: R-F6, OUTCRC retiring with TXHOLD empty, and swept onto the tick that consumes TXHOLD" ] in
  let b = Buffer.create 2048 in
  Buffer.add_string b "        SETX vp0=1\n        LDI  OSR, #0x5A5\n        CTL  CRC_INIT\n";
  for _ = 1 to 4 do Buffer.add_string b "        WAIT TICK\n        OUTB vp0\n" done;
  Buffer.add_string b "        WAIT TICK\n        OUTCRC 4\n";
  for _ = 1 to 6 do Buffer.add_string b "        WAIT TICK\n" done;
  for k = 14 to 20 do
    Buffer.add_string b "        WAIT TICK\n        OUTB vp0\n";
    for _ = 1 to k do Buffer.add_string b "        NOP\n" done;
    Buffer.add_string b "        OUTCRC 4\n";
    for _ = 1 to 6 do Buffer.add_string b "        WAIT TICK\n" done
  done;
  Buffer.add_string b "        PARK\n";
  ignore (directed fb "rf6" (Buffer.contents b)
            ([ (0x00, 0x0000); (0x13, 0x0000); (0x08, 0x0011); (0x0D, 0x00E0); (0x09, 0x0003); (0x0A, 0); (0x0B, 0) ] @ gen_nco @ [ (0x06, 0) ]));
  op fb (B.wcfg 3 0x01 0x0020);
  op fb (start 0);
  until fb "the program's end (PARK)" (fun () -> (core0 fb).Model.pc >= 200 || cnt fb > 30000);
  let t = finish fb 300 in
  ( t,
    [ Ever ("core0 OUTCRC pending while TXHOLD is not valid", fun c -> (c0 c).Model.rq_outcrc <> None && not (c0 c).Model.txhold.Model.tv);
      Ever ("core0 TXHOLD.F", fun c -> (c0 c).Model.txhold.Model.tf);
      Ever ("core0 TX_PH = 3", fun c -> (c0 c).Model.tx_ph = 3) ] )

let rf8 () =
  let fb = mk [ "fset f-rf8-halt: R-F8, usb_device receiving SETUP + DATA0, STOP during the data EOP's SE0, START 40 cycles later" ] in
  let q = usb_device_setup fb in
  let e = usb_token_data fb q first_pkt pid_setup pid_data0 p_setup in
  let se0_from = e - usb_bits_cycles 3 in
  goto fb (se0_from + 15);
  op fb (stop 0);
  idle fb 40;
  op fb (start 0);
  goto fb (e + usb_bits_cycles 60);
  let t = B.to_stim fb.bb in
  ( t,
    [ Ever ("core0 halted with SE0_CNT > 0", fun c -> halted c.b.(0) && halted (c0 c) && (c0 c).Model.se0_cnt > 0);
      Final ("core0 RX FIFO starts with the SETUP marker 0x002D", fun s ->
          match s.Model.cores.(0).Model.rxf with 0x002D :: _ -> None | l -> Some ("RX FIFO " ^ hex_list l)) ] )

let rx_closes = fun (c : ctx) -> c.b.(0).Model.rx_ph <> 0 && (c0 c).Model.rx_ph = 0

let rf9 name src shift () =
  let fb = mk [ sp "fset %s: R-F9 and the firmware-vs-engine collisions, a one-word loop during packet receive" name ] in
  ignore (directed fb name src (pkt_cfg shift));
  let q = ref [] in
  fb.peers <- [ usb_host fb q ];
  op fb (B.wcfg 0 0x0E 0x0001);
  op fb (start 0);
  let e1 = usb_token_data fb q first_pkt pid_out pid_data0 p_out in
  let e2 = usb_token_data fb q (e1 + usb_bits_cycles 30) pid_out pid_data0 p_out in
  goto fb (e2 + usb_bits_cycles 30);
  let t = B.to_stim fb.bb in
  ( t,
    [ Rises ("a packet close of core0 (RX_PH back to 0)", 4, rx_closes);
      Ever ("core0 OVERRUN becomes set while its RX FIFO has room (a collision, not an overflow)", fun c ->
          (not c.b.(0).Model.overrun) && (c0 c).Model.overrun && List.length c.b.(0).Model.rxf < 8) ] )

let rf10 () =
  let fb = mk [ "fset f-rf10-dribble: R-F10, usb_device: OUT + DATA0 NAKed (EV4 = 0), ACK with dribble, SETUP token with dribble" ] in
  let q = usb_device_setup fb in
  let e1 = usb_token_data fb q first_pkt pid_out pid_data0 p_out in
  let ack = wire ~dribble:2 (hs_bits pid_ack) in
  let t2 = e1 + usb_bits_cycles 30 in
  usb_send q t2 ack;
  let t3 = t2 + usb_len ack + usb_bits_cycles 30 in
  let e3 = usb_token_data ~dribble:2 fb q t3 pid_setup pid_data0 p_setup in
  goto fb (e3 + usb_bits_cycles 200);
  let t = B.to_stim fb.bb in
  ( t,
    [ usb_reply_pid ~from:e1 pid_nak; Rises ("a packet close of core0", 4, rx_closes);
      Final ("no word of the NAKed OUT packet in the RX FIFO", fun s ->
          let l = s.Model.cores.(0).Model.rxf in if List.mem 0x00E1 l || List.mem 0x2301 l then Some ("RX FIFO " ^ hex_list l) else None) ] )

let rf11 () =
  let fb = mk [ "fset f-rf11-setd: R-F11, SETD on the engine's vpins between s0 and the release of a handshake, and after it" ] in
  let src =
    sp "        LDI  OSR, #0x%X\n        CTL  PKT_TX_START\n        LDI  X, #8\nhs:     OUTB vp0\n        WAIT TICK\n        SETD vp0=0, vp1=0\n        SETD vp0=1, vp1=1\n        DJNZ X, hs\n        CTL  PKT_TX_END\n        CTL  CLR_OSR\n        WAIT TICK\n        SETD vp0=0, vp1=0\n        WAIT TICK\n        SETD vp0=1, vp1=1\n        WAIT TICK\n        PARK\n"
      pid_ack
  in
  ignore (directed fb "rf11" src (pkt_cfg 0x1000));
  op fb (B.wcfg 3 0x03 usb_hw);
  fb.ext <- 1 lsl 6;
  op fb (start 0);
  let t = finish fb 2500 in
  ( t,
    [ Ever ("core0 TX_PH <> 0", fun c -> (c0 c).Model.tx_ph <> 0);
      Ever ("core0 oe changed while TX_PH <> 0", fun c -> (c0 c).Model.oe <> c.b.(0).Model.oe && c.b.(0).Model.tx_ph <> 0) ] )

let rf12 () =
  let fb = mk [ "fset f-rf12-txcls: R-F12, DATA0 sent, then PKT_TX_START and PKT_TX_END before two PID bits" ] in
  let src =
    sp "        LDI  OSR, #0x%X\n        CTL  PKT_TX_START\n        LDI  X, #8\nd:      OUTB vp0\n        WAIT TICK\n        DJNZ X, d\n        CTL  PKT_TX_END\n        LDI  X, #40\nw1:     WAIT TICK\n        DJNZ X, w1\n        CTL  PKT_TX_START\n        CTL  PKT_TX_END\n        LDI  X, #40\nw2:     WAIT TICK\n        DJNZ X, w2\n        PARK\n"
      pid_data0
  in
  ignore (directed fb "rf12" src (pkt_cfg 0x1000));
  op fb (B.wcfg 3 0x03 usb_hw);
  fb.ext <- 1 lsl 6;
  op fb (start 0);
  let t = finish fb 4500 in
  ( t,
    [ Rises ("core0 TX_PH = 1 (SYNC)", 2, fun c -> (c0 c).Model.tx_ph = 1);
      Ever ("core0 TX_PH = 7 (PCRC)", fun c -> (c0 c).Model.tx_ph = 7) ] )

let rf13 name shift () =
  let fb = mk [ sp "fset %s: R-F13, usb_device with SHIFT_CTL 0x%04X receiving IN and OUT tokens" name shift ] in
  let q = usb_device_setup ~extra:[ (0x00, shift) ] fb in
  let tk1 = wire (tok_bits pid_in usb_addr 0) in
  usb_send q first_pkt tk1;
  let t2 = first_pkt + usb_len tk1 + usb_bits_cycles 30 in
  let tk2 = wire (tok_bits pid_out usb_addr 0) in
  usb_send q t2 tk2;
  goto fb (t2 + usb_len tk2 + usb_bits_cycles 60);
  let t = B.to_stim fb.bb in
  ( t,
    [ Ever ("core0 PIDREG = 0x69 (IN)", fun c -> (c0 c).Model.pidreg = pid_in);
      Ever ("core0 PIDREG = 0xE1 (OUT)", fun c -> (c0 c).Model.pidreg = pid_out);
      Rises ("a packet close of core0", 2, rx_closes); Ever ("core0 PC moves (the program runs)", fun c -> (c0 c).Model.pc <> c.b.(0).Model.pc) ] )

let rf14 () =
  let fb = mk [ "fset f-rf14-hosterr: R-F14 (host error), PKT_MODE set by the host during a generic CRC phase" ] in
  let src =
    "        SETX vp0=1\n        LDI  OSR, #0x0A5\n        CTL  CRC_INIT\n        LDI  X, #8\nd:      WAIT TICK\n        OUTB vp0\n        DJNZ X, d\n        OUTCRC 8\n        LDI  X, #12\nw:      WAIT TICK\n        DJNZ X, w\n        CTL  BE_RESET\n        WAIT TICK\n        WAIT TICK\n        PARK\n"
  in
  ignore (directed fb "rf14" src ([ (0x00, 0x0000); (0x13, 0x0000); (0x08, 0x0011); (0x0D, 0x01E0); (0x09, 0x0007); (0x0A, 0); (0x0B, 0) ] @ gen_nco @ [ (0x06, 0) ]));
  op fb (B.wcfg 3 0x01 0x0020);
  op fb (start 0);
  until fb "the CRC phase" (fun () -> (core0 fb).Model.tx_ph = 3);
  op fb (B.wcfg 0 0x13 0x0020);
  let t = finish fb 300 in
  (t, [ Ever ("core0 TX_PH = 3", fun c -> (c0 c).Model.tx_ph = 3); stopped_at_end ])

let c_rephase () =
  let fb = mk [ "fset f-c-rephase: re-phasing on an M edge, generic single-ended receive with CLKREC_EN" ] in
  ignore (directed fb "crephase" "        .wrap_target\n        WAIT TICK\n        INB  vp1\n        .wrap\n"
            ([ (0x11, 0x0000); (0x13, 0x0004); (0x08, 0x0002) ] @ gen_nco @ [ (0x06, 0x0001) ]));
  fb.ext <- 1;
  op fb (start 0);
  let t0 = cnt fb + 60 in
  let durs = [ 37; 55; 23; 81; 46; 29; 64; 31; 72; 27; 58; 44 ] in
  let changes = ref [] and t = ref t0 and lv = ref false in
  for _ = 1 to 2 do List.iter (fun d -> changes := !changes @ [ (!t, !lv) ]; t := !t + d; lv := not !lv) durs done;
  let ch = !changes in
  fb.peers <- [ (fun () -> let c = cnt fb in List.iter (fun (tt, l) -> if c >= tt then ext_set fb 0 l) ch) ];
  goto fb (!t + 200);
  let st = B.to_stim fb.bb in
  ( st,
    [ Trace ("a tick interval of core0 other than 19..21 cycles (NCO period 20)", fun t ->
          let ticks = ref [] in
          Array.iteri (fun i o -> if o.Model.mons.(0).Model.tick then ticks := t.cyc.(i) :: !ticks) t.os;
          let rec odd = function a :: (b :: _ as tl) -> let d = a - b in if d < 19 || d > 21 then Some d else odd tl | _ -> None in
          match odd !ticks with Some _ -> None | None -> Some (sp "%d ticks, every interval 19..21" (List.length !ticks)));
      Ever ("core0 ISR changes", fun c -> (c0 c).Model.isr <> c.b.(0).Model.isr); Ever ("core0 PC moves (the program runs)", fun c -> (c0 c).Model.pc <> c.b.(0).Model.pc) ] )

let c_abort () =
  let fb = mk [ "fset f-c-abort: packet abort (UNDERRUN), usb_device IN with 8 bytes announced and 2 words pushed" ] in
  let q = usb_device_setup fb in
  ops fb (List.map (B.push 0) (take 3 (in_push_words pid_data1 p_in)));
  op fb (B.wevt ~set:0x20 ~clr:0);
  let tk = wire (tok_bits pid_in usb_addr 0) in
  usb_send q first_pkt tk;
  goto fb (first_pkt + usb_len tk + usb_bits_cycles 150);
  let t = B.to_stim fb.bb in
  ( t,
    [ Ever ("core0 TX_PH = 5 (ABORT)", fun c -> (c0 c).Model.tx_ph = 5);
      Final ("core0 UNDERRUN set", fun s -> if s.Model.cores.(0).Model.underrun then None else Some "UNDERRUN 0") ] )

let all () =
  [ { name = "f-fw-uart-tx"; cores = 1; kind = "fw"; src = "fw/uart/uart_tx.s"; build = fw_uart_tx };
    { name = "f-fw-uart-rx"; cores = 1; kind = "fw"; src = "fw/uart/uart_rx.s"; build = fw_uart_rx };
    { name = "f-fw-spi"; cores = 1; kind = "fw"; src = "fw/spi/spi_master.s"; build = fw_spi };
    { name = "f-fw-i2c-master"; cores = 1; kind = "fw"; src = "fw/i2c/i2c_master.s"; build = fw_i2c_master };
    { name = "f-fw-i2c-slave"; cores = 1; kind = "fw"; src = "fw/i2c/i2c_slave.s"; build = fw_i2c_slave };
    { name = "f-fw-usb-setup"; cores = 1; kind = "fw"; src = "fw/usb/usb_device.s"; build = fw_usb_setup };
    { name = "f-fw-usb-in"; cores = 1; kind = "fw"; src = "fw/usb/usb_device.s"; build = fw_usb_in };
    { name = "f-fw-tri"; cores = 3; kind = "fw"; src = "uart_tx+uart_rx+spi_master"; build = fw_tri };
    { name = "f-rf1-idle"; cores = 1; kind = "dir"; src = "R-F1"; build = rf1 };
    { name = "f-rf1-rev"; cores = 1; kind = "dir"; src = "R-F1:rev"; build = rf1_rev };
    { name = "f-rf1-pair"; cores = 1; kind = "dir"; src = "R-F1:pair"; build = rf1_pair };
    { name = "f-rf2-hosterr"; cores = 1; kind = "herr"; src = "R-F2"; build = rf2 };
    { name = "f-rf3-reset00"; cores = 1; kind = "dir"; src = "R-F3"; build = rf3 "f-rf3-reset00" 0x0004 };
    { name = "f-rf3-reset11"; cores = 1; kind = "dir"; src = "R-F3"; build = rf3 "f-rf3-reset11" 0x0007 };
    { name = "f-rf3-reset01"; cores = 1; kind = "dir"; src = "R-F3"; build = rf3 "f-rf3-reset01" 0x0006 };
    { name = "f-rf4-lastjk"; cores = 1; kind = "dir"; src = "R-F4"; build = rf4 };
    { name = "f-rf5-stuff"; cores = 1; kind = "dir"; src = "R-F5"; build = rf5 };
    { name = "f-rf6-outcrc"; cores = 1; kind = "dir"; src = "R-F6"; build = rf6 };
    { name = "f-rf8-halt"; cores = 1; kind = "dir"; src = "R-F8"; build = rf8 };
    { name = "f-rf9-clr"; cores = 1; kind = "dir"; src = "R-F9"; build = rf9 "f-rf9-clr" "        .wrap_target\n        CTL  CLR_ISR\n        .wrap\n" 0x1C00 };
    { name = "f-rf9-inb"; cores = 1; kind = "dir"; src = "R-F9"; build = rf9 "f-rf9-inb" "        .wrap_target\n        INB  vp3\n        .wrap\n" 0x1400 };
    { name = "f-rf10-dribble"; cores = 1; kind = "dir"; src = "R-F10"; build = rf10 };
    { name = "f-rf11-setd"; cores = 1; kind = "dir"; src = "R-F11"; build = rf11 };
    { name = "f-rf12-txcls"; cores = 1; kind = "dir"; src = "R-F12"; build = rf12 };
    { name = "f-rf13-dir"; cores = 1; kind = "dir"; src = "R-F13"; build = rf13 "f-rf13-dir" 0x1E00 };
    { name = "f-rf13-thr"; cores = 1; kind = "dir"; src = "R-F13"; build = rf13 "f-rf13-thr" 0x1C80 };
    { name = "f-rf14-hosterr"; cores = 1; kind = "herr"; src = "R-F14"; build = rf14 };
    { name = "f-c-rephase"; cores = 1; kind = "dir"; src = "chip:rephase"; build = c_rephase };
    { name = "f-c-abort"; cores = 1; kind = "dir"; src = "chip:abort"; build = c_abort } ]

(* the generator's own checks of its encoders (USB 2.0: SETUP addr 0 ep 0 is 2D 00 10, CRC5 field 0b00010; a
   zero-length data packet has CRC16 0000) *)
let selfcheck () =
  let c5 = crc5 (List.init 11 (fun _ -> 0)) in
  if c5 <> [ 0; 1; 0; 0; 0 ] then gerr "CRC5 of addr 0 ep 0 is %s, want 0 1 0 0 0" (String.concat " " (List.map string_of_int c5));
  if crc16 [] <> List.init 16 (fun _ -> 0) then gerr "CRC16 of no data is not 0";
  if wire (hs_bits pid_ack) <> "KJKJKJKKJJKJJKKK00J" then gerr "the ACK handshake on the wire is %s" (wire (hs_bits pid_ack))

let built (x : st) = let t, exps = x.build () in (t, exps @ [ no_rej ])

let cmd_gen dir =
  selfcheck ();
  let xs = all () in
  let nfail = ref 0 in
  let buf = Buffer.create 4096 in
  List.iter
    (fun (x : st) ->
       match built x with
       | exception Gen m -> incr nfail; print_endline (sp "FSET CHECK %s ERROR %s" x.name m)
       | exception e -> incr nfail; print_endline (sp "FSET CHECK %s ERROR %s" x.name (Printexc.to_string e))
       | t, exps ->
         let path = Filename.concat dir (x.name ^ ".stim") in
         S.write path t;
         let t' = S.read path in
         let fails, n = check t' exps in
         Out_channel.with_open_bin (Filename.concat dir (x.name ^ ".exp")) (fun oc ->
             List.iter (fun e -> Out_channel.output_string oc ("EXPECT " ^ exp_text e ^ "\n")) exps);
         let rows = Array.length t.S.rows in
         let lastc = rows - 4 in
         let md5 = Digest.to_hex (Digest.file path) in
         (match fails with
          | [] -> print_endline (sp "FSET CHECK %s OK %d expectations rows=%d" x.name n rows)
          | _ -> incr nfail; print_endline (sp "FSET CHECK %s FAIL %d of %d: %s" x.name (List.length fails) n (String.concat "; " fails)));
         let ck = if fails = [] then sp "OK:%d" n else sp "FAIL:%d/%d" (List.length fails) n in
         Buffer.add_string buf (sp "fset %s %d %s 0 %d %s %d %s %s\n" x.name x.cores x.kind rows md5 lastc ck x.src))
    xs;
  Out_channel.with_open_bin (Filename.concat dir "sets.txt") (fun oc ->
      Out_channel.output_string oc "# engine V2 run set F (test/lockstep/f/fset.ml gen): set name cores kind seed rows md5 last-cycle checks source\n";
      Out_channel.output_string oc (Buffer.contents buf));
  if !nfail = 0 then (print_endline (sp "FGEN OK %d stimuli" (List.length xs)); exit 0)
  else (print_endline (sp "FGEN CHECK-FAIL %d of %d stimuli" !nfail (List.length xs)); exit 1)

(* every CTRL START OP removed: the programs never run *)
let vacuous (t : S.t) =
  { t with S.rows = Array.map (fun (r : S.row) -> match r.S.op with Some o when o.Model.typ = 2 && o.Model.addr land 0xFF = 1 && o.Model.addr lsr 8 < 3 -> { r with S.op = None } | _ -> r) t.S.rows }

let cmd_bad () =
  let xs = all () in
  let wrong = ref 0 and n = ref 0 in
  List.iter
    (fun (x : st) ->
       match built x with
       | exception Gen m -> incr wrong; print_endline (sp "FBAD %s ERROR %s" x.name m)
       | exception e -> incr wrong; print_endline (sp "FBAD %s ERROR %s" x.name (Printexc.to_string e))
       | t, exps ->
         let planted =
           [ ("negated-first", t, (match exps with e :: rest -> negate e :: rest | [] -> []));
             ("never-reached", t, At (1_000_000_000, "EVT = 0", fun c -> c.s.Model.evt = 0) :: exps);
             ("vacuous", vacuous t, exps) ]
         in
         List.iter
           (fun (pn, tt, ex) ->
              incr n;
              let fails, _ = check tt ex in
              if fails <> [] && (match ex with [] -> false | _ -> true) then print_endline (sp "FBAD %s/%s FAILS-AS-WANTED: %s" x.name pn (List.hd fails))
              else begin incr wrong; print_endline (sp "FBAD %s/%s WRONG: the planted case passes" x.name pn) end)
           planted)
    xs;
  if !wrong = 0 then (print_endline (sp "FBAD OK %d planted cases fail" !n); exit 0)
  else (print_endline (sp "FBAD WRONG %d of %d" !wrong !n); exit 1)

let () =
  match List.tl (Array.to_list Sys.argv) with
  | [ "gen"; dir ] -> (try cmd_gen dir with Stdlib.Exit -> exit 0 | Gen m -> print_endline ("FGEN ERROR: " ^ m); exit 2 | e -> print_endline ("FGEN ERROR: " ^ Printexc.to_string e); exit 2)
  | [ "bad" ] -> (try cmd_bad () with Stdlib.Exit -> exit 0 | e -> print_endline ("FBAD ERROR: " ^ Printexc.to_string e); exit 2)
  | _ -> print_endline "usage: fset.exe gen OUTDIR | bad"; exit 2
