(* test/lockstep/trav/travset.ml: the directed V2 stimulus set "trav" (role 乙, 2026-11-23; ruling 84 (b) and (f),
   traversal receipt docs/plans/2026-11-23-w4m-traversal/README.md section 3). Contract and predictions:
   docs/plans/w4-trav/README.md (committed before the first run). Requirements that the RTL and the model both
   implement and no V2 stimulus asserted: R-F9 (RD-93) with its controls, the visible rows of the isa 2.4 same-cycle
   ISR table, C3 rule (a) (S59), LISTEN gating (F-PASSIVE (a)), a stray OUTB at an IDLE tick, CLKREC_ADV 2-15, an RX_EN
   write mid-packet, the J, K and SE0 anchors. Round 5 (2026-11-23, ruling 90; README section 7): two more R-F9
   stimuli, trav-rf9-{clr,mov}-inveop, a close by an invalid EOP after a SYNC (36 stimuli, 108 planted cases). W6-C4
   (2026-12-01, ruling W6-27, role 乙; docs/plans/w6-c4/README.md section 4): four K7 stimuli (INBC, autopush as the
   firmware push, isa 2.4 row 1 with an autopush trigger) and two LEARN stimuli (isa 2.4 row 7 and the Q73 row, core0 in
   SHADOW with LEARN on vp2) (42 stimuli, 126 planted cases).

   Built like test/lockstep/f/fset.ml (its helpers are copied here, not shared): a closed-loop builder steps the
   reference model with every row as it is written; the expectations are checked on a fresh model run of the
   stimulus file as written. A firmware instruction that must act in one exact cycle X (the close cycle e of a
   packet, an engine insert, the PID-completion clear) is placed in two passes: pass 1 (the firmware stalls in
   WAIT EV0) finds X; pass 2 adds the host's WEVT EV0 in cycle X - d (d = 2 first) so that the word after WAIT EV0
   retires in X. The first expectation of such a stimulus (the gate) checks, in cycle X, the retire of that word, the
   event and OVERRUN = 0 before.

   usage (from the root of the tree; OCaml runs only on the build machine):
     travset.exe gen OUTDIR  OUTDIR/<name>.stim, <name>.exp, sets.txt ("trav name group pred rows md5 last-cycle x
                             checks source"); per stimulus "TRAVSET CHECK <name> OK <n> expectations rows=<r> md5=<m>
                             x=<X>" or "TRAVSET CHECK <name> FAIL <k> of <n>: ..." or "TRAVSET CHECK <name> ERROR
                             <why>", "TRAVSET INFO <name> ..." lines and, for the R-F9 stimuli, "TRAVSET SPEC <name>
                             on-model=HOLDS|DIFFERS: <the spec outcome>"; last line "TRAVGEN OK <n> stimuli" (exit 0),
                             "TRAVGEN CHECK-FAIL <k> of <n> stimuli" (exit 1) or "TRAVGEN ERROR: <why>" (exit 2)
     travset.exe bad         per stimulus: the first expectation negated, an expectation at a cycle never reached, and
                             the vacuous run (every START OP removed) must each fail; "TRAVBAD OK <n> planted cases
                             fail" (exit 0) or "TRAVBAD WRONG <k> of <n>" (exit 1) *)
open Modelrun_model
module B = Lockstep.Conv.Builder
module S = Lockstep.Stim
module A = Protoemu_asm.Asm

let sp = Printf.sprintf

exception Gen of string

let gerr fmt = Printf.ksprintf (fun m -> raise (Gen m)) fmt

(* ------------------------------------------------------------------ programs (as fset.ml) *)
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

let word (p : prog) i = match List.nth_opt p.words i with Some w -> w | None -> gerr "the program has no word %d" i

(* ------------------------------------------------------------------ the closed-loop builder *)
(* fset.ml's builder without the open-drain pulls, with host OPs scheduled by cycle (sched) *)
type fb = {
  bb : B.b;
  m : Model.t;
  mutable ext : int;  (* external level of the 13 inputs (V bit order) *)
  mutable since : int;  (* run rows since the last reset *)
  mutable last : Model.outputs option;
  mutable peers : (unit -> unit) list;
  mutable sched : (int * Model.op) list;  (* (cycle, OP) issued in the row of that cycle *)
}

let mk sources =
  { bb = B.create ~sources (); m = Model.create ~build:S.w4w5_build (); ext = 0; since = 0; last = None; peers = [];
    sched = [] }

let cnt fb = fb.m.Model.counter

let reset fb =
  B.reset ~low:1 fb.bb;
  for _ = 1 to 3 do ignore (Model.step fb.m ~rst:true ()) done;
  fb.since <- 0;
  fb.last <- None

let op_text (o : Model.op) = sp "%d.%03X.%04X" o.Model.typ o.Model.addr o.Model.data

let row ?op fb =
  List.iter (fun p -> p ()) fb.peers;
  let k = cnt fb in
  let op =
    match (List.assoc_opt k fb.sched, op) with
    | None, _ -> op
    | Some x, None -> Some x
    | Some x, Some y -> gerr "cycle %d: the scheduled OP %s meets the OP %s" k (op_text x) (op_text y)
  in
  let v = if fb.since < 2 then 0 else fb.ext land 0x1FFF in
  let rej0 = fb.m.Model.op_rej in
  B.cycle ~v ?op fb.bb;
  let o = Model.step fb.m ~v ?op () in
  (match op with
   | Some x when fb.m.Model.op_rej && not rej0 -> gerr "OP %s in cycle %d rejected by the model" (op_text x) k
   | _ -> ());
  fb.since <- fb.since + 1;
  fb.last <- Some o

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

let finish fb tail =
  idle fb tail;
  List.iter (fun (k, o) -> if k >= cnt fb then gerr "the scheduled OP %s of cycle %d was never issued" (op_text o) k) fb.sched;
  B.to_stim fb.bb

let set_bit x i b = if b then x lor (1 lsl i) else x land lnot (1 lsl i)
let ext_set fb i b = fb.ext <- set_bit fb.ext i b
let bit x i = (x lsr i) land 1
let core0 fb = fb.m.Model.cores.(0)
let load fb core (p : prog) = List.iteri (fun i w -> op fb (B.wprog core i w)) p.words

(* the program's configuration records, then the bench's values (later writes win; order of first appearance), then
   WRAP from .wrap_target/.wrap unless the bench gives one *)
let cfg_list (p : prog) extra =
  let order = ref [] and tbl = Hashtbl.create 16 in
  let add (a, x) = if not (Hashtbl.mem tbl a) then order := a :: !order; Hashtbl.replace tbl a x in
  List.iter add p.recs;
  List.iter add extra;
  (match p.wrap with Some w when not (List.mem_assoc 0x10 extra) -> add (0x10, w) | _ -> ());
  List.rev_map (fun a -> (a, Hashtbl.find tbl a)) !order

let configure fb core p extra = List.iter (fun (a, x) -> op fb (B.wcfg core a x)) (cfg_list p extra)
let start n = B.ctrl n 1
let tr_ n v = B.wreg n 2 v
let nco per h = [ (0x02, per land 0xFFFF); (0x03, per lsr 16); (0x04, h land 0xFFFF); (0x05, h lsr 16) ]

(* reset, scrub, load the program on core 0, configure it *)
let directed fb (p : prog) extra =
  reset fb;
  goto fb 256;
  load fb 0 p;
  idle fb 1;
  configure fb 0 p extra

(* ------------------------------------------------------------------ expectations (as fset.ml) *)
type ctx = { s : Model.t; o : Model.outputs; v : int; pv : int; b : Model.core array; k : int; op : Model.op option }

type exp =
  | Ever of string * (ctx -> bool)
  | Never of string * (ctx -> bool)
  | Rises of string * int * (ctx -> bool)  (* at least n rows where the predicate becomes true *)
  | Fewer of string * int * (ctx -> bool)  (* fewer than n such rows *)
  | At of int * string * (ctx -> bool)  (* the row of this counter *)
  | Final of string * (Model.t -> string option)  (* None = holds, Some what was observed *)

let exp_text = function
  | Ever (w, _) -> "ever " ^ w
  | Never (w, _) -> "never " ^ w
  | Rises (w, n, _) -> sp "rises>=%d %s" n w
  | Fewer (w, n, _) -> sp "rises<%d %s" n w
  | At (k, w, _) -> sp "at %d %s" k w
  | Final (w, _) -> "final " ^ w

let negate = function
  | Ever (w, f) -> Never (w, f)
  | Never (w, f) -> Ever (w, f)
  | Rises (w, n, f) -> Fewer (w, n, f)
  | Fewer (w, n, f) -> Rises (w, n, f)
  | At (k, w, f) -> At (k, "NOT " ^ w, fun c -> not (f c))
  | Final (w, f) -> Final ("NOT " ^ w, fun s -> match f s with None -> Some "it holds" | Some _ -> None)

let snap (s : Model.t) = Array.map Model.copy_core s.Model.cores

let check (t : S.t) exps =
  let s = Model.create ~build:t.S.build () in
  let ea = Array.of_list exps in
  let ne = Array.length ea in
  let hit = Array.make ne false and viol = Array.make ne None and nr = Array.make ne 0 and prevp = Array.make ne false in
  let atseen = Array.make ne false and atok = Array.make ne false in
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
              | Final _ -> ())
           ea;
         pv := r.S.v
       end)
    t.S.rows;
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
       | Final (_, f) -> (match f s with Some m -> bad m | None -> ()))
    ea;
  (List.rev !fails, ne)

exception Found of ctx

(* the context of the first cycle of a fresh model run of [t] at which [pred] holds *)
let ctx_first (t : S.t) pred =
  let s = Model.create ~build:t.S.build () in
  let pv = ref 0 in
  try
    Array.iter
      (fun (r : S.row) ->
         if r.S.rst <> S.Run then begin ignore (Model.step s ~rst:true ()); pv := 0 end
         else begin
           let k = s.Model.counter in
           let b = snap s in
           let o = Model.step s ~v:r.S.v ?op:r.S.op () in
           let c = { s; o; v = r.S.v; pv = !pv; b; k; op = r.S.op } in
           if pred c then raise (Found c);
           pv := r.S.v
         end)
      t.S.rows;
    None
  with Found c -> Some c

let no_rej = Final ("OP_REJ = 0 (every OP accepted)", fun s -> if s.Model.op_rej then Some "OP_REJ = 1" else None)
let no_herr = Final ("no host error (the model never stopped)", fun s -> match s.Model.stopped with None -> None | Some m -> Some m)
let c0 (c : ctx) = c.s.Model.cores.(0)
let tick_of (c : ctx) = c.o.Model.mons.(0).Model.tick
let stall_of (c : ctx) = c.o.Model.mons.(0).Model.stall
let retire_of (c : ctx) = c.o.Model.mons.(0).Model.retire
let wb p (c : ctx) = c.b.(0).Model.acc + 256 >= p
let rxlen (x : Model.core) = List.length x.Model.rxf

let state_text (x : Model.core) =
  sp "ISR=%04X CNT=%d BITC=%d OVERRUN=%d RXF=%d" x.Model.isr x.Model.isr_cnt (if x.Model.bitc then 1 else 0)
    (if x.Model.overrun then 1 else 0) (rxlen x)

(* ------------------------------------------------------------------ USB low speed (fset.ml; D+ uio[0] V bit 5, D- uio[1] V bit 6) *)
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
let pid_out = 0xE1
let pid_in = 0x69
let pid_data0 = 0xC3
let pid_ack = 0xD2
let pid_nak = 0x5A
let pid_stall = 0x1E
let pid_ping = 0xB4
let usb_addr = 5
let tok_bits pid addr ep = let f = lsb_bits addr 7 @ lsb_bits ep 4 in lsb_bits pid 8 @ f @ crc5 f
let payload_bits payload = List.concat_map (fun b -> lsb_bits b 8) payload
let data_bits pid payload = let f = payload_bits payload in lsb_bits pid 8 @ f @ crc16 f
let hs_bits pid = lsb_bits pid 8
let rec take n l = if n = 0 then [] else match l with [] -> [] | x :: tl -> x :: take (n - 1) tl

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

let set_line fb s =
  let dp, dm = match s with 'K' -> (true, false) | '0' -> (false, false) | _ -> (false, true) in
  ext_set fb 5 dp;
  ext_set fb 6 dm

(* a line peer from (cycle, state) changes in cycle order; J before the first *)
let changes_peer fb (l : (int * char) list) () =
  let c = cnt fb in
  set_line fb (List.fold_left (fun acc (t, s) -> if c >= t then s else acc) 'J' l)

let ps_of v = Model.pair_state (bit v 5) (bit v 6)

(* ------------------------------------------------------------------ configurations *)
let p_gen = 0x1400  (* generic NCO period: 20 cycles *)
let p_pkt = 0x2155  (* usb_device's NCO period: 33.33 cycles *)
let gen_rx = [ (0x11, 0x0000); (0x13, 0x0004); (0x08, 0x0002) ]  (* every vpin reads ui_in[0]; VP_B = vp1; RX_EN *)

(* usb_device's packet configuration on core 0 (fset.ml pkt_cfg): D+ uio[0] VP_A, D- uio[1] VP_B, DIFF, PKT_MODE,
   TX_EN RX_EN NRZI_EN, NCO 0x002155 / H 0x005FFF, CLKREC_ADV 1, SE0_MIN 22, RX_ACCEPT 0 *)
let pkt_cfg shift = [ (0x11, 0x0065); (0x13, 0x0034); (0x08, 0x0007); (0x00, shift); (0x01, 0x0002) ] @ nco 0x002155 0x005FFF @ [ (0x06, 0x0010); (0x14, 22); (0x0E, 0) ]

let usb_hw = 0x0021  (* chip OSEL_UIO_A: uio[0] <- vp0, uio[1] <- vp1 *)
let first_pkt = 1000
let x_val = 0x5A3C
let y_val = 0x00F0
let rephase_acc p adv = min ((p / 2) + (256 * adv)) (p - 256)

let would fb p = let o = core0 fb in o.Model.run <> Model.Halted && o.Model.acc + 256 >= p

(* in the next cycle with a would-be tick (case 5 of isa 7.3.1 without restart or anchor): apply [f], one row *)
let at_would fb p what f =
  until fb ("a would-be tick for " ^ what) (fun () -> would fb p);
  f fb;
  row fb

let toggle0 fb = ext_set fb 0 (bit fb.ext 0 = 0)
let toggle_jk fb = set_line fb (if bit fb.ext 6 = 1 then 'K' else 'J')
let trig_se (c : ctx) = bit c.v 0 <> bit c.pv 0
let trig_pair (c : ctx) = let st = ps_of c.v in st <= 1 && st <> c.b.(0).Model.last_jk

(* ------------------------------------------------------------------ stimuli *)
type built = { stim : S.t; exps : exp list; x : int; info : string list; spec : (string * (ctx -> bool)) option }
type st = { name : string; group : string; pred : string; src : string; build : unit -> built }

let plain t exps = { stim = t; exps; x = -1; info = []; spec = None }

(* two passes (header): the host's WEVT EV0 in cycle X - d makes [w] (the word after WAIT EV0) retire in X *)
let timed name ~(build : int option -> S.t) ~(event : ctx -> bool) ~word:w =
  let t1 = build None in
  let x = match ctx_first t1 event with Some c -> c.k | None -> gerr "%s: pass 1: the event never happens" name in
  let hit (c : ctx) = c.k = x && retire_of c && c.b.(0).Model.dout = Some w && event c in
  let rec go = function
    | [] -> gerr "%s: no host WEVT in cycles %d..%d makes word 0x%04X retire in cycle %d with the event" name (x - 5) x w x
    | d :: tl -> (
        let t2 = build (Some (x - d)) in
        match ctx_first t2 (fun c -> c.k >= x) with Some c when hit c -> (t2, x, d) | _ -> go tl)
  in
  go [ 2; 1; 3; 0; 4; 5 ]

(* --- packet receive with one firmware action in an exact cycle --- *)
(* TokK (round 5, 2026-11-23, ruling 90; docs/plans/w4-trav/README.md section 7): an OUT token whose EOP is invalid,
   SE0 SE0 then K (one bit time), then idle J: a close by an invalid EOP after a SYNC (isa 6.13.5 L5538) *)
type pkt = Tok | Hs | Spec | Dat of int | Pidc | TokK

let dpay = [ 0x5A; 0xC3 ]

(* [wire] with the EOP's last symbol K instead of J: the first non-SE0 cycle after the qualified SE0 is K (invalid) *)
let wire_k bits = let w = wire bits in String.sub w 0 (String.length w - 1) ^ "K"

let pkt_wire = function
  | Tok -> wire (tok_bits pid_out usb_addr 0)
  | Hs -> wire (hs_bits pid_ack)
  | Spec -> wire (tok_bits pid_ping usb_addr 0)
  | Dat _ -> wire (data_bits pid_data0 dpay)
  | Pidc -> wire (take 4 (lsb_bits pid_out 8))
  | TokK -> wire_k (tok_bits pid_out usb_addr 0)

let pkt_text = function
  | Tok -> "an OUT token"
  | Hs -> "an ACK handshake"
  | Spec -> "a PING special packet"
  | Dat 0 -> "a DATA0 packet (2 bytes) with ACC_L = 0"
  | Dat _ -> "a DATA0 packet (2 bytes) with ACC_L = 1"
  | Pidc -> "a packet closed in phase PID (SYNC, 4 PID bits, EOP)"
  | TokK -> "an OUT token whose EOP is invalid (SE0 SE0 K: pair state K in e)"

let pkt_acc = function Dat a -> a | _ -> 0

(* a packet close in this cycle (isa 6.13.5: EOPQ held, the first non-SE0 cycle, RX_PH <> HUNT before, HUNT after) *)
let close_ev (c : ctx) = c.b.(0).Model.eopq && c.b.(0).Model.rx_ph <> 0 && (c0 c).Model.rx_ph = 0
let rx_closes (c : ctx) = c.b.(0).Model.rx_ph <> 0 && (c0 c).Model.rx_ph = 0

let close_of k (c : ctx) =
  let b = c.b.(0) in
  let kind_ok =
    match k with
    | Pidc -> b.Model.rx_ph = 1
    | Tok -> b.Model.rx_ph = 2 && b.Model.pidreg = pid_out
    | TokK ->
      (* the token's close by an invalid EOP: pair state K in e; after e PKT_EOP 1 and CRC_OK 0 (isa 6.13.5: the
         verdict needs a valid EOP) *)
      let a = c0 c in
      b.Model.rx_ph = 2 && b.Model.pidreg = pid_out && ps_of c.v = 1 && a.Model.pkt_eop && not a.Model.crc_ok
    | Hs -> b.Model.rx_ph = 2 && b.Model.pidreg = pid_ack
    | Spec -> b.Model.rx_ph = 2 && b.Model.pidreg = pid_ping
    | Dat a -> b.Model.rx_ph = 2 && b.Model.pidreg = pid_data0 && b.Model.acc_l = (a = 1)
  in
  close_ev c && kind_ok

let entered (x : Model.core) = ((x.Model.rx_bits lsr 3) * 8) + (x.Model.rx_bits land 7)

(* the engine's token insert of payload bit n (isa 6.13.4: a data sample in PAYLOAD of a token, n < 11) *)
let tokins_ev n (c : ctx) =
  let b = c.b.(0) and a = c0 c in
  b.Model.rx_ph = 2 && a.Model.rx_ph = 2 && b.Model.pidreg land 3 = 1 && (not b.Model.stf_stk)
  && a.Model.rx_bits <> b.Model.rx_bits && entered b = n

(* the engine's PID-completion clear (isa 6.13.3: the 8th PID bit of a token, or of a data packet with ACC_L = 1) *)
let pidclr_ev (c : ctx) =
  let b = c.b.(0) and a = c0 c in
  let cl = a.Model.pidreg land 3 in
  b.Model.rx_ph = 1 && a.Model.rx_ph = 2 && (cl = 1 || (cl = 3 && a.Model.acc_l))

let rx_prog name target = assemble name (sp "        MOV  ISR, X\n        WAIT EV0\n        %s\n        PARK\n" target)

let rx_run ~name ~desc ~shift ~acc ~(p : prog) ~pkts trig =
  let fb = mk [ sp "travset %s: %s" name desc ] in
  fb.sched <- (match trig with Some k -> [ (k, B.wevt ~set:0x01 ~clr:0) ] | None -> []);
  directed fb p (pkt_cfg shift @ [ (0x0E, acc) ]);
  let q = ref [] in
  fb.peers <- [ usb_host fb q ];
  ops fb [ B.wreg 0 0 x_val; B.wreg 0 1 y_val ];
  op fb (start 0);
  if cnt fb >= first_pkt - 50 then gerr "%s: the set-up ends in cycle %d" name (cnt fb);
  let t = ref first_pkt in
  List.iter (fun w -> usb_send q !t w; t := !t + usb_len w + usb_bits_cycles 20) pkts;
  goto fb !t;
  finish fb 300

let coll ~name ~group ~pred ~src ~shift ~pkt ~target ~event ~evtext ~otext ~outcome ~rf9 =
  { name; group; pred; src;
    build =
      (fun () ->
         let p = rx_prog name target in
         let w = word p 2 in
         let desc = sp "%s %s of %s (two passes, host WEVT EV0)" target evtext (pkt_text pkt) in
         let build trig = rx_run ~name ~desc ~shift ~acc:(pkt_acc pkt) ~p ~pkts:[ pkt_wire pkt ] trig in
         let t, x, d = timed name ~build ~event ~word:w in
         let gate =
           At (x, sp "core0 retires %s (0x%04X) %s of %s, with OVERRUN 0 before" target w evtext (pkt_text pkt), fun c ->
               retire_of c && c.b.(0).Model.dout = Some w && event c && not c.b.(0).Model.overrun)
         in
         let info =
           match ctx_first t (fun c -> c.k >= x) with
           | Some c -> [ sp "x=%d host-wevt-cycle=%d before %s after %s" x (x - d) (state_text c.b.(0)) (state_text (c0 c)) ]
           | None -> []
         in
         if rf9 then { stim = t; exps = [ gate ]; x; info; spec = Some (otext, outcome) }
         else { stim = t; exps = [ gate; At (x, otext, outcome) ]; x; info; spec = None }) }

(* isa 2.4 row 3 for a close that does not touch ISR (every close but a data close with ACC_L = 1, isa 6.13.4) *)
let rf9_outcome (c : ctx) =
  let b = c.b.(0) and a = c0 c in
  a.Model.overrun && a.Model.isr = b.Model.isr && a.Model.isr_cnt = b.Model.isr_cnt && a.Model.bitc = b.Model.bitc && rxlen a = rxlen b

let rf9_otext =
  "isa 2.4 row 3 (L784): the close acts alone on ISR as held (this close leaves ISR, ISR_CNT, BITC and the RX FIFO), the firmware write is not performed, OVERRUN <- 1"

(* isa 2.4 row 3 for a data close with ACC_L = 1: ISR, ISR_CNT <- 0 and the status word pushed by the close *)
let row3_outcome (c : ctx) =
  let b = c.b.(0) and a = c0 c in
  a.Model.overrun && a.Model.isr = 0 && a.Model.isr_cnt = 0 && rxlen a = rxlen b + 1

let row3_otext target =
  sp "isa 2.4 row 3 (L784): the close acts alone on ISR as held (ISR, ISR_CNT <- 0, the status word pushed), %s not performed, OVERRUN <- 1" target

let rf9_cases =
  List.concat_map
    (fun (fwn, target) ->
       List.map
         (fun (kn, k) ->
            (* pred 0 since 2026-11-23 (round 4, docs/plans/w4-trav/README.md section 6): model delivery 9 (763ce688, ruling 85)
               performs no firmware MOV ISR / CLR_ISR in any close cycle, so model and RTL agree; at 419519a it was MISMATCH *)
            coll ~name:(sp "trav-rf9-%s-%s" fwn kn) ~group:"1-rf9" ~pred:"0" ~src:"RD-93;isa:L784,L3371-3372" ~shift:0x1C00
              ~pkt:k ~target ~event:(close_of k) ~evtext:"in the close cycle e" ~otext:rf9_otext ~outcome:rf9_outcome ~rf9:true)
         [ ("tok", Tok); ("hs", Hs); ("spec", Spec); ("data0", Dat 0); ("pid", Pidc) ])
    [ ("clr", "CTL  CLR_ISR"); ("mov", "MOV  ISR, Y") ]

(* round 5 (2026-11-23, ruling 90; docs/plans/w4-trav/README.md section 7, prediction before this change): the close by
   an invalid EOP after a SYNC (isa 6.13.5 L5538), which no R-F9 stimulus had (role 丁's INFO: model mutant C06, where
   only a valid EOP blocks the write, was not killed); pred 0 on model delivery 9 *)
let rf9_inv_cases =
  List.map
    (fun (fwn, target) ->
       coll ~name:(sp "trav-rf9-%s-inveop" fwn) ~group:"1-rf9" ~pred:"0" ~src:"RD-93;isa:L784,L5538,L3371-3372" ~shift:0x1C00
         ~pkt:TokK ~target ~event:(close_of TokK) ~evtext:"in the close cycle e (an invalid EOP after a SYNC)" ~otext:rf9_otext
         ~outcome:rf9_outcome ~rf9:true)
    [ ("clr", "CTL  CLR_ISR"); ("mov", "MOV  ISR, Y") ]

let last_word l = match List.rev l with w :: _ -> w | [] -> -1

let coll_cases =
  [ coll ~name:"trav-ctl-clr-data1" ~group:"1-ctl,2-row3" ~pred:"0" ~src:"RD-93;isa:L784" ~shift:0x1C00 ~pkt:(Dat 1)
      ~target:"CTL  CLR_ISR" ~event:(close_of (Dat 1)) ~evtext:"in the close cycle e" ~otext:(row3_otext "CLR_ISR")
      ~outcome:row3_outcome ~rf9:false;
    coll ~name:"trav-ctl-mov-data1" ~group:"1-ctl,2-row3" ~pred:"0" ~src:"RD-93;isa:L784" ~shift:0x1C00 ~pkt:(Dat 1)
      ~target:"MOV  ISR, Y" ~event:(close_of (Dat 1)) ~evtext:"in the close cycle e" ~otext:(row3_otext "MOV ISR, Y (ISR = 0, not Y)")
      ~outcome:row3_outcome ~rf9:false;
    coll ~name:"trav-ctl-inb-tok" ~group:"1-ctl" ~pred:"0" ~src:"RD-93;isa:L783,L5578" ~shift:0x1C00 ~pkt:Tok ~target:"INB  vp3"
      ~event:(close_of Tok) ~evtext:"in the close cycle e"
      ~otext:"isa 2.4 row 2 (L783) does not apply at a token close (no engine insert, clear or push): the INB is performed (ISR_CNT + 1), OVERRUN stays 0"
      ~outcome:(fun c -> (not (c0 c).Model.overrun) && (c0 c).Model.isr_cnt = c.b.(0).Model.isr_cnt + 1)
      ~rf9:false;
    coll ~name:"trav-r1-clr-ins" ~group:"2-row1" ~pred:"0" ~src:"isa:L782" ~shift:0x1C00 ~pkt:Tok ~target:"CTL  CLR_ISR"
      ~event:(tokins_ev 5) ~evtext:"in the cycle of the engine's insert of token payload bit 5"
      ~otext:"isa 2.4 row 1 (L782): the clear first, the engine bit b (RXBIT) inserted into 0: ISR = b, ISR_CNT = 1, OVERRUN 0"
      ~outcome:(fun c -> let a = c0 c in a.Model.isr = a.Model.rxbit && a.Model.isr_cnt = 1 && not a.Model.overrun)
      ~rf9:false;
    coll ~name:"trav-r1-movl-ins" ~group:"2-row1" ~pred:"0" ~src:"isa:L782" ~shift:0x1C00 ~pkt:Tok ~target:"MOV  ISR, Y"
      ~event:(tokins_ev 5) ~evtext:"in the cycle of the engine's insert of token payload bit 5"
      ~otext:"isa 2.4 row 1 (L782), LSB first: ISR = Y with bit 0 replaced by b (RXBIT), ISR_CNT = 1, OVERRUN 0"
      ~outcome:(fun c -> let a = c0 c in a.Model.isr = (y_val land lnot 1) lor a.Model.rxbit && a.Model.isr_cnt = 1 && not a.Model.overrun)
      ~rf9:false;
    coll ~name:"trav-r1-movm-ins" ~group:"2-row1" ~pred:"0" ~src:"isa:L782" ~shift:0x1E00 ~pkt:Tok ~target:"MOV  ISR, Y"
      ~event:(tokins_ev 5) ~evtext:"in the cycle of the engine's insert of token payload bit 5 (ISR_DIR = 1)"
      ~otext:"isa 2.4 row 1 (L782), MSB first: ISR = ((Y << 1) mod 2^16) OR b (RXBIT), ISR_CNT = 1, OVERRUN 0"
      ~outcome:(fun c -> let a = c0 c in a.Model.isr = ((y_val lsl 1) land 0xFFFF) lor a.Model.rxbit && a.Model.isr_cnt = 1 && not a.Model.overrun)
      ~rf9:false;
    coll ~name:"trav-r2-inb-ins" ~group:"2-row2" ~pred:"0" ~src:"isa:L783" ~shift:0x1C00 ~pkt:Tok ~target:"INB  vp3"
      ~event:(tokins_ev 5) ~evtext:"in the cycle of the engine's insert of token payload bit 5"
      ~otext:"isa 2.4 row 2 (L783): the INB is not performed, OVERRUN <- 1, the engine insert applied (ISR_CNT + 1, the new bit = RXBIT)"
      ~outcome:(fun c ->
          let b = c.b.(0) and a = c0 c in
          a.Model.overrun && a.Model.isr_cnt = b.Model.isr_cnt + 1 && bit a.Model.isr b.Model.isr_cnt = a.Model.rxbit)
      ~rf9:false;
    coll ~name:"trav-r2-pushisr-clr" ~group:"2-row2" ~pred:"0" ~src:"isa:L783" ~shift:0x1C00 ~pkt:Tok ~target:"PUSH ISR"
      ~event:pidclr_ev ~evtext:"in the cycle of the engine's PID-completion clear"
      ~otext:"isa 2.4 row 2 (L783): the PUSH ISR is not performed (no RX FIFO word), OVERRUN <- 1, the engine clear applied (ISR = 0, ISR_CNT = 0)"
      ~outcome:(fun c ->
          let b = c.b.(0) and a = c0 c in
          a.Model.overrun && a.Model.isr = 0 && a.Model.isr_cnt = 0 && rxlen a = rxlen b)
      ~rf9:false;
    coll ~name:"trav-r2-push-close" ~group:"2-row2" ~pred:"0" ~src:"isa:L783" ~shift:0x1C00 ~pkt:(Dat 1) ~target:"PUSH Y"
      ~event:(close_of (Dat 1)) ~evtext:"in the close cycle e"
      ~otext:"isa 2.4 row 2 (L783): the PUSH Y is not performed, OVERRUN <- 1, the close's status word pushed (one word, bit 14 = verdict 1, not Y)"
      ~outcome:(fun c ->
          let b = c.b.(0) and a = c0 c in
          a.Model.overrun && rxlen a = rxlen b + 1 && last_word a.Model.rxf land 0x4000 <> 0 && last_word a.Model.rxf <> y_val)
      ~rf9:false;
    coll ~name:"trav-r4-mov-tok" ~group:"2-row4" ~pred:"0" ~src:"isa:L785" ~shift:0x1C00 ~pkt:Tok ~target:"MOV  ISR, Y"
      ~event:pidclr_ev ~evtext:"in the cycle of the engine's PID-completion clear"
      ~otext:"isa 2.4 row 4 (L785): the engine clear acts alone (ISR = 0, not Y; ISR_CNT = 0), the MOV not performed, OVERRUN <- 1"
      ~outcome:(fun c -> let a = c0 c in a.Model.overrun && a.Model.isr = 0 && a.Model.isr_cnt = 0)
      ~rf9:false;
    coll ~name:"trav-r4-clr-data1" ~group:"2-row4" ~pred:"0" ~src:"isa:L785" ~shift:0x1C00 ~pkt:(Dat 1) ~target:"CTL  CLR_ISR"
      ~event:pidclr_ev ~evtext:"in the cycle of the engine's PID-completion clear"
      ~otext:"isa 2.4 row 4 (L785): the engine clear acts alone (ISR = 0, ISR_CNT = 0), CLR_ISR not performed, OVERRUN <- 1"
      ~outcome:(fun c -> let a = c0 c in a.Model.overrun && a.Model.isr = 0 && a.Model.isr_cnt = 0)
      ~rf9:false ]

(* --- W6-C4 (2026-12-01, ruling W6-27; docs/plans/w6-c4/README.md section 4): K7 (INBC, autopush as the firmware push,
   isa 2.4 row 1 with an autopush trigger) and the LEARN rows 7 and Q73. Line numbers here are those of isa s13-w5a
   (2.4 table: row 1 L785, row 2 L786, row 7 L791, Q73 L793); the cases above cite s13-w4a (3 lines lower). *)
let k7_cases =
  [ coll ~name:"trav-k7-r2-inbc-ins" ~group:"2-row2" ~pred:"0" ~src:"K7;isa-w5a:L786" ~shift:0x1C00 ~pkt:Tok ~target:"INBC ALWAYS"
      ~event:(tokins_ev 5) ~evtext:"in the cycle of the engine's insert of token payload bit 5"
      ~otext:"isa 2.4 row 2 (s13-w5a L786): the INBC is not performed, OVERRUN <- 1, the engine insert applied (ISR_CNT + 1, the new bit = RXBIT)"
      ~outcome:(fun c ->
          let b = c.b.(0) and a = c0 c in
          a.Model.overrun && a.Model.isr_cnt = b.Model.isr_cnt + 1 && bit a.Model.isr b.Model.isr_cnt = a.Model.rxbit)
      ~rf9:false;
    coll ~name:"trav-k7-r2-ap-pidclr" ~group:"2-row2" ~pred:"0" ~src:"K7;isa-w5a:L786,L756-L768" ~shift:0x1C10 ~pkt:Tok ~target:"INB  vp3"
      ~event:pidclr_ev ~evtext:"in the cycle of the engine's PID-completion clear (ISR_THR 1, AUTOPUSH 1: the INB would trigger autopush)"
      ~otext:"isa 2.4 row 2 (s13-w5a L786): the INB and its autopush are not performed (no RX FIFO word), OVERRUN <- 1, the engine clear applied (ISR = 0, ISR_CNT = 0, BITC = 0)"
      ~outcome:(fun c ->
          let b = c.b.(0) and a = c0 c in
          a.Model.overrun && a.Model.isr = 0 && a.Model.isr_cnt = 0 && (not a.Model.bitc) && rxlen a = rxlen b)
      ~rf9:false;
    coll ~name:"trav-k7-r1-clr-bitc" ~group:"2-row1" ~pred:"0" ~src:"K7;isa-w5a:L785,L756-L768" ~shift:0x1410 ~pkt:Tok ~target:"CTL  CLR_ISR"
      ~event:(tokins_ev 5) ~evtext:"in the cycle of the engine's insert of token payload bit 5 (ISR_THR 1, AUTOPUSH 0)"
      ~otext:"isa 2.4 row 1 (s13-w5a L785): the clear first, the engine bit b (RXBIT) the first bit, and it triggers: ISR = b, ISR_CNT = 1, BITC = 1, OVERRUN 0"
      ~outcome:(fun c -> let a = c0 c in a.Model.isr = a.Model.rxbit && a.Model.isr_cnt = 1 && a.Model.bitc && not a.Model.overrun)
      ~rf9:false;
    coll ~name:"trav-k7-r1-mov-ap" ~group:"2-row1" ~pred:"0" ~src:"K7;isa-w5a:L785,L756-L768" ~shift:0x1C10 ~pkt:Tok ~target:"MOV  ISR, Y"
      ~event:(tokins_ev 5) ~evtext:"in the cycle of the engine's insert of token payload bit 5 (ISR_THR 1, AUTOPUSH 1)"
      ~otext:"isa 2.4 row 1 (s13-w5a L785) with autopush: the MOV first, the engine bit b (RXBIT) the first bit, it triggers autopush: one more RX word = b, ISR = ISR_CNT = 0, BITC = 1, OVERRUN 0"
      ~outcome:(fun c ->
          let b = c.b.(0) and a = c0 c in
          rxlen a = rxlen b + 1 && last_word a.Model.rxf = a.Model.rxbit && a.Model.isr = 0 && a.Model.isr_cnt = 0 && a.Model.bitc
          && not a.Model.overrun)
      ~rf9:false ]

(* the LEARN variant: core0 in SHADOW with CHECK = vp2 and LEARN = 1 (SHADOW_A 0x14), E = L = 0 (SHADOW_EL 0); vp2 reads
   ui_in[0] (INSEL 0x0065), held 0 by the bench, so the learned level is 0 *)
let rx_run_lrn ~name ~desc ~shift ~(p : prog) ~pkts trig =
  let fb = mk [ sp "travset %s: %s" name desc ] in
  fb.sched <- (match trig with Some k -> [ (k, B.wevt ~set:0x01 ~clr:0) ] | None -> []);
  directed fb p (pkt_cfg shift @ [ (0x0E, 0); (0x19, 0x0000); (0x18, 0x14) ]);
  let q = ref [] in
  fb.peers <- [ usb_host fb q ];
  ops fb [ B.wreg 0 0 x_val; B.wreg 0 1 y_val; B.ctrl 0 6 ];
  op fb (start 0);
  if cnt fb >= first_pkt - 50 then gerr "%s: the set-up ends in cycle %d" name (cnt fb);
  let t = ref first_pkt in
  List.iter (fun w -> usb_send q !t w; t := !t + usb_len w + usb_bits_cycles 20) pkts;
  goto fb !t;
  finish fb 300

(* two passes as [timed], with the word retiring [off] cycles before the event cycle X *)
let timed_off name ~off ~(build : int option -> S.t) ~(event : ctx -> bool) ~word:w =
  let t1 = build None in
  let x = match ctx_first t1 event with Some c -> c.k | None -> gerr "%s: pass 1: the event never happens" name in
  let rec go = function
    | [] -> gerr "%s: no host WEVT makes word 0x%04X retire in cycle %d with the event in cycle %d" name w (x - off) x
    | d :: tl -> (
        let t2 = build (Some (x - off - d)) in
        match (ctx_first t2 (fun c -> c.k >= x - off), ctx_first t2 (fun c -> c.k >= x)) with
        | Some c, Some ce when c.k = x - off && retire_of c && c.b.(0).Model.dout = Some w && ce.k = x && event ce -> (t2, x, d)
        | _ -> go tl)
  in
  go [ 2; 1; 3; 0; 4; 5 ]

let coll_lrn ~name ~src ~target ~event ~evtext ~otext ~outcome =
  { name; group = "3-lrn"; pred = "0"; src;
    build =
      (fun () ->
         let p = assemble name (sp "        MOV  ISR, X\n        WAIT EV0\n        OUTB vp2\n        NOP\n        NOP\n        %s\n        PARK\n" target) in
         let w = word p 2 and wt = word p 5 in
         let desc =
           sp "core0 in SHADOW (CHECK vp2, LEARN 1, E = L = 0): a learn OUTB vp2 three cycles before %s of an OUT token, so that its learn slot samples there, and %s in that cycle (two passes, host WEVT EV0)"
             evtext target
         in
         let build trig = rx_run_lrn ~name ~desc ~shift:0x1C00 ~p ~pkts:[ pkt_wire Tok ] trig in
         let t, x, d = timed_off name ~off:3 ~build ~event ~word:w in
         let gate =
           At (x - 3, sp "core0 retires OUTB vp2 (0x%04X), a learn OUTB: SHD.2.K = LRN after it; OVERRUN 0 before" w, fun c ->
               retire_of c && c.b.(0).Model.dout = Some w && (c0 c).Model.shd.(2).Model.pk = 5 && not c.b.(0).Model.overrun)
         in
         let sample =
           At (x, sp "the learn slot on vp2 samples in this cycle (K = LRN with A = W1 = 3 before, NONE after) while core0 retires %s (0x%04X) %s" target wt evtext,
               fun c ->
                 let b = c.b.(0) and a = c0 c in
                 retire_of c && b.Model.dout = Some wt && event c && b.Model.shd.(2).Model.pk = 5 && b.Model.shd.(2).Model.pa = 3
                 && a.Model.shd.(2).Model.pk = 0 && not b.Model.overrun)
         in
         let info =
           match ctx_first t (fun c -> c.k >= x) with
           | Some c -> [ sp "x=%d learn-outb-cycle=%d host-wevt-cycle=%d before %s after %s" x (x - 3) (x - 3 - d) (state_text c.b.(0)) (state_text (c0 c)) ]
           | None -> []
         in
         { stim = t; exps = [ gate; sample; At (x, otext, outcome) ]; x; info; spec = None }) }

let lrn_cases =
  [ coll_lrn ~name:"trav-lrn-r7-ins" ~src:"isa-w5a:L791,L7645-L7647" ~target:"LDI  Y, #7" ~event:(tokins_ev 5)
      ~evtext:"the engine's insert of token payload bit 5"
      ~otext:"isa 2.4 row 7 (s13-w5a L791): the engine insert applied (ISR_CNT + 1, the new bit = RXBIT), the learned bit dropped, OVERRUN <- 1"
      ~outcome:(fun c ->
          let b = c.b.(0) and a = c0 c in
          a.Model.overrun && a.Model.isr_cnt = b.Model.isr_cnt + 1 && bit a.Model.isr b.Model.isr_cnt = a.Model.rxbit);
    coll_lrn ~name:"trav-lrn-q73-clr" ~src:"Q73;isa-w5a:L793,L7647-L7648" ~target:"CTL  CLR_ISR" ~event:(close_of Tok)
      ~evtext:"the close cycle e"
      ~otext:"isa 2.4 Q73 row (s13-w5a L793): the token close does not write ISR; CLR_ISR not performed, OVERRUN <- 1, the learned bit (0) inserted into ISR as held (ISR_CNT + 1), no RX word"
      ~outcome:(fun c ->
          let b = c.b.(0) and a = c0 c in
          a.Model.overrun && a.Model.isr_cnt = b.Model.isr_cnt + 1 && bit a.Model.isr b.Model.isr_cnt = 0
          && a.Model.isr land ((1 lsl b.Model.isr_cnt) - 1) = b.Model.isr land ((1 lsl b.Model.isr_cnt) - 1) && rxlen a = rxlen b) ]

(* isa L791: a stalled instruction acts on nothing *)
let r2_stall () =
  let p = assemble "r2stall" "        LDI  X, #8\nf:      PUSH Y\n        DJNZ X, f\n        PUSH Y\n        PARK\n" in
  let w_push = word p 1 in
  let fb =
    mk [ "travset trav-r2-stall: isa 2.4 (L791), PUSH Y stalled on a full RX FIFO (NOSTALL 0) while the engine inserts an OUT token's 11 bits" ]
  in
  directed fb p (pkt_cfg 0x0000);
  let q = ref [] in
  fb.peers <- [ usb_host fb q ];
  op fb (B.wreg 0 1 y_val);
  op fb (start 0);
  let w = pkt_wire Tok in
  usb_send q first_pkt w;
  goto fb (first_pkt + usb_len w);
  let t = finish fb 300 in
  plain t
    [ Rises ("core0 PUSH Y stalls (RX FIFO 8 words, NOSTALL 0) in a cycle with an engine token insert: the insert alone (ISR_CNT + 1), OVERRUN stays 0", 11, fun c ->
          let b = c.b.(0) and a = c0 c in
          stall_of c && b.Model.dout = Some w_push && rxlen b = 8 && b.Model.rx_ph = 2 && b.Model.pidreg = pid_out
          && a.Model.rx_bits <> b.Model.rx_bits && a.Model.isr_cnt = b.Model.isr_cnt + 1 && not a.Model.overrun);
      Final ("core0 OVERRUN 0 and 8 RX FIFO words", fun s ->
          let x = s.Model.cores.(0) in
          if (not x.Model.overrun) && rxlen x = 8 then None else Some (state_text x)) ]

(* --- C3 rule (a) (isa 6.11, S59) --- *)
let c3_src = "        WAIT EV0, TR\nl:      WAIT TICK\n        CTL  CRC_INIT\n        INB  vp1\n        JMP  l\n"

let c3_rx name ~pkt () =
  let p = assemble name c3_src in
  let w_ev = word p 0 and w_tick = word p 1 in
  let per, adv, trig, tog, cfg, gap =
    if pkt then (p_pkt, 1, trig_pair, toggle_jk, pkt_cfg 0x1C00 @ [ (0x01, 0x0010) ], 150)
    else (p_gen, 0, trig_se, toggle0, gen_rx @ [ (0x01, 0x0010) ] @ nco p_gen 0x0A00 @ [ (0x06, 0x0001) ], 70)
  in
  let fb =
    mk
      [ sp "travset %s: C3 rule (a) (S59), %s: re-phases in would-be tick cycles during WAIT EV0, TR (T_SRC = 1, TICKP = 1) and while WAIT TICK waits with a CRC_INIT request pending (TICKP = 0)"
          name (if pkt then "packet-mode receive (re-phase forced on)" else "generic receive with CLKREC_EN = 1") ]
  in
  directed fb p cfg;
  if pkt then set_line fb 'J';
  op fb (tr_ 0 300);
  op fb (start 0);
  idle fb 100;
  for _ = 1 to 4 do at_would fb per name tog; idle fb gap done;
  op fb (B.wevt ~set:0x01 ~clr:0);
  idle fb 60;
  for _ = 1 to 4 do at_would fb per name tog; idle fb gap done;
  let t = finish fb 100 in
  let ra = rephase_acc per adv in
  { (plain t
       [ Rises (sp "a would-be tick of core0 with a trigger while WAIT EV0, TR waits (T_SRC = 1, TICKP = 1): tick suppressed, T and TICKP unchanged, ACC = %d" ra, 4, fun c ->
             let b = c.b.(0) and a = c0 c in
             wb per c && trig c && b.Model.dout = Some w_ev && stall_of c && b.Model.tickp && (not (tick_of c))
             && a.Model.t = b.Model.t && a.Model.tickp && a.Model.acc = ra);
         Ever ("a delivered tick while WAIT EV0, TR waits decrements T", fun c ->
             c.b.(0).Model.dout = Some w_ev && stall_of c && c.o.Model.mons.(0).Model.tick_d && (c0 c).Model.t = c.b.(0).Model.t - 1);
         Rises (sp "a would-be tick of core0 with a trigger while WAIT TICK waits (TICKP = 0, a CRC_INIT request pending): tick suppressed, TICKP stays 0, the request not applied, ACC = %d" ra, 4, fun c ->
             let b = c.b.(0) and a = c0 c in
             wb per c && trig c && b.Model.dout = Some w_tick && stall_of c && (not b.Model.tickp) && b.Model.rq_crc_init
             && (not (tick_of c)) && (not a.Model.tickp) && a.Model.rq_crc_init && a.Model.acc = ra);
         Ever ("WAIT TICK retires", fun c -> retire_of c && c.b.(0).Model.dout = Some w_tick) ])
    with info = [ sp "p=%d re-phase ACC=%d" per ra ] }

(* a would-be tick in the close cycle e: [want] is the last J/K symbol before the EOP ('J': no trigger at e, the tick
   is engine-owned; 'K': e is a trigger, the re-phase suppresses the tick); the SE0 length is searched *)
let c3_eop name want () =
  let cands =
    [ wire (hs_bits pid_ack); wire (hs_bits pid_nak); wire (hs_bits pid_stall) ]
    @ List.concat_map (fun a -> [ wire (tok_bits pid_out a 0); wire (tok_bits pid_in a 0) ]) (List.init 128 (fun i -> i))
  in
  let w =
    match List.find_opt (fun w -> w.[String.length w - 4] = want) cands with
    | Some w -> w
    | None -> gerr "%s: no candidate packet ends with %c" name want
  in
  let body = String.sub w 0 (String.length w - 3) in
  let p = assemble name "l:      WAIT TICK\n        JMP  l\n" in
  let build l =
    let fb =
      mk [ sp "travset %s: a would-be tick in the close cycle e, last J/K %c before an SE0 of %d cycles (packet %s)" name want l body ]
    in
    directed fb p (pkt_cfg 0x1C00);
    let se = first_pkt + usb_bits_cycles (String.length body) in
    let ch = List.init (String.length body) (fun i -> (first_pkt + usb_bits_cycles i, body.[i])) @ [ (se, '0'); (se + l, 'J') ] in
    fb.peers <- [ changes_peer fb ch ];
    op fb (start 0);
    goto fb (se + l);
    finish fb 400
  in
  let ok (c : ctx) = close_ev c && wb p_pkt c in
  let rec go l =
    if l > 140 then gerr "%s: no SE0 length 40..140 puts a would-be tick in the close cycle" name
    else
      let t = build l in
      match ctx_first t close_ev with Some c when ok c -> (t, c.k, l) | _ -> go (l + 1)
  in
  let t, e, l = go 40 in
  let ra = rephase_acc p_pkt 1 in
  let gate =
    if want = 'J' then
      At (e, "the close cycle e has a would-be tick and no trigger (LAST_JK = J, J at e): the tick is engine-owned (tick 1, delivered 0), no sample (NRZI_ST unchanged)", fun c ->
          close_ev c && wb p_pkt c && c.b.(0).Model.last_jk = 0 && ps_of c.v = 0 && tick_of c
          && (not c.o.Model.mons.(0).Model.tick_d) && (c0 c).Model.nrzi_st = c.b.(0).Model.nrzi_st)
    else
      At (e, sp "the close cycle e has a would-be tick and a trigger (LAST_JK = K, J at e): the re-phase suppresses the tick, ACC = %d" ra, fun c ->
          close_ev c && wb p_pkt c && c.b.(0).Model.last_jk = 1 && ps_of c.v = 0 && (not (tick_of c)) && (c0 c).Model.acc = ra)
  in
  { stim = t; exps = [ gate; Ever ("core0 PKT_EOP set", fun c -> (c0 c).Model.pkt_eop) ]; x = e;
    info = [ sp "e=%d se0-cycles=%d packet=%s" e l body ]; spec = None }

let hs_src pid =
  sp "        LDI  OSR, #0x%X\n        CTL  PKT_TX_START\n        LDI  X, #8\nhs:     OUTB vp0\n        WAIT TICK\n        DJNZ X, hs\n        CTL  PKT_TX_END\n        WAIT TICK\n        PARK\n" pid

let c3_start () =
  let p = assemble "c3start" (hs_src pid_ack) in
  let fb = mk [ "travset trav-c3-start: PKT_TX_START applied at an unsuppressed tick in a cycle whose pair input changes J -> K (isa 6.11 When active, 6.13.7)" ] in
  directed fb p (pkt_cfg 0x1000);
  op fb (B.wcfg 3 0x03 usb_hw);
  set_line fb 'J';
  op fb (start 0);
  until fb "the PKT_TX_START request at a would-be tick" (fun () ->
      let o = core0 fb in
      o.Model.rq_pkt_start && o.Model.tx_ph = 0 && would fb p_pkt);
  set_line fb 'K';
  row fb;
  idle fb 200;
  set_line fb 'J';
  let t = finish fb 1500 in
  plain t
    [ Ever ("PKT_TX_START applied (s0) at a would-be tick in a cycle whose pair input changes J -> K (LAST_JK = J): receive masked, no re-phase, tick kept, TX_PH = SYNC, ACC = ACC + 256 - p", fun c ->
          let b = c.b.(0) and a = c0 c in
          b.Model.rq_pkt_start && b.Model.tx_ph = 0 && wb p_pkt c && ps_of c.pv = 0 && ps_of c.v = 1 && b.Model.last_jk = 0
          && tick_of c && a.Model.tx_ph = 1 && a.Model.acc = b.Model.acc + 256 - p_pkt);
      Ever ("core0 TX_PH back to IDLE after RELEASE", fun c -> c.b.(0).Model.tx_ph = 6 && (c0 c).Model.tx_ph = 0) ]

let is_cfg_op u a (c : ctx) = match c.op with Some o -> o.Model.typ = 1 && o.Model.addr = (u lsl 8) lor a | None -> false

let c3_restart () =
  let p = assemble "c3restart" "        PARK\n" in
  let fb = mk [ "travset trav-c3-restart: a host NCO_PER_L write (restart) and a generic trigger in a would-be tick cycle (isa 6.11 priority)" ] in
  directed fb p (gen_rx @ nco p_gen 0x0A00 @ [ (0x06, 0x0001) ]);
  op fb (start 0);
  idle fb 100;
  for _ = 1 to 3 do
    until fb "a would-be tick" (fun () -> would fb p_gen);
    toggle0 fb;
    op fb (B.wcfg 0 0x02 p_gen);
    idle fb 70
  done;
  let t = finish fb 100 in
  plain t
    [ Rises ("a host NCO_PER_L write and a trigger in a would-be tick cycle with TICKP = 1: the restart wins, ACC = 0, TICKP = 0, no tick", 3, fun c ->
          let b = c.b.(0) and a = c0 c in
          is_cfg_op 0 0x02 c && wb p_gen c && trig_se c && b.Model.tickp && (not (tick_of c)) && a.Model.acc = 0 && not a.Model.tickp) ]

let c3_anchor () =
  let p = assemble "c3anchor" "l:      WAIT EDGE vp1, RISE, ANC\n        JMP  l\n" in
  let w_edge = word p 0 in
  let h = 0x0400 in
  let fb = mk [ "travset trav-c3-anchor: WAIT EDGE vp1, RISE, ANC on the rising edge that is also a generic trigger, in a would-be tick cycle (isa 6.11 priority)" ] in
  directed fb p (gen_rx @ nco p_gen h @ [ (0x06, 0x0001) ]);
  op fb (start 0);
  idle fb 100;
  for _ = 1 to 3 do
    at_would fb p_gen "the rising edge" (fun fb -> ext_set fb 0 true);
    idle fb 50;
    ext_set fb 0 false;
    idle fb 60
  done;
  let t = finish fb 100 in
  let want = p_gen - h in
  plain t
    [ Rises (sp "WAIT EDGE vp1, RISE, ANC retires in a would-be tick cycle whose edge is a trigger, TICKP = 1: the anchor wins, ACC = p - H = %d, TICKP = 0, no tick" want, 3, fun c ->
          let b = c.b.(0) and a = c0 c in
          retire_of c && b.Model.dout = Some w_edge && wb p_gen c && bit c.v 0 = 1 && bit c.pv 0 = 0 && b.Model.tickp
          && (not (tick_of c)) && a.Model.acc = want && not a.Model.tickp) ]

(* --- LISTEN (F-PASSIVE (a), isa L963, 2.15.4) --- *)
let c4_listen () =
  let p = assemble "listen" "        SETX vp0=1, vp1=1, vp2=1, vp3=1\n        FAIL #1\n        PARK\n" in
  let fb = mk [ "travset trav-listen: LISTEN gating (F-PASSIVE (a)): core0 vp0-vp3 drive uio[3:0] and uo_out[2:0], ATTN on uio[4] and uo_out[3]; V[4] = 1 with LISTEN_EN 1, 0, 1" ] in
  directed fb p [];
  ops fb [ B.wcfg 3 0x03 0x4321; B.wcfg 3 0x04 0x000D; B.wcfg 3 0x00 0x0C41; B.wcfg 3 0x01 0x000D ];
  op fb (start 0);
  idle fb 50;
  ext_set fb 4 true;
  idle fb 40;
  ext_set fb 4 false;
  idle fb 40;
  op fb (B.wcfg 3 0x05 0);
  ext_set fb 4 true;
  idle fb 40;
  op fb (B.wcfg 3 0x05 1);
  idle fb 40;
  ext_set fb 4 false;
  let t = finish fb 40 in
  plain t
    [ Rises ("LISTEN active (LISTEN_EN = 1, V[4] = 1): every uio_oe 0, uo_out[2:0] = 0, uo_out[3] (ATTN, an instrument) = 1", 2, fun c ->
          bit c.v 4 = 1 && c.o.Model.uio_oe = 0 && c.o.Model.uo_out land 0x7 = 0 && bit c.o.Model.uo_out 3 = 1);
      Ever ("V[4] = 1 with LISTEN_EN = 0: uio_oe[4:0] = 1, uio_out[3:0] = 1, uo_out[3:0] = 1 (no gating)", fun c ->
          bit c.v 4 = 1 && c.o.Model.uio_oe land 0x1F = 0x1F && c.o.Model.uio_out land 0xF = 0xF && c.o.Model.uo_out land 0xF = 0xF);
      Rises ("LISTEN not active (V[4] = 0): uio_oe[4:0] = 1, uo_out[3:0] = 1", 2, fun c ->
          bit c.v 4 = 0 && c.o.Model.uio_oe land 0x1F = 0x1F && c.o.Model.uo_out land 0xF = 0xF);
      Final ("ATTN set (the divergence latch holds the FAIL)", fun s -> if s.Model.latch.Model.kind <> 0 then None else Some "latch empty") ]

(* --- a stray OUTB discarded at an IDLE-phase tick (isa 6.12.5) --- *)
let c5_stray () =
  let src =
    "        LDI  OSR, #0x55\n        WAIT TICK\n        OUTB vp0\n        WAIT TICK\n        WAIT TICK\n        LDI  OSR, #0x2A\n        OUTB vp0\n        WAIT TICK\n        WAIT TICK\n        PARK\n"
  in
  let p = assemble "stray" src in
  let fb = mk [ "travset trav-stray: two stray OUTBs (TXHOLD valid, TX_PH = IDLE) in packet mode, discarded at the next tick (isa 6.12.5)" ] in
  directed fb p (pkt_cfg 0x1000);
  op fb (B.wcfg 3 0x03 usb_hw);
  set_line fb 'J';
  op fb (start 0);
  let t = finish fb 600 in
  plain t
    [ Rises ("a tick of core0 in packet mode with TX_PH = IDLE and TXHOLD valid: TXHOLD discarded, TX_PH stays IDLE, OE unchanged", 2, fun c ->
          let b = c.b.(0) and a = c0 c in
          tick_of c && b.Model.txhold.Model.tv && b.Model.tx_ph = 0 && (not a.Model.txhold.Model.tv) && a.Model.tx_ph = 0
          && a.Model.oe = b.Model.oe) ]

(* --- CLKREC_ADV 2-15 (isa 6.11) --- *)
let c6_adv () =
  let p = assemble "adv" "l:      WAIT TICK\n        INB  vp1\n        JMP  l\n" in
  let fb = mk [ "travset trav-adv: CLKREC_ADV 2-15, generic receive with CLKREC_EN = 1, p = 0x1400: one trigger per value (9-15 clamped to p - 256)" ] in
  directed fb p (gen_rx @ nco p_gen 0x0A00 @ [ (0x06, 0x0001) ]);
  op fb (start 0);
  idle fb 60;
  for a = 2 to 15 do
    op fb (B.wcfg 0 0x06 ((a lsl 4) lor 1));
    idle fb 25;
    toggle0 fb;
    idle fb 30
  done;
  let t = finish fb 100 in
  plain t
    (List.init 14 (fun i ->
         let a = i + 2 in
         let want = rephase_acc p_gen a in
         Ever (sp "CLKREC_ADV = %d: a trigger sets ACC to min(p/2 + 256 * %d, p - 256) = %d" a a want, fun c ->
             (c.b.(0).Model.cfg.(6) lsr 4) land 0xF = a && trig_se c && (c0 c).Model.acc = want)))

(* --- RX_EN written mid-packet (isa 6.13.2: the monitor is off while RX_EN = 0; RX_PH keeps its value) --- *)
let rx_en_c (x : Model.core) = (x.Model.cfg.(8) lsr 1) land 1 = 1

let c7_rxen () =
  let p = assemble "rxen" "l:      WAIT TICK\n        JMP  l\n" in
  let fb = mk [ "travset trav-rxen: RX_EN 0 for 3 bits mid-payload of a DATA0, and from inside a DATA0 across its EOP (close missed), then an OUT token" ] in
  directed fb p (pkt_cfg 0x1C00 @ [ (0x0E, 1) ]);
  let q = ref [] in
  fb.peers <- [ usb_host fb q ];
  op fb (start 0);
  let tk = wire (tok_bits pid_out usb_addr 0) and d = wire (data_bits pid_data0 [ 0x01; 0x23; 0xFF; 0xFF; 0x80; 0x7F; 0x00; 0xFE ]) in
  let send at =
    usb_send q at tk;
    let t2 = at + usb_bits_cycles (String.length tk - 1 + 2) in
    usb_send q t2 d;
    (t2, t2 + usb_len d)
  in
  let d1, e1 = send first_pkt in
  let _d2, e2 = send (e1 + usb_bits_cycles 40) in
  let t3 = e2 + usb_bits_cycles 40 in
  usb_send q t3 tk;
  goto fb (d1 + usb_bits_cycles 30);
  op fb (B.wcfg 0 0x08 0x0005);
  idle fb (usb_bits_cycles 3);
  op fb (B.wcfg 0 0x08 0x0007);
  goto fb (e2 - usb_bits_cycles 6);
  op fb (B.wcfg 0 0x08 0x0005);
  goto fb (e2 + usb_bits_cycles 10);
  op fb (B.wcfg 0 0x08 0x0007);
  goto fb (t3 + usb_len tk);
  let t = finish fb 300 in
  plain t
    [ Ever ("RX_EN = 0 while RX_PH = PAYLOAD: RX_PH kept", fun c ->
          (not (rx_en_c c.b.(0))) && c.b.(0).Model.rx_ph = 2 && (c0 c).Model.rx_ph = 2);
      Ever ("an SE0 on the pair while RX_EN = 0 and RX_PH <> HUNT: SE0_CNT 0, EOPQ 0 (the monitor is off)", fun c ->
          (not (rx_en_c c.b.(0))) && ps_of c.v = 2 && c.b.(0).Model.rx_ph <> 0 && (c0 c).Model.se0_cnt = 0 && not (c0 c).Model.eopq);
      Rises ("RX_EN set again while RX_PH <> HUNT", 2, fun c ->
          (not (rx_en_c c.b.(0))) && rx_en_c (c0 c) && (c0 c).Model.rx_ph <> 0);
      Rises ("a packet close of core0", 3, rx_closes) ]

(* --- the J, K and SE0 anchors (WAIT J|K|SE0 with a = 1) --- *)
let c8_anchors () =
  let src = "        WAIT K, ANC\n        WAIT J, ANC\n        WAIT SE0, ANC\n        WAIT J, ANC\nl:      WAIT TICK\n        JMP  l\n" in
  let p = assemble "anchors" src in
  let h = 0x0800 in
  let fb = mk [ "travset trav-anc-jkse0: WAIT K, ANC; WAIT J, ANC; WAIT SE0, ANC; WAIT J, ANC in would-be tick cycles, packet-mode receive (K and J are also triggers)" ] in
  directed fb p (pkt_cfg 0x1C00 @ [ (0x04, h); (0x05, 0) ]);
  set_line fb 'J';
  op fb (start 0);
  idle fb 100;
  List.iter (fun s -> at_would fb p_pkt (sp "line %c" s) (fun fb -> set_line fb s); idle fb 150) [ 'K'; 'J'; '0'; 'J' ];
  let t = finish fb 100 in
  let want = p_pkt - h in
  let anc i nm extra_txt extra =
    let w = word p i in
    Ever (sp "WAIT %s, ANC retires in a would-be tick cycle%s: ACC = p - H = %d, TICKP = 0, no tick" nm extra_txt want, fun c ->
        let b = c.b.(0) and a = c0 c in
        retire_of c && b.Model.dout = Some w && wb p_pkt c && (not (tick_of c)) && a.Model.acc = want && (not a.Model.tickp) && extra c)
  in
  plain t
    [ anc 0 "K" " (J -> K, a trigger; TICKP = 1 before)" (fun c -> trig_pair c && ps_of c.v = 1 && c.b.(0).Model.tickp);
      anc 1 "J" " (K -> J, a trigger; TICKP = 1 before)" (fun c -> trig_pair c && ps_of c.v = 0 && c.b.(0).Model.tickp);
      anc 2 "SE0" " (J -> SE0; TICKP = 1 before)" (fun c -> ps_of c.v = 2 && c.b.(0).Model.tickp);
      anc 3 "J" " (SE0 -> J after a qualified SE0, LAST_JK = J: no trigger)" (fun c -> ps_of c.v = 0 && c.b.(0).Model.last_jk = 0) ]

let all () =
  rf9_cases @ rf9_inv_cases @ coll_cases
  @ [ { name = "trav-r2-stall"; group = "2-stall"; pred = "0"; src = "isa:L791"; build = r2_stall };
      { name = "trav-c3-gen"; group = "3-c3a"; pred = "0"; src = "S59;isa:6.11,7.3.4"; build = c3_rx "trav-c3-gen" ~pkt:false };
      { name = "trav-c3-pkt"; group = "3-c3a"; pred = "0"; src = "S59;isa:6.11,7.3.4"; build = c3_rx "trav-c3-pkt" ~pkt:true };
      { name = "trav-c3-eop-j"; group = "3-c3a"; pred = "0"; src = "S59;isa:6.11,6.13.2"; build = c3_eop "trav-c3-eop-j" 'J' };
      { name = "trav-c3-eop-k"; group = "3-c3a"; pred = "0"; src = "S59;isa:6.11,6.13.2"; build = c3_eop "trav-c3-eop-k" 'K' };
      { name = "trav-c3-start"; group = "3-c3a"; pred = "0"; src = "S59;isa:6.11,6.13.7"; build = c3_start };
      { name = "trav-c3-restart"; group = "3-c3a"; pred = "0"; src = "isa:6.11,7.5.8"; build = c3_restart };
      { name = "trav-c3-anchor"; group = "3-c3a"; pred = "0"; src = "isa:6.11,7.5.8"; build = c3_anchor };
      { name = "trav-listen"; group = "4-listen"; pred = "0"; src = "F-PASSIVE(a);isa:L963,L1299-1304"; build = c4_listen };
      { name = "trav-stray"; group = "5-stray"; pred = "0"; src = "isa:6.12.5"; build = c5_stray };
      { name = "trav-adv"; group = "6-adv"; pred = "0"; src = "isa:6.11"; build = c6_adv };
      { name = "trav-rxen"; group = "7-rxen"; pred = "0"; src = "isa:6.13.2,2.15.3"; build = c7_rxen };
      { name = "trav-anc-jkse0"; group = "8-anchor"; pred = "0"; src = "isa:6.11"; build = c8_anchors } ]
  @ k7_cases @ lrn_cases

(* the generator's own checks of its encoders (fset.ml) *)
let selfcheck () =
  let c5 = crc5 (List.init 11 (fun _ -> 0)) in
  if c5 <> [ 0; 1; 0; 0; 0 ] then gerr "CRC5 of addr 0 ep 0 is %s, want 0 1 0 0 0" (String.concat " " (List.map string_of_int c5));
  if crc16 [] <> List.init 16 (fun _ -> 0) then gerr "CRC16 of no data is not 0";
  if wire (hs_bits pid_ack) <> "KJKJKJKKJJKJJKKK00J" then gerr "the ACK handshake on the wire is %s" (wire (hs_bits pid_ack))

let built (x : st) = let bt = x.build () in { bt with exps = bt.exps @ [ no_rej; no_herr ] }

let cmd_gen dir =
  selfcheck ();
  let xs = all () in
  let nfail = ref 0 in
  let buf = Buffer.create 4096 in
  List.iter
    (fun (x : st) ->
       match built x with
       | exception Gen m -> incr nfail; print_endline (sp "TRAVSET CHECK %s ERROR %s" x.name m)
       | exception e -> incr nfail; print_endline (sp "TRAVSET CHECK %s ERROR %s" x.name (Printexc.to_string e))
       | bt ->
         let path = Filename.concat dir (x.name ^ ".stim") in
         S.write path bt.stim;
         let t' = S.read path in
         let fails, n = check t' bt.exps in
         Out_channel.with_open_bin (Filename.concat dir (x.name ^ ".exp")) (fun oc ->
             List.iter (fun e -> Out_channel.output_string oc ("EXPECT " ^ exp_text e ^ "\n")) bt.exps);
         let rows = Array.length t'.S.rows in
         let lastc = rows - 4 in
         let md5 = Digest.to_hex (Digest.file path) in
         (match fails with
          | [] -> print_endline (sp "TRAVSET CHECK %s OK %d expectations rows=%d md5=%s x=%d" x.name n rows md5 bt.x)
          | _ -> incr nfail; print_endline (sp "TRAVSET CHECK %s FAIL %d of %d: %s" x.name (List.length fails) n (String.concat "; " fails)));
         List.iter (fun l -> print_endline (sp "TRAVSET INFO %s %s" x.name l)) bt.info;
         (match bt.spec with
          | Some (txt, f) ->
            let holds = match ctx_first t' (fun c -> c.k >= bt.x) with Some c -> c.k = bt.x && f c | None -> false in
            print_endline (sp "TRAVSET SPEC %s on-model=%s: %s" x.name (if holds then "HOLDS" else "DIFFERS") txt)
          | None -> ());
         let ck = if fails = [] then sp "OK:%d" n else sp "FAIL:%d/%d" (List.length fails) n in
         Buffer.add_string buf (sp "trav %s %s %s %d %s %d %d %s %s\n" x.name x.group x.pred rows md5 lastc bt.x ck x.src))
    xs;
  Out_channel.with_open_bin (Filename.concat dir "sets.txt") (fun oc ->
      Out_channel.output_string oc
        "# directed V2 set trav (test/lockstep/trav/travset.ml gen): trav name group pred rows md5 last-cycle x checks source\n";
      Out_channel.output_string oc (Buffer.contents buf));
  if !nfail = 0 then (print_endline (sp "TRAVGEN OK %d stimuli" (List.length xs)); exit 0)
  else (print_endline (sp "TRAVGEN CHECK-FAIL %d of %d stimuli" !nfail (List.length xs)); exit 1)

(* every CTRL START OP removed: the programs never run *)
let vacuous (t : S.t) =
  { t with
    S.rows =
      Array.map
        (fun (r : S.row) ->
           match r.S.op with
           | Some o when o.Model.typ = 2 && o.Model.addr land 0xFF = 1 && o.Model.addr lsr 8 < 3 -> { r with S.op = None }
           | _ -> r)
        t.S.rows }

let cmd_bad () =
  let xs = all () in
  let wrong = ref 0 and n = ref 0 in
  List.iter
    (fun (x : st) ->
       match built x with
       | exception Gen m -> incr wrong; print_endline (sp "TRAVBAD %s ERROR %s" x.name m)
       | exception e -> incr wrong; print_endline (sp "TRAVBAD %s ERROR %s" x.name (Printexc.to_string e))
       | bt ->
         let t = bt.stim and exps = bt.exps in
         let planted =
           [ ("negated-first", t, (match exps with e :: rest -> negate e :: rest | [] -> []));
             ("never-reached", t, At (1_000_000_000, "EVT = 0", fun c -> c.s.Model.evt = 0) :: exps);
             ("vacuous", vacuous t, exps) ]
         in
         List.iter
           (fun (pn, tt, ex) ->
              incr n;
              let fails, _ = check tt ex in
              if fails <> [] && (match ex with [] -> false | _ -> true) then print_endline (sp "TRAVBAD %s/%s FAILS-AS-WANTED: %s" x.name pn (List.hd fails))
              else begin incr wrong; print_endline (sp "TRAVBAD %s/%s WRONG: the planted case passes" x.name pn) end)
           planted)
    xs;
  if !wrong = 0 then (print_endline (sp "TRAVBAD OK %d planted cases fail" !n); exit 0)
  else (print_endline (sp "TRAVBAD WRONG %d of %d" !wrong !n); exit 1)

let () =
  match List.tl (Array.to_list Sys.argv) with
  | [ "gen"; dir ] -> (
      try cmd_gen dir with
      | Stdlib.Exit -> exit 0
      | Gen m -> print_endline ("TRAVGEN ERROR: " ^ m); exit 2
      | e -> print_endline ("TRAVGEN ERROR: " ^ Printexc.to_string e); exit 2)
  | [ "bad" ] -> ( try cmd_bad () with Stdlib.Exit -> exit 0 | e -> print_endline ("TRAVBAD ERROR: " ^ Printexc.to_string e); exit 2)
  | _ -> print_endline "usage: travset.exe gen OUTDIR | bad"; exit 2
