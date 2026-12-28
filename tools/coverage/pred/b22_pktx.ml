(* Batch b22-pktx: bins of area PKTX (W7-C1, role 己, 2026-12-06; contract tools/coverage/pred/README.md P.3-P.6).
   Written from isa 6.2.3, 6.4.2, 6.5.1-6.5.3, 6.9.3, 6.12.1-6.12.5 (cited at w7 HEAD bdc18af7) and model/bins.tsv,
   without the model's code; the export names are those of tools/lockstep/MAPPING.md.
   Predicated here (32): PKTX-001 to 013, 015 to 024, 030 to 034, 046, 049, 050, 051. Not predicated in this round
   (docs/plans/w7-c1/README.md, section "Not done"): PKTX-014, 025 to 029, 035, 036, 040, 041 (they need a received
   host packet or a second core as receiver: a turnaround, the receive mask or the own receiver), 037 (a tick-unit
   timeout WAIT across a transmit), 038 (an END placed in an emitting-tick cycle), 039 (a non-default generic
   configuration), 042 to 045 (the IN-transaction firmware of isa 6.14.3).
   The transmit tracker (per core): every tick of the core (Pv.tick) from s0 (TX_PH IDLE before, SYNC after) to the
   RELEASE slot (TX_PH RELEASE before, IDLE after) is one slot (isa 6.12.2: SYNC, DATA, PCRC, EOP, ABORT and RELEASE
   ticks are all slots; a DATA slot is delivered, the others owned). The line state of a slot is the pair of OUT after
   the tick (the pin changes at edge x+1 of the tick x, isa 6.5.1): D+ = OUT[VP_A], D- = OUT[VP_B]; 1 J, 2 K, 0 SE0.
   The decoder reads the slots after SYNC: a slot whose state equals the previous one is a 1, else a 0 (NRZI, isa
   6.7); after six 1s (the run starts with SYNC's last 1) the slot is a stuff slot (isa 6.5.2 row 1); a delivered
   slot carries a data bit, an owned one a CRC bit; the first SE0 slot ends the bits, the first slot whose TX_PH
   after is ABORT (5) starts the abort.
   Round 2 (W7-C2a, role 己, 2026-12-07; dispatch docs/plans/w7-c2a/DISPATCH.md, review docs/plans/w7-c1-review/review.md
   at 23c3c240; isa cited at w7 HEAD bcf36c4a, isa.md last changed at da886fa2): PKTX-016 requires PKT_MODE 1; the
   stalled OUTB of PKTX-012 / 015 is any OUTB (isa 5.2 row 13, `110001000vvessss`, L2657) whose vpin field is VP_A;
   the host-error bins 031, 046, 049, 050 give no label in a row in which the core ticks (the error is judged by TX_PH
   in c+1, isa L4540-L4542; the after export of the error row is X; TX_PH, a B1 register (L4728), changes only at an
   edge ending a cycle with a tick event, L4716-L4719); PKTX-022 gets a TX_EN 0 stimulus; the 17 bins of round 1's
   "not done" list are predicated (README docs/plans/w7-c2a/README.md). *)
module P = Lockstep.Pred
module B = Lockstep.Conv.Builder
open Pv
open Pv2

let fdiv a b = if a >= 0 then a / b else -((-a + b - 1) / b)
let cdiv a b = -fdiv (-a) b
let gb v i n = match cb v i n with Some x -> x | None -> -1
let ga v i n = match ca v i n with Some x -> x | None -> -1
let running v i = live v && (match run_b v i with Some r -> r <> 0 | None -> false)
let pkt v i = cfg_bit v i 0x13 5
let difm v i = cfg_bit v i 0x13 4
let txen v i = cfg_bit v i 0x08 0
let vpa v i = match cfg v i 0x13 with Some x -> x land 3 | None -> 0
let vpb v i = match cfg v i 0x13 with Some x -> (x lsr 2) land 3 | None -> 1
let req_applied v i n = gb v i n <> 0 && ga v i n = 0
let ph_b v i = gb v i "TX_PH"
let ph_a v i = ga v i "TX_PH"
let kept_ v i n = gb v i n = ga v i n

(* ---- the transmit tracker ---- *)
type slot = {
  srow : int; pb : int; pa : int;
  st : int;  (* pair state after: 1 J, 2 K, 0 SE0, 3 SE1 *)
  la : int;  (* OUT[VP_A] after *)
  out_a : int; oe_a : int;  (* OUT, OE after (masks) *)
  deliv : bool;
  hvb : bool; hvalb : int; hfb : bool; hidb : bool; hva : bool;
  und_b : bool; und_a : bool;
  stall_outb : bool; nostall : bool;
  stall_c400 : bool;  (* round 1's reading: the stalled word is the literal 0xC400 (plant pktx012-literal-c400) *)
  txen_ : bool; diff : bool;
  txcls : int; crc_b : int; crc_a : int;
  flags0 : bool;  (* CRC_OK, STUFF_ERR, PKT_EOP, BARE_EOP all 0 after *)
}

type pk = { mutable sl : slot list; mutable n : int; oe_pre : int; out_pre : int; pa_ : int; pb_ : int; mutable arr : slot array }

type trk = {
  cur : pk option array;
  mutable rel : (int * pk) option;  (* core, packet released in this row *)
  mutable added : (int * pk) option;  (* core, packet that got a slot in this row *)
}

let trk0 () = { cur = Array.make 3 None; rel = None; added = None }
let bitm m k = (m lsr k) land 1

let slot_of v i =
  let oa = ga v i "OUT" in
  let a = vpa v i and b = vpb v i in
  {
    srow = v.P.row; pb = ph_b v i; pa = ph_a v i;
    st = (bitm oa a lsl 1) lor bitm oa b; la = bitm oa a; out_a = oa; oe_a = ga v i "OE";
    deliv = tick_d v i;
    hvb = gb v i "TXHOLD.VALID" = 1; hvalb = gb v i "TXHOLD.VALUE"; hfb = gb v i "TXHOLD.F" = 1;
    hidb = gb v i "TXHOLD.IDLE" = 1; hva = ga v i "TXHOLD.VALID" = 1;
    und_b = gb v i "UNDERRUN" = 1; und_a = ga v i "UNDERRUN" = 1;
    stall_outb = stall v i && (match cb v i "DOUT" with Some w -> is_outb w && (w lsr 5) land 3 = vpa v i | None -> false);
    stall_c400 = stall v i && cb v i "DOUT" = Some 0xC400;
    nostall = cfg_bit v i 0x00 12;
    txen_ = txen v i; diff = difm v i;
    txcls = ga v i "TXCLS"; crc_b = gb v i "CRC_R"; crc_a = ga v i "CRC_R";
    flags0 = List.for_all (fun n -> ga v i n = 0) [ "CRC_OK"; "STUFF_ERR"; "PKT_EOP"; "BARE_EOP" ];
  }

(* one row of core i (call once per row per core, running rows only) *)
let tupd t v i =
  if tick v i then begin
    let pb = ph_b v i and pa = ph_a v i in
    if pb = 0 && pa = 1 then
      t.cur.(i) <- Some { sl = []; n = 0; oe_pre = gb v i "OE"; out_pre = gb v i "OUT"; pa_ = vpa v i; pb_ = vpb v i; arr = [||] };
    match t.cur.(i) with
    | Some p when pb <> 0 || pa <> 0 ->
      p.sl <- slot_of v i :: p.sl;
      p.n <- p.n + 1;
      p.arr <- Array.of_list (List.rev p.sl);
      t.added <- Some (i, p);
      if pb = 6 && pa = 0 then begin
        t.rel <- Some (i, p);
        t.cur.(i) <- None
      end
    | _ -> ()
  end

type dec = {
  sync_ok : bool;
  data : int list; crcb : int list; dsl : int list;  (* data bits, CRC bits, data-bit slot indices *)
  stuffs : int list; se0 : int; ab : int;
  ndb : int array;  (* data bits decoded before slot j *)
  bad : bool;  (* a stuff slot that is not a 0 *)
}

let sync_st = [| 2; 1; 2; 1; 2; 1; 2; 2 |]

let decode (p : pk) =
  let s = p.arr in
  let n = Array.length s in
  let sync_ok = n >= 8 && Array.for_all (fun x -> x) (Array.init 8 (fun k -> s.(k).st = sync_st.(k))) in
  let ndb = Array.make (n + 1) 0 in
  let data = ref [] and crcb = ref [] and dsl = ref [] and stuffs = ref [] and se0 = ref (-1) and ab = ref (-1) and bad = ref false in
  let prev = ref (if n >= 8 then s.(7).st else 1) and run = ref 1 in
  for j = 8 to n - 1 do
    ndb.(j) <- List.length !data;
    if !se0 < 0 && !ab < 0 then begin
      let x = s.(j) in
      if x.pa = 5 then ab := j
      else if x.st = 0 then se0 := j
      else begin
        let b = if x.st = !prev then 1 else 0 in
        if !run >= 6 then begin
          stuffs := j :: !stuffs;
          if b <> 0 then bad := true;
          run := 0
        end
        else begin
          if x.deliv then begin data := b :: !data; dsl := j :: !dsl end else crcb := b :: !crcb;
          run := if b = 1 then !run + 1 else 0
        end;
        prev := x.st
      end
    end
  done;
  if n >= 1 then ndb.(n) <- List.length !data;
  { sync_ok; data = List.rev !data; crcb = List.rev !crcb; dsl = List.rev !dsl; stuffs = List.rev !stuffs; se0 = !se0; ab = !ab; ndb;
    bad = !bad }

let cls_of = function b0 :: b1 :: _ -> b0 + (2 * b1) | _ -> -1
let ncrc_of c = match c with 1 -> 5 | 3 -> 16 | _ -> 0

(* the predicate frame: [f t v i] for every running core after the tracker update; labels *)
let txp f () =
  let t = ref (trk0 ()) in
  fun (v : P.view) ->
    if v.P.rst then begin t := trk0 (); [] end
    else begin
      !t.rel <- None;
      !t.added <- None;
      uniq
        (List.concat_map
           (fun i ->
              if running v i then begin
                !t.rel <- None;
                !t.added <- None;
                tupd !t v i;
                f !t v i
              end
              else [])
           cores)
    end

(* the packet that got a slot in this row on core i, with its decoding *)
let added t i = match t.added with Some (k, p) when k = i -> Some (p, decode p) | _ -> None
let released t i = match t.rel with Some (k, p) when k = i -> Some (p, decode p) | _ -> None

(* the normal end of a released packet: SE0, SE0, J at se0 .. se0+2, the release slot se0+3 (the last slot) *)
let end_ok (p : pk) d =
  let s = p.arr and n = p.n in
  d.se0 >= 8 && n = d.se0 + 4
  && s.(d.se0).st = 0 && s.(d.se0 + 1).st = 0 && s.(d.se0 + 2).st = 1
  && (not s.(d.se0).deliv) && (not s.(d.se0 + 1).deliv) && not s.(d.se0 + 2).deliv
  && s.(n - 1).pb = 6 && s.(n - 1).pa = 0

(* the release slot: OE <- 0 on VP_A and (DIFF) VP_B, latches keep J *)
let release_ok (p : pk) =
  let r = p.arr.(p.n - 1) in
  bitm r.oe_a p.pa_ = 0 && ((not r.diff) || bitm r.oe_a p.pb_ = 0) && ((not r.diff) || r.st = 1)

(* ---- PKTX-001: SYNC at s0..s7 ---- *)
let p001_with sync () =
  txp
    (fun t v i ->
       match added t i with
       | Some (p, _) when p.n = 8 ->
         let s = p.arr in
         let s0 = s.(0) in
         hit
           (s0.pb = 0 && s0.pa = 1 && s0.flags0
            && bitm s0.oe_a p.pa_ = 1 && ((not s0.diff) || bitm s0.oe_a p.pb_ = 1)
            && Array.for_all (fun x -> x) (Array.init 8 (fun k -> s.(k).st = sync.(k)))
            && List.for_all (fun k -> not s.(k).deliv) [ 0; 1; 2; 3; 4; 5; 6; 7 ])
       | _ -> [])
    ()

let p001 = p001_with sync_st

(* ---- PKTX-002: the first OUTB held through SYNC, emitted at s8 ---- *)
let p002 =
  txp (fun t v i ->
      match added t i with
      | Some (p, _) when p.n = 9 ->
        let s = p.arr in
        let b = s.(0).hvalb in
        let held = List.for_all (fun k -> s.(k).hvb && s.(k).hva && s.(k).hvalb = b) [ 0; 1; 2; 3; 4; 5; 6; 7 ] in
        let s8 = s.(8) in
        let want = if b = 1 then s.(7).st else 3 - s.(7).st in
        hit (held && s8.hvb && s8.hvalb = b && (not s8.hva) && s8.deliv && s8.st = want && (b = 0 || b = 1))
      | _ -> [])

(* ---- PKTX-003: the handshake reply of isa 6.12.3, cycle-exact ---- *)
let p003_with ~rel_k () =
  let comp = Array.make 3 (-1) and pend = Array.make 3 (-1) in
  txp
    (fun t v i ->
       (match released t i with
        | Some (p, d) ->
          pend.(i) <- -1;
          if end_ok p d && release_ok p && d.sync_ok && d.data = Pusb.byte_bits 0xD2 && d.crcb = [] && d.stuffs = [] && d.se0 = 16
             && p.n - 1 = rel_k
          then pend.(i) <- v.P.row
        | None ->
          if tick v i && pend.(i) >= 0 then begin
            comp.(i) <- (if tick_d v i then v.P.row else -1);
            pend.(i) <- -1
          end);
       let h = wret v i = Some 0x4000 && comp.(i) >= 0 && v.P.row = comp.(i) + 1 in
       if wret v i = Some 0x4000 then comp.(i) <- -1;
       hit h)
    ()

let p003 = p003_with ~rel_k:19

(* ---- PKTX-004: PID class, CRC init, CRC phase length ---- *)
let cls_name = function 1 -> "token" | 3 -> "data" | 2 -> "handshake" | 0 -> "special" | _ -> "?"

let p004 =
  txp (fun t v i ->
      match added t i with
      | Some (p, d) when d.se0 = p.n - 1 && List.length d.data >= 8 ->
        let s = p.arr in
        let c = cls_of d.data in
        let d8 = List.nth d.dsl 7 in
        let init_ok = match c with 1 -> s.(d8).crc_a = 0x1F | 3 -> s.(d8).crc_a = 0xFFFF | _ -> s.(d8).crc_a = s.(d8).crc_b in
        if s.(d.se0).txcls = c && List.length d.crcb = ncrc_of c && init_ok && d.sync_ok && d.ab < 0 then [ cls_name c ] else []
      | _ -> [])

(* ---- PKTX-005: the official vectors of isa 6.9.3 ---- *)
let bits_of s = List.init (String.length s) (fun k -> if s.[k] = '1' then 1 else 0)

let vectors =
  [ ("sof-710", 0xA5, bits_of "00001000111", bits_of "10100");
    ("sof-001", 0xA5, bits_of "10000000000", bits_of "10111");
    ("setup", 0x2D, bits_of "10101000111", bits_of "10111");
    ("out", 0xE1, bits_of "01011100101", bits_of "11100");
    ("in", 0x69, bits_of "00001110010", bits_of "01110");
    ("data0-00010203", 0xC3, Pusb.bytes_bits [ 0; 1; 2; 3 ], bits_of "1111011101011110");
    ("data1-23456789", 0x4B, Pusb.bytes_bits [ 0x23; 0x45; 0x67; 0x89 ], bits_of "0111000000111000");
    ("data0-empty", 0xC3, [], bits_of "0000000000000000") ]

let vec_labels = List.map (fun (l, _, _, _) -> l) vectors

let p005_with ~crc_rev () =
  txp
    (fun t v i ->
       match released t i with
       | Some (p, d) when end_ok p d && d.sync_ok && not d.bad ->
         List.filter_map
           (fun (l, pid, f, c) ->
              let c = if crc_rev then List.rev c else c in
              if d.data = Pusb.byte_bits pid @ f && d.crcb = c then Some l else None)
           vectors
       | _ -> [])
    ()

let p005 = p005_with ~crc_rev:false

(* ---- PKTX-006: EOP and release ---- *)
let p006 = txp (fun t v i -> match released t i with Some (p, d) -> hit (end_ok p d && release_ok p) | None -> [])

(* ---- PKTX-007 / 008: a stuff slot right before the first SE0 ---- *)
let p_endstuff ~crc =
  txp (fun t v i ->
      match added t i with
      | Some (p, d) when d.se0 = p.n - 1 && List.mem (d.se0 - 1) d.stuffs && List.length d.data >= 8 ->
        let c = cls_of d.data in
        hit (if crc then (c = 1 || c = 3) && List.length d.crcb = ncrc_of c else (c = 0 || c = 2) && d.crcb = [])
      | _ -> [])

let p007 = p_endstuff ~crc:true
let p008 = p_endstuff ~crc:false

(* ---- PKTX-009: a stuff slot inside the PID, the run counted from SYNC's last 1 ---- *)
let p009 =
  txp (fun t v i ->
      match added t i with
      | Some (p, d) when d.sync_ok && List.mem (p.n - 1) d.stuffs ->
        hit (d.ndb.(p.n - 1) = 5 && d.data = [ 1; 1; 1; 1; 1 ])
      | _ -> [])

(* ---- PKTX-010: mark F on the pending last bit; CRC or EOP follows it ---- *)
let p010 () =
  let fset = Array.make 3 false and femit = Array.make 3 (-1) in
  let f t v i =
    (match wret v i with
     | Some 0xD188 when pkt v i && ga v i "TXHOLD.F" = 1 && gb v i "TXHOLD.F" = 0 && ga v i "TXHOLD.VALID" = 1 -> fset.(i) <- true
     | _ -> ());
    match added t i with
    | Some (p, d) ->
      let x = p.arr.(p.n - 1) in
      if fset.(i) && x.hvb && x.hfb && x.deliv && (not x.hva) && x.pb = 2 then begin femit.(i) <- p.n - 1; fset.(i) <- false; [] end
      else if femit.(i) >= 0 && p.n - 1 = femit.(i) + 1 then begin
        femit.(i) <- -1;
        hit (x.pa = 7 || x.pa = 4)
      end
      else []
    | None -> []
  in
  txp f ()

(* ---- PKTX-011: END before the PID is complete: no CRC ---- *)
let p011 =
  txp (fun t v i ->
      match added t i with
      | Some (p, d) when d.se0 = p.n - 1 -> hit (d.sync_ok && List.length d.data < 8 && d.crcb = [] && d.ab < 0)
      | _ -> [])

(* ---- the underrun abort: trigger slot ab, 7 ABORT slots holding the line, SE0 SE0 J, release ---- *)
let abort_ok (p : pk) d =
  let s = p.arr and n = p.n in
  let ab = d.ab in
  ab >= 8 && n = ab + 11
  && List.for_all (fun k -> s.(ab + k).st = s.(ab - 1).st && not s.(ab + k).deliv) [ 0; 1; 2; 3; 4; 5; 6 ]
  && s.(ab + 7).st = 0 && s.(ab + 8).st = 0 && s.(ab + 9).st = 1
  && s.(n - 1).pb = 6 && s.(n - 1).pa = 0
  && s.(ab).pb = 2 && s.(ab).und_a && (not s.(ab).hva)

type kind = Late | Nostall | Blocking

(* round 2 (review 23c3c240, PKTX-012 / 015): the stalled word is any OUTB whose vpin field is VP_A (stall_outb); ~lit:true
   is round 1's literal 0xC400 (plant pktx012-literal-c400) *)
let kind_ok ~lit k (x : slot) =
  let so = if lit then x.stall_c400 else x.stall_outb in
  match k with
  | Late -> (not x.hvb) && (not x.und_b) && not so
  | Nostall -> x.hvb && x.hidb && not x.hfb
  | Blocking -> (not x.hvb) && so && not x.nostall

let p_abort_with ~lit ~at_trigger k () =
  txp
    (fun t v i ->
       if at_trigger then (
         match added t i with
         | Some (p, d) when d.ab = p.n - 1 -> hit (kind_ok ~lit k p.arr.(d.ab) && p.arr.(d.ab).und_a)
         | _ -> [])
       else (
         match released t i with
         | Some (p, d) when d.ab >= 0 -> hit (abort_ok p d && kind_ok ~lit k p.arr.(d.ab) && release_ok p)
         | _ -> []))
    ()

let p012 = p_abort_with ~lit:false ~at_trigger:false Late
let p013 = p_abort_with ~lit:false ~at_trigger:false Nostall
let p015 = p_abort_with ~lit:false ~at_trigger:false Blocking

(* ---- PKTX-016: PKT_TX_START applied while a packet is transmitted: no effect. Round 2 (review 23c3c240): with
   PKT_MODE 1 (pkt), so that a PKT_TX_START discarded in a generic frame (PKT_MODE 0, PKTX-018) is not counted; ~pm:false
   is round 1's predicate (plant pktx016-no-pktmode) ---- *)
let p016_with ~pm ~loose () =
  txp
    (fun t v i ->
       hit
         (tick v i && req_applied v i "REQ.PKT_TX_START" && ((not pm) || pkt v i)
          && (if loose then ph_b v i >= 0 else ph_b v i >= 2 && ph_a v i <> 1 && ph_a v i <> 0)))
    ()

let p016 = p016_with ~pm:true ~loose:false

(* ---- PKTX-017: PKT_TX_END applied outside the DATA phase: no effect ---- *)
let p017 =
  txp (fun t v i ->
      hit (tick v i && pkt v i && req_applied v i "REQ.PKT_TX_END" && ph_b v i <> 2 && ga v i "END_P" = 0))

(* ---- PKTX-018 / 019: PKT_TX_START discarded ---- *)
let b1_kept v i = List.for_all (kept_ v i) [ "TX_PH"; "NRZI_ST"; "STUFF_CNT"; "CRC_R"; "TXCLS"; "END_P"; "CRC_P"; "OE" ]

let p018 = txp (fun t v i -> hit (tick v i && (not (pkt v i)) && req_applied v i "REQ.PKT_TX_START" && b1_kept v i))

let p019 =
  txp (fun t v i ->
      hit
        (tick v i && pkt v i && (not (txen v i)) && req_applied v i "REQ.PKT_TX_START" && ph_b v i = 0 && ph_a v i = 0
         && List.for_all (kept_ v i) [ "CRC_OK"; "STUFF_ERR"; "PKT_EOP"; "BARE_EOP"; "OE"; "RX_PH" ]))

(* ---- PKTX-020: PKT_TX_END with PKT_MODE 0: no mark F ---- *)
let p020 =
  txp (fun t v i ->
      hit
        (wret v i = Some 0xD188 && (not (pkt v i)) && ga v i "TXHOLD.VALID" = 1 && gb v i "TXHOLD.F" = 0 && ga v i "TXHOLD.F" = 0))

(* ---- PKTX-021: OUTCRC with PKT_MODE 1 (IDLE phase): no mark F at retire, discarded at the latching tick ---- *)
let p021 () =
  let pend = Array.make 3 false in
  txp
    (fun t v i ->
       (match wret v i with
        | Some w when is_outcrc w ->
          pend.(i) <- pkt v i && ph_b v i = 0 && ga v i "TXHOLD.VALID" = 1 && ga v i "TXHOLD.F" = 0 && gb v i "TXHOLD.F" = 0
        | _ -> ());
       if tick v i && pend.(i) then begin
         pend.(i) <- false;
         hit (pkt v i && req_applied v i "REQ.OUTCRC" && ph_b v i = 0 && ph_a v i = 0)
       end
       else [])
    ()

(* ---- PKTX-022: an IDLE-phase tick discards a valid TXHOLD ---- *)
let p022 =
  txp (fun t v i ->
      hit (tick v i && pkt v i && ph_b v i = 0 && ph_a v i = 0 && gb v i "TXHOLD.VALID" = 1 && ga v i "TXHOLD.VALID" = 0))

(* ---- PKTX-023: TX_EN 0 during a packet: it runs to its release slot, ended normally or by an underrun abort
   (run r1: with TX_EN 0 the later OUTBs are not engine writes, isa 6.5.1 "OUTB to the engine's TX vpin (VP_A with
   TX_EN = 1)", so a packet whose TX_EN is cleared in DATA ends by the abort of isa 6.12.4) ---- *)
let p023 =
  txp (fun t v i ->
      match released t i with
      | Some (p, d) ->
        hit ((end_ok p d || abort_ok p d) && release_ok p && d.sync_ok && Array.exists (fun x -> not x.txen_) p.arr)
      | None -> [])

(* ---- PKTX-024: DIFF 0: only VP_A written ---- *)
let p024 =
  txp (fun t v i ->
      match released t i with
      | Some (p, _) when p.n >= 12 ->
        let s = p.arr and n = p.n in
        let a = p.pa_ and b = p.pb_ in
        let sync_l = [| 1; 0; 1; 0; 1; 0; 1; 1 |] in
        hit
          (Array.for_all (fun x -> not x.diff) s
           && Array.for_all (fun x -> bitm x.out_a b = bitm p.out_pre b && bitm x.oe_a b = bitm p.oe_pre b) s
           && bitm s.(0).oe_a a = 1 && bitm s.(n - 1).oe_a a = 0
           && List.for_all (fun k -> s.(k).la = sync_l.(k)) [ 0; 1; 2; 3; 4; 5; 6; 7 ]
           && List.for_all (fun k -> s.(n - 1 - k).la = 0 && s.(n - 1 - k).pa <> 0) [ 1; 2; 3 ]
           && s.(n - 1).pb = 6 && s.(n - 1).pa = 0)
      | _ -> [])

(* ---- PKTX-030: BE_RESET or CRC_INIT applied in the DATA phase: the phases go on ---- *)
let p030 =
  txp (fun t v i ->
      hit
        (tick v i && pkt v i && (req_applied v i "REQ.BE_RESET" || req_applied v i "REQ.CRC_INIT") && ph_b v i = 2
         && ph_a v i <> 0 && ph_a v i <> 1))

(* ---- host errors (DIAG): the host WCFG of BE_PINS of core i in this row, whose after export is X (b18 herr_w) ---- *)
let herr_w v i a =
  match v.P.op with
  | Some o
    when (not v.P.rst) && typ o = 1 && unit_ o = i && low o = a && bv v "CYCLE" <> None && bv v "SCRUB.ACTIVE" = Some 0
         && av v "CYCLE" = None ->
    Some (data o)
  | _ -> None

let ph_name = function 1 -> "SYNC" | 2 -> "DATA" | 4 -> "EOP" | 5 -> "ABORT" | 6 -> "RELEASE" | _ -> ""

(* round 2 (review 23c3c240, 031 / 046 / 049 / 050): the error is judged by the state in cycle c+1 (isa L4540-L4542),
   whose export is X in the error row; TX_PH(c+1) = TX_PH(c) only when no tick event acts in c (TX_PH is a B1 register,
   L4728, changed only at an edge ending a cycle with a tick event, L4716-L4719; a tick needs ACC + 256 >= p, 7.3.1). So no label in a row in which the core ticks or could
   tick (quiet: neither Pv.tick nor Pv2.raw_tick). A label by c+1 itself is not possible: the after export is X.
   ~tickrow:true is round 1's rule (plants pktx031-tick-row, pktx046-tick-row, pktx049-tick-row, pktx050-tick-row) *)
let quiet v i = (not (tick v i)) && not (raw_tick v i)

let herr_p ~tickrow f () (v : P.view) =
  if v.P.rst then []
  else
    uniq
      (List.concat_map
         (fun i -> match herr_w v i 0x13 with Some d when tickrow || quiet v i -> f v i d | _ -> [])
         cores)

(* ~pcrc_data:true labels the PCRC phase (7) DATA: plant pktx031-pcrc-as-data (round 2, replacing round 1's
   pktx031-phase-after, which died only through an X export) *)
let p031_with ~tickrow ~pcrc_data =
  herr_p ~tickrow (fun v i d ->
      let ph = ph_b v i in
      let ph = if pcrc_data && ph = 7 then 2 else ph in
      if pkt v i && d land 0x20 = 0 && ph_name ph <> "" then [ ph_name ph ] else [])

let p031 = p031_with ~tickrow:false ~pcrc_data:false

let p046_with ~tickrow =
  herr_p ~tickrow (fun v i d ->
      if ph_b v i <> 0 && pkt v i && d land 0x20 <> 0 then
        (match (difm v i, d land 0x10 <> 0) with true, false -> [ "1to0" ] | false, true -> [ "0to1" ] | _ -> [])
      else [])

let p046 = p046_with ~tickrow:false
let p049_with ~tickrow = herr_p ~tickrow (fun v i d -> hit (pkt v i && d land 0x20 = 0 && ph_b v i = 7))
let p049 = p049_with ~tickrow:false
let p050_with ~tickrow = herr_p ~tickrow (fun v i d -> hit ((not (pkt v i)) && d land 0x20 <> 0 && ph_b v i = 3))
let p050 = p050_with ~tickrow:false

(* ---- PKTX-032 / 033 / 034: abort triggers ---- *)
let p032 =
  txp (fun t v i ->
      match added t i with
      | Some (p, d) when d.ab = p.n - 1 && d.ab >= 9 ->
        hit (List.mem (d.ab - 1) d.stuffs && (not p.arr.(d.ab - 1).hvb) && p.arr.(d.ab).pb = 2)
      | _ -> [])

let p033 =
  txp (fun t v i ->
      match added t i with
      | Some (p, d) when d.ab = p.n - 1 -> let x = p.arr.(d.ab) in hit (x.pb = 2 && x.hvb && x.hidb && x.hfb)
      | _ -> [])

let p034 =
  txp (fun t v i ->
      match added t i with
      | Some (p, d) when d.ab = p.n - 1 -> hit (p.arr.(d.ab).pb = 2 && d.ndb.(d.ab) < 8 && d.sync_ok)
      | _ -> [])

(* ---- PKTX-051: OUTCRC issued in a packet phase: pending through the packet, discarded at the first tick after the
   RELEASE slot ---- *)
let p051 () =
  let lab = Array.make 3 "" and relp = Array.make 3 false in
  txp
    (fun t v i ->
       (match wret v i with
        | Some w when is_outcrc w && pkt v i ->
          lab.(i) <- (match ph_b v i with 2 -> "DATA" | 7 -> "PCRC" | _ -> "");
          relp.(i) <- false
        | _ -> ());
       if lab.(i) = "" || not (tick v i) then []
       else if released t i <> None then begin
         if gb v i "REQ.OUTCRC" = 0 || ga v i "REQ.OUTCRC" = 0 then lab.(i) <- "" else relp.(i) <- true;
         []
       end
       else if ph_b v i <> 0 then begin
         if gb v i "REQ.OUTCRC" = 0 || ga v i "REQ.OUTCRC" = 0 then lab.(i) <- "";
         []
       end
       else begin
         let l = lab.(i) in
         lab.(i) <- "";
         if relp.(i) && pkt v i && req_applied v i "REQ.OUTCRC" && ph_a v i = 0 then [ l ] else []
       end)
    ()

(* ===== round 2 (W7-C2a): the 17 bins of round 1's "not done" list =====
   Receive-side facts come from batch b18-pkrx's helpers (B18_pkrx, written from isa 6.13; module R): R.close_ok (a
   close with the flags of isa 6.13.5), R.closing, R.pidr / R.cls / R.nbytes (as held in the close cycle), R.lnst (the
   pair state of this cycle from VIS), R.mon_on, R.pads, R.nco_normal, R.evb / R.evb_a (EVT bit before / after),
   R.is_pkteop_wait. *)
module R = B18_pkrx

let evrise v k = R.evb v k = 0 && R.evb_a v k = 1

(* a close on core i of a received packet whose PID (as held) is pid, with CRC_OK 1 after (the verdict valid) *)
let rclose v i pid = R.close_ok v i && R.pidr v i = pid && ca v i "CRC_OK" = Some 1

(* ---- PKTX-042 / 043: the IN transaction of isa 6.14.3 (L5790-L5806). Per core: a PULL retiring with EV5 set (the
   header pull), then a released packet of class data with SYNC, the payload bits and CRC16 appended (isa 6.12.2),
   EOP and release, with AUTOPULL and NOSTALL (SHIFT_CTL bits 10, 12) set at the release; then
   042: a valid close of a received ACK (PID 0xD2), then EV1 rises (hit);
   043: a `WAIT PKTEOP` with TR (m = 01) retiring on its timeout path (TOUT 1 after, isa 3.5.3) with no close of an
   ACK before it, then EV2 rises (hit). ---- *)
type inst = { mutable pulled : bool; mutable sent : bool; mutable acked : bool; mutable tmo : bool }

let inst0 () = { pulled = false; sent = false; acked = false; tmo = false }

let data_sent (p : pk) d v i =
  end_ok p d && release_ok p && d.sync_ok && (not d.bad) && cls_of d.data = 3
  && List.length d.data >= 8 && List.length d.data mod 8 = 0
  && d.crcb = Pusb.crc16 (List.filteri (fun k _ -> k >= 8) d.data)
  && cfg_bit v i 0x00 10 && cfg_bit v i 0x00 12

let p_in ~ack () =
  let st = Array.init 3 (fun _ -> inst0 ()) in
  txp
    (fun t v i ->
       let s = st.(i) in
       (match wret v i with
        | Some w when is_pull w && R.evb v 5 = 1 ->
          s.pulled <- true; s.sent <- false; s.acked <- false; s.tmo <- false
        | _ -> ());
       (match released t i with
        | Some (p, d) ->
          if s.pulled && data_sent p d v i then s.sent <- true;
          s.pulled <- false
        | None -> ());
       if s.sent && rclose v i 0xD2 then s.acked <- true;
       (match wret v i with
        | Some w when s.sent && (not s.acked) && R.is_pkteop_wait w && wait_m w = 1 && ca v i "TOUT" = Some 1 -> s.tmo <- true
        | _ -> ());
       if ack then begin
         if s.acked && evrise v 1 then begin s.sent <- false; s.acked <- false; P.one end else []
       end
       else if s.tmo && evrise v 2 then begin s.sent <- false; s.tmo <- false; P.one end
       else [])
    ()

let p042 = p_in ~ack:true
let p043 = p_in ~ack:false

(* ---- PKTX-044 / 045: the reply to a valid IN token close (PID 0x69) is a handshake packet (SYNC, the PID, no CRC,
   EOP, release; isa 6.12.2): 044 NAK (0x5A) with EV5 and EV7 clear as held at the close; 045 STALL (0x1E) with EV7
   set, and EV5 set too, so that the hit shows EV7 tested before EV5 (isa 6.14.3 L5784-L5786). Hit at the release
   slot. ---- *)
let p_hs ~pid ~ev () =
  let tok = Array.make 3 None in
  txp
    (fun t v i ->
       if rclose v i 0x69 then tok.(i) <- Some (R.evb v 5, R.evb v 7);
       match released t i with
       | Some (p, d) ->
         let r = tok.(i) in
         tok.(i) <- None;
         (match r with
          | Some (e5, e7) ->
            hit (end_ok p d && release_ok p && d.sync_ok && d.data = Pusb.byte_bits pid && d.crcb = [] && ev e5 e7)
          | None -> [])
       | None -> [])
    ()

let p044 = p_hs ~pid:0x5A ~ev:(fun e5 e7 -> e5 = 0 && e7 = 0)
let p045 = p_hs ~pid:0x1E ~ev:(fun e5 e7 -> e5 = 1 && e7 = 1)

(* ---- PKTX-026: `WAIT PKTEOP,TR,ANC` (m = 01, a = 1) met in d = e + 1, e the close cycle of a received packet on the
   same core, with H = 3 * NCO_PER - 4 * 256 as held (both raw registers, isa 6.14.2 L5739-L5745); the first tick after
   d is s0 (the tick that applies PKT_TX_START: TX_PH IDLE -> SYNC) at d + ceil(H / 256) (isa 7.5.3). Hit at s0.
   ~at_anchor:true hits in the anchor row instead (plant pktx026-at-anchor). ---- *)
let p026_with ~at_anchor () =
  let lc = Array.make 3 (-10) and an = Array.make 3 None in
  txp
    (fun t v i ->
       let r = v.P.row in
       let res =
         match an.(i) with
         | Some (d, h, p) when tick v i ->
           an.(i) <- None;
           (match added t i with
            | Some (pk, _) when pk.n = 1 -> hit ((not at_anchor) && h = (3 * p) - 1024 && r = d + cdiv h 256)
            | _ -> [])
         | _ -> []
       in
       let res2 =
         match wret v i with
         | Some w when anchor v i && R.is_pkteop_wait w && wait_m w = 1 && r = lc.(i) + 1 -> (
             match (nco_h_raw v i, nco_p_raw v i) with
             | Some h, Some p ->
               an.(i) <- Some (r, h, p);
               hit (at_anchor && h = (3 * p) - 1024)
             | _ -> [])
         | _ -> []
       in
       if R.close_ok v i then lc.(i) <- r;
       uniq (res @ res2))
    ()

let p026 = p026_with ~at_anchor:false

(* ---- PKTX-040 / 041: `WAIT J,ANC` (c = 14 J, not inverted, a = 1) met in the close cycle e itself (d = e) with H one
   cycle larger, 3 * NCO_PER - 3 * 256; the first tick after d is s0 at d + ceil(H / 256) = e + 1 + ceil((3 NCO_PER -
   4 * 256) / 256), the first SYNC tick of PKTX-026 (isa 6.14.2 L5746-L5747). 040 at NCO_PER 0x002155, 041 at
   0x001AAB. ---- *)
let p040_with ~nper () =
  let an = Array.make 3 None in
  txp
    (fun t v i ->
       let r = v.P.row in
       let res =
         match an.(i) with
         | Some (d, h, p) when tick v i ->
           an.(i) <- None;
           (match added t i with
            | Some (pk, _) when pk.n = 1 ->
              hit (p = nper && h = (3 * p) - 768 && r = d + cdiv h 256 && r = d + 1 + cdiv ((3 * p) - 1024) 256)
            | _ -> [])
         | _ -> []
       in
       (match wret v i with
        | Some w when anchor v i && is_wait w && cidx w = 14 && cinv w = 0 && R.closing v i -> (
            match (nco_h_raw v i, nco_p_raw v i) with Some h, Some p -> an.(i) <- Some (r, h, p) | _ -> ())
        | _ -> ());
       res)
    ()

let p040 = p040_with ~nper:0x2155
let p041 = p040_with ~nper:0x1AAB

(* ---- PKTX-025: an anchoring `WAIT PKTEOP` met in d; s0 is the tick x_k = d + ceil((H_e + k P) / 256) of the anchor's
   schedule (isa 7.5.3, H_e = max(H, 1.0)) with k ticks of the core between d and s0: label k (cases 0..4). ~off:1 adds
   one to the label (plant pktx025-label-plus1; no label above 4). ---- *)
let p025_with ~off () =
  let an = Array.make 3 None in
  txp
    (fun t v i ->
       let r = v.P.row in
       let res =
         match an.(i) with
         | Some (d, h, p, k) when tick v i -> (
             match added t i with
             | Some (pk, _) when pk.n = 1 ->
               an.(i) <- None;
               let l = k + off in
               if l <= 4 && r = d + cdiv (h + (k * p)) 256 then [ string_of_int l ] else []
             | _ ->
               an.(i) <- Some (d, h, p, k + 1);
               [])
         | _ -> []
       in
       (match wret v i with
        | Some w when anchor v i && R.is_pkteop_wait w -> (
            match (nco_h_raw v i, nco_p_raw v i) with Some h, Some p -> an.(i) <- Some (r, max h 256, p, 0) | _ -> ())
        | _ -> ());
       res)
    ()

let p025 = p025_with ~off:0

(* ---- PKTX-027: the receive mask (isa 6.13.7 L5632-L5638): from s0 (TX_PH IDLE -> SYNC, with RX_PH PID or PAYLOAD
   before: a receive packet in progress, RX_PH HUNT after: abandoned) through the release slot's tick of the same
   packet, every row has SE0_CNT 0, EOPQ 0, PKT_EOP 0, BARE_EOP 0 and RX_PH HUNT after (monitor held, no close, no
   BARE_EOP, no detection) and an ordinary NCO step (R.nco_normal: no re-phase), and the pair showed SE0 in at least
   one of these rows (an EOP of the abandoned packet fell in the mask). Hit at the release slot. ---- *)
type msk = { mutable mok : bool; mutable mse0 : bool }

let p027 () =
  let w = Array.make 3 None in
  txp
    (fun t v i ->
       (match added t i with
        | Some (p, _) when p.n = 1 ->
          let ph = gb v i "RX_PH" in
          w.(i) <- (if (ph = 1 || ph = 2) && ga v i "RX_PH" = 0 then Some { mok = true; mse0 = false } else None)
        | _ -> ());
       match w.(i) with
       | Some m ->
         if not
              (ga v i "SE0_CNT" = 0 && ga v i "EOPQ" = 0 && ga v i "PKT_EOP" = 0 && ga v i "BARE_EOP" = 0
               && ga v i "RX_PH" = 0 && R.nco_normal v i)
         then m.mok <- false;
         if R.lnst v i = 0 then m.mse0 <- true;
         (match released t i with
          | Some _ ->
            w.(i) <- None;
            hit (m.mok && m.mse0)
          | None -> [])
       | None -> [])
    ()

(* ---- PKTX-028: s0 falls in a cycle that would be an EOP cycle e (isa 6.13.2: EOPQ 1 and SE0_CNT >= 1 held, the pair
   not SE0 in this cycle; here J, a valid EOP), with PKT_MODE and RX_EN: no close (PKT_EOP 0 after), no BARE_EOP (0
   after), the monitor held (EOPQ 0, SE0_CNT 0 after; isa 6.13.7 L5640-L5642). Hit at s0. ---- *)
let p028 =
  txp (fun t v i ->
      match added t i with
      | Some (p, _) when p.n = 1 ->
        hit
          (pkt v i && R.rxen v i && gb v i "EOPQ" = 1 && gb v i "SE0_CNT" >= 1 && R.lnst v i = 1 && ga v i "PKT_EOP" = 0
           && ga v i "BARE_EOP" = 0 && ga v i "EOPQ" = 0 && ga v i "SE0_CNT" = 0)
      | _ -> [])

(* ---- PKTX-029: after a release slot in row x (isa 6.13.7 L5646-L5648): the monitor is on in row x + 1, the pair
   first shows K at most 2 bit times (ceil(2 NCO_PER / 256) + 2 cycles) after x, and the next close on the core is a
   valid one (CRC_OK 1 after). Hit at that close. ---- *)
let p029 () =
  let st = Array.make 3 None in
  txp
    (fun t v i ->
       let r = v.P.row in
       (match added t i with Some (p, _) when p.n = 1 -> st.(i) <- None | _ -> ());
       let res =
         match st.(i) with
         | Some (xr, on1, k1) ->
           let on1 = if r = xr + 1 then R.mon_on v i else on1 in
           let k1 = if k1 < 0 && r > xr && R.lnst v i = 2 then r else k1 in
           st.(i) <- Some (xr, on1, k1);
           if R.closing v i then begin
             st.(i) <- None;
             match nco_p_raw v i with
             | Some p ->
               hit (on1 && k1 > xr && k1 - xr <= cdiv (2 * p) 256 + 2 && R.close_ok v i && ca v i "CRC_OK" = Some 1)
             | None -> []
           end
           else []
         | None -> []
       in
       (match released t i with Some _ -> st.(i) <- Some (r, false, -1) | None -> ());
       res)
    ()

(* ---- PKTX-014 / 035 / 036: the own receiver on a second core. Core j closes (R.close_ok) on the pads its VP_A and
   VP_B read (INSEL, R.pads: uio inputs 5 + u), whose output selects (chip OSEL_UIO.u, isa 2.15.4: code 1 + 4n + k =
   vpin k of core n) are VP_A and VP_B of a core i <> j; core i's current packet was aborted (isa 6.12.4) and its last
   slot so far is the J of the abort's EOP (slot ab + 9; the receiver sees it 2 cycles after the pin, isa L391-L404).
   014: the sent bits are exactly a handshake PID (abort right after it, PKT_TX_END late), the close valid with PID
   0xD2 and no payload byte (isa L5402-L5404). 035: a data PID and whole bytes before the abort (byte boundary), the
   close invalid (CRC_OK 0) with STUFF_ERR 0. 036: a data PID, the abort mid-byte, the close with STUFF_ERR 1 (isa
   L5396-L5401). ---- *)
let sender_of v j =
  match R.pads v j with
  | Some (a, b) when a >= 5 && b >= 5 -> (
      match (bv v (sp "OSEL_UIO.%d" (a - 5)), bv v (sp "OSEL_UIO.%d" (b - 5))) with
      | Some oa, Some ob when oa >= 1 && oa <= 12 && ob >= 1 && ob <= 12 && (oa - 1) / 4 = (ob - 1) / 4 ->
        let i = (oa - 1) / 4 in
        if i <> j && (oa - 1) mod 4 = vpa v i && (ob - 1) mod 4 = vpb v i then Some i else None
      | _ -> None)
  | _ -> None

let p_own f () =
  txp
    (fun t v j ->
       if R.close_ok v j then (
         match sender_of v j with
         | Some i -> (
             match t.cur.(i) with
             | Some p ->
               let d = decode p in
               if d.sync_ok && d.ab >= 8 && p.n = d.ab + 10 && p.arr.(p.n - 1).st = 1 then f p d v j else []
             | None -> [])
         | None -> [])
       else [])
    ()

let p014 =
  p_own (fun _ d v j ->
      hit
        (d.data = Pusb.byte_bits 0xD2 && R.pidr v j = 0xD2 && R.nbytes v j = 0 && ca v j "CRC_OK" = Some 1
         && ca v j "STUFF_ERR" = Some 0))

let p035 =
  p_own (fun _ d v j ->
      let n = List.length d.data in
      hit (cls_of d.data = 3 && n >= 16 && n mod 8 = 0 && R.cls v j = 3 && ca v j "CRC_OK" = Some 0 && ca v j "STUFF_ERR" = Some 0))

let p036 =
  p_own (fun _ d v j ->
      let n = List.length d.data in
      hit (cls_of d.data = 3 && n >= 8 && n mod 8 <> 0 && R.cls v j = 3 && ca v j "STUFF_ERR" = Some 1 && ca v j "CRC_OK" = Some 0))

(* ---- PKTX-037: a timeout WAIT in tick units (m = 01, T_SRC 1) stalled across a packet transmit (isa 3.5.3 L1862-L1865,
   6.12.4 item 1, 6.5.2 table L4648-L4652): at every engine-owned tick in it (Pv.tick, not Pv2.tick_d) T and TICKP keep
   their values; the TX phases SYNC, ABORT, EOP and RELEASE (TX_PH before 1, 5, 4, 6) are among those ticks; the WAIT
   retires on its timeout path (TOUT 1 after) in the row after the TR-th delivered tick counted from its issue row,
   TR as held at issue. Hit at the retire. ~owned_count:true counts every tick (plant pktx037-owned-counted). ---- *)
type tw = { tr : int; mutable cnt : int; mutable lastd : int; mutable phs : int list; mutable twbad : bool }

let p037_with ~owned_count () =
  let w = Array.make 3 None in
  txp
    (fun t v i ->
       let r = v.P.row in
       match cb v i "DOUT" with
       | Some x when exec v i && is_wait x && wait_m x = 1 && tsrc v i -> (
           if first_exec v i then w.(i) <- Some { tr = gb v i "TR"; cnt = 0; lastd = -1; phs = []; twbad = false };
           match w.(i) with
           | Some s ->
             if tick v i then begin
               if tick_d v i || owned_count then begin s.cnt <- s.cnt + 1; s.lastd <- r end
               else begin
                 s.phs <- ph_b v i :: s.phs;
                 if not (kept_ v i "T" && kept_ v i "TICKP") then s.twbad <- true
               end
             end;
             if retire v i then begin
               w.(i) <- None;
               hit
                 (ca v i "TOUT" = Some 1 && s.tr >= 1 && s.cnt = s.tr && s.lastd = r - 1 && (not s.twbad)
                  && List.for_all (fun ph -> List.mem ph s.phs) [ 1; 5; 4; 6 ])
             end
             else []
           | None -> [])
       | _ -> [])
    ()

let p037 = p037_with ~owned_count:false

(* ---- PKTX-038: CTL PKT_TX_END (0xD188) retiring with PKT_MODE 1 in the DATA phase in the cycle of a delivered tick
   that emits TXHOLD (valid before, not after): F stays 0 (isa 6.5.1 L4840-L4846). Hit there. ---- *)
let p038 =
  txp (fun t v i ->
      hit
        (wret v i = Some 0xD188 && pkt v i && tick v i && tick_d v i && ph_b v i = 2 && gb v i "TXHOLD.VALID" = 1
         && ga v i "TXHOLD.VALID" = 0 && gb v i "TXHOLD.F" = 0 && ga v i "TXHOLD.F" = 0))

(* ---- PKTX-039: a released packet that is exactly one of the official vectors (as PKTX-005), sent with the generic
   configuration of the bin held at s0 and at the release: BE_CTL NRZI_EN 0, STUFF_EN 1, CRC_EN 1 (bits 4:2 = 110),
   CRC_POLY 0x07, BE_FMT STUFF_RUN 2 and CRC_W field 7 (the values of batch b18-pkrx's PKRX-070, B18_pkrx p070) ---- *)
let gen_ok v i =
  match (cfg v i 0x08, cfg v i 0x09, cfg v i 0x0D) with
  | Some b, Some p, Some f -> b land 0x1C = 0x18 && p = 0x07 && f land 0x3C7 = 0x1C2
  | _ -> false

let p039 () =
  let g0 = Array.make 3 false in
  txp
    (fun t v i ->
       (match added t i with Some (p, _) when p.n = 1 -> g0.(i) <- gen_ok v i | _ -> ());
       match released t i with
       | Some (p, d) when end_ok p d && d.sync_ok && not d.bad ->
         hit
           (g0.(i) && gen_ok v i
            && List.exists (fun (_, pid, f, c) -> d.data = Pusb.byte_bits pid @ f && d.crcb = c) vectors)
       | _ -> [])
    ()

let pd id cases make = { P.id; cases; make }
let one id make = pd id P.Single make

let preds_real : P.pred list =
  [ one "PKTX-001" p001; one "PKTX-002" p002; one "PKTX-003" p003;
    pd "PKTX-004" (P.Labels [ "token"; "data"; "handshake"; "special" ]) p004;
    pd "PKTX-005" (P.Labels vec_labels) p005;
    one "PKTX-006" p006; one "PKTX-007" p007; one "PKTX-008" p008; one "PKTX-009" p009; one "PKTX-010" p010;
    one "PKTX-011" p011; one "PKTX-012" p012; one "PKTX-013" p013; one "PKTX-015" p015; one "PKTX-016" p016;
    one "PKTX-017" p017; one "PKTX-018" p018; one "PKTX-019" p019; one "PKTX-020" p020; one "PKTX-021" p021;
    one "PKTX-022" p022; one "PKTX-023" p023; one "PKTX-024" p024; one "PKTX-030" p030;
    pd "PKTX-031" (P.Labels [ "SYNC"; "DATA"; "EOP"; "ABORT"; "RELEASE" ]) p031;
    one "PKTX-032" p032; one "PKTX-033" p033; one "PKTX-034" p034;
    pd "PKTX-046" (P.Labels [ "1to0"; "0to1" ]) p046;
    one "PKTX-049" p049; one "PKTX-050" p050;
    pd "PKTX-051" (P.Labels [ "DATA"; "PCRC" ]) p051;
    (* round 2 (W7-C2a) *)
    one "PKTX-014" p014; pd "PKTX-025" (P.Labels [ "0"; "1"; "2"; "3"; "4" ]) p025; one "PKTX-026" p026;
    one "PKTX-027" p027; one "PKTX-028" p028; one "PKTX-029" p029; one "PKTX-035" p035; one "PKTX-036" p036;
    one "PKTX-037" p037; one "PKTX-038" p038; one "PKTX-039" p039; one "PKTX-040" p040; one "PKTX-041" p041;
    one "PKTX-042" p042; one "PKTX-043" p043; one "PKTX-044" p044; one "PKTX-045" p045 ]

(* ---- the sender firmware (core 0; isa 6.12.1 steps 1-5, the loop of the 6.12.3 listing per chunk of <= 8 bits) ----
   words: 0xD184 CTL PKT_TX_START, 0xD188 CTL PKT_TX_END, 0xD108 CTL CLR_OSR, 0xD182 CTL BE_RESET, 0x98vv LDI OSR,#v,
   0x80nn LDI X,#n, 0xC400 OUTB vp0, 0x4000 WAIT TICK, 0xC0aa DJNZ X,a, 0x6500 PARK, 0x2500 NOP, 0xD204 OUTCRC 5
   (isa 6.12.3, 5.10.3; checked by docs/plans/w7-c1/quick against tools/asm) *)
let w_start = 0xD184 and w_end = 0xD188 and w_clr_osr = 0xD108 and w_be_reset = 0xD182
let w_wait = 0x4000 and w_park = 0x6500 and w_nop = 0x2500 and w_outb = 0xC400 and w_outcrc5 = 0xD204
let w_ldi_osr x = 0x9800 lor (x land 0xFF)
let w_ldi_x n = 0x8000 lor (n land 0xFF)
let w_djnz a = 0xC000 lor (a land 0xFF)

(* round 2 words (isa 4.3 idioms L2826-L2839, 4.6 LDI `100rrnnnnnnnnnnn` r = 10 TR, 3.4 CTL CLR_PKT L3409, 6.14.2 0x5330;
   OUTB vp2 = `110001000vvessss` with vv = 10): 0xD110 CTL CLR_PKT, 0x5330 WAIT PKTEOP,TR,ANC, 0x5000 WAIT SE0,
   0x4E10 WAIT J,ANC, 0x6520 DELAY, 0x90nn LDI TR,#n, 0xC440 OUTB vp2 *)
let w_clr_pkt = 0xD110 and w_wait_pkteop = 0x5330 and w_wait_se0 = 0x5000 and w_wait_j_anc = 0x4E10 and w_delay = 0x6520
let w_outb2 = 0xC440
let w_ldi_tr n = 0x9000 lor (n land 0x7FF)

let asm_lines0 =
  [ ("CTL PKT_TX_START", 0xD184); ("CTL PKT_TX_END", 0xD188); ("CTL CLR_OSR", 0xD108); ("CTL BE_RESET", 0xD182);
    ("LDI OSR, #0xD2", 0x98D2); ("LDI OSR, #0x12", 0x9812); ("LDI X, #8", 0x8008); ("LDI X, #4", 0x8004); ("OUTB vp0", 0xC400);
    ("WAIT TICK", 0x4000); ("DJNZ X, 0x03", 0xC003); ("PARK", 0x6500); ("NOP", 0x2500); ("OUTCRC 5", 0xD204);
    ("OUTB vp2", 0xC440); ("LDI X, #7", 0x8007); ("CTL CLR_PKT", 0xD110); ("WAIT PKTEOP, TR, ANC", 0x5330);
    ("WAIT SE0", 0x5000); ("WAIT J, ANC", 0x4E10); ("DELAY", 0x6520); ("LDI TR, #3", 0x9003); ("LDI TR, #2047", 0x97FF);
    ("LDI OSR, #0x5A", 0x985A) ]

let rec chunks = function
  | [] -> []
  | l ->
    let n = min 8 (List.length l) in
    let c = List.filteri (fun k _ -> k < n) l and rest = List.filteri (fun k _ -> k >= n) l in
    (List.fold_left (fun (acc, k) b -> (acc lor (b lsl k), k + 1)) (0, 0) c |> fst, n) :: chunks rest

type ending = End | MarkF | NoEnd | Under | UnderF | Block

let fw ?(pre = [ w_start ]) ?(in_loop = []) ?(mid = []) ?(after_end = []) ?(outb = w_outb) ending bits =
  let buf = ref [] in
  let emit w = buf := w :: !buf in
  let pc () = List.length !buf in
  List.iter emit pre;
  let cs = chunks bits in
  let nc = List.length cs in
  List.iteri
    (fun ci (x, n) ->
       let last = ci = nc - 1 in
       let mf = last && (ending = MarkF || ending = UnderF) in
       let nl = if mf then n - 1 else n in
       if ci > 0 then List.iter emit mid;
       emit (w_ldi_osr x);
       if nl >= 1 then begin
         emit (w_ldi_x nl);
         let l = pc () in
         emit outb;
         emit w_wait;
         List.iter emit in_loop;
         emit (w_djnz l)
       end;
       if mf then emit outb)
    cs;
  (match ending with
   | End -> emit w_end; List.iter emit after_end; emit w_clr_osr; emit w_wait
   | MarkF -> emit w_end; emit w_clr_osr; emit w_wait; emit w_wait
   | NoEnd -> emit w_wait
   | Under -> emit w_clr_osr; emit outb; emit w_wait
   | UnderF -> emit w_end; emit w_clr_osr; emit outb; emit w_wait
   | Block -> emit w_clr_osr; emit outb);
  emit w_park;
  List.rev !buf

(* ---- the expected slots (isa 6.12.2, 6.12.4): SYNC and the bits sent (with the class CRC when the packet ends by
   PKT_TX_END after a complete PID), stuffed (a stuff due after the last bit included), NRZI from J; then EOP, or 7
   ABORT slots holding the line and EOP; then RELEASE. Slot k is tick k from s0. ---- *)
let crc_of bits =
  if List.length bits < 8 then []
  else
    let pl = List.filteri (fun k _ -> k >= 8) bits in
    match cls_of bits with
    | 1 -> Pusb.crc_out ~w:5 ~poly:0x05 ~init:0x1F ~xorout:0x1F pl
    | 3 -> Pusb.crc16 pl
    | _ -> []

type plan = { first_se0 : int; abort : int; rel : int; body : int }

let plan ending bits =
  let sent, ab =
    match ending with
    | End | MarkF -> (bits @ crc_of bits, false)
    | NoEnd | Under | Block -> (bits, true)
    | UnderF -> (List.filteri (fun k _ -> k < List.length bits - 1) bits, true)
  in
  let body = List.length (Pusb.stuff (Pusb.sync @ sent)) in
  let pre = if ab then body + 7 else body in
  { first_se0 = pre; abort = (if ab then body else -1); rel = pre + 3; body }

(* a stuff due right after the last bit (the run reaches six at it, counted from SYNC's last 1) *)
let stuff_after_last l =
  let rec go c = function
    | [] -> false
    | [ b ] -> b = 1 && c + 1 = 6
    | b :: t -> let c = if b = 1 then c + 1 else 0 in go (if c = 6 then 0 else c) t
  in
  go 0 l

(* ---- stimuli: START at counter 400 (after the scrub, the program and the configuration); tick k of the core in
   counter 400 + ceil((k+1) NCO_PER / 256) (b18: the NCO restarts with ACC 0 at the refetch, counter 401; tick k at
   401 + ceil((k+1) p / 256) - 1); s0 = tick 0 (the first tick >= c+1 after the CTL at 402) ---- *)
let s_at = 400
let nper = 0x2155
let tk k = s_at + cdiv ((k + 1) * nper) 256
let rt k = row (tk k)

let pk_cfg ~pins ~bectl ~shctl =
  [ (0x11, 0x0010); (0x13, pins); (0x08, bectl); (0x00, shctl); (0x02, nper); (0x03, 0); (0x06, 0) ]

let pk_stim ?(pins = 0x34) ?(bectl = 0x03) ?(shctl = 0x1400) ?(extra = []) ?(cfg_x = []) ?(vs = fun c -> if c < 2 then 0 else 2)
    ~len words =
  let nw = List.length words in
  let cf = pk_cfg ~pins ~bectl ~shctl @ cfg_x in
  stim ~len ~vs
    (prog 0 0 256 words @ cfgs 0 (256 + nw) cf @ [ (s_at, B.ctrl 0 1) ] @ extra)

let len_of p = tk (p.rel + 4) + 60

let ack = Pusb.byte_bits 0xD2
let p_ack = plan End ack
let d12 = Pusb.byte_bits 0xC3 @ Pusb.byte_bits 0x12
let d5a = Pusb.byte_bits 0xC3 @ Pusb.byte_bits 0x5A

(* the payload byte of a DATA0 packet whose CRC16 ends in a run reaching six at its last bit (PKTX-007) *)
let crcstuff_byte =
  let rec go b = if b > 255 then -1 else if stuff_after_last (Pusb.sync @ Pusb.data 0xC3 [ b ]) then b else go (b + 1) in
  go 0

let d_cs = Pusb.byte_bits 0xC3 @ Pusb.byte_bits (max crcstuff_byte 0)
let pre_bits = Pusb.byte_bits 0x3C @ Pusb.byte_bits 0xFC
let pidstuff = Pusb.byte_bits 0x1F
let short4 = [ 1; 1; 0; 0 ]
let stuffab = Pusb.byte_bits 0xC3 @ [ 1; 1; 1; 1 ]
let p_late = plan NoEnd d12
let p_d0 = plan End (Pusb.byte_bits 0xC3 @ Pusb.bytes_bits [ 0; 1; 2; 3 ])
let p_d12 = plan End d12

let vec_stims =
  List.map (fun (l, pid, f, _) -> ("t-v-" ^ l, Pusb.byte_bits pid @ f)) vectors

let mk ?pins ?bectl ?shctl ?extra ?cfg_x ?vs ?pre ?in_loop ?mid ?after_end ?outb ?(len_x = 0) ending bits =
  let p = plan ending bits in
  pk_stim ?pins ?bectl ?shctl ?extra ?cfg_x ?vs ~len:(len_of p + len_x) (fw ?pre ?in_loop ?mid ?after_end ?outb ending bits)

(* a host WCFG of BE_PINS of core 0 at counter c (DIAG runs) *)
let hw c d = [ (c, B.wcfg 0 0x13 d) ]

(* the generic CRC phase run (PKTX-050): PKT_MODE 0, TX_EN and CRC_EN, CRC5 parameters; 8 bits by the loop (bit k at
   tick k: the first OUTB emits at the first tick >= its retire + 1, isa 6.5.1), OUTCRC 5 latched at tick 8: the CRC
   phase is ticks 8..12 (isa 6.5.4); the WCFG PKT_MODE 0 -> 1 at tick 9 + 10 *)
let gcrc_words = [ w_ldi_osr 0x5A; w_ldi_x 8; w_outb; w_wait; w_djnz 2; w_outcrc5; w_wait; w_wait; w_park ]
let c_gcrc = tk 9 + 10

let s_hgcrc =
  pk_stim ~pins:0x14 ~bectl:0x11 ~shctl:0x1400 ~cfg_x:[ (0x09, 0x05); (0x0A, 0x1F) ] ~extra:(hw c_gcrc 0x34) ~len:(tk 20 + 60)
    gcrc_words

let c_sync = tk 2 + 10
let c_data = tk 10 + 10
let c_eop = tk 16 + 10
let c_rel = tk 18 + 10
let c_abort = tk (p_late.abort + 2) + 10
let c_pcrc = tk (p_d0.body - 4) + 10
let c_diff = tk 10 + 10
let c_txoff = tk 10 + 5
let c_txoff2 = tk 17 + 10

(* ===== round 2 stimuli (W7-C2a, 2026-12-07) ===== *)
(* item 1, PKTX-016 in a generic frame. t-gstart: the generic CRC run of t-h-gcrc (PKT_MODE 0, TX_EN, CRC_EN, CRC5
   parameters; bit k at tick k, OUTCRC 5 retiring in tk 7 + 3 and latched at tick 8: CRC phase ticks 8..12, TX_PH 3,
   engine-owned (isa 6.5.2 table), so no WAIT TICK can follow them); NOPs so that CTL PKT_TX_START retires in tk 8 + 10
   and is applied at tick 9 inside the CRC phase (discarded with PKT_MODE 0, PKTX-018, isa L4403) *)
let gstart_nops = tk 8 + 6 - tk 7
let gstart_words =
  [ w_ldi_osr 0x5A; w_ldi_x 8; w_outb; w_wait; w_djnz 2; w_outcrc5 ] @ List.init gstart_nops (fun _ -> w_nop) @ [ w_start; w_park ]
let gcrc_cfg = [ (0x09, 0x05); (0x0A, 0x1F) ]
let s_gstart = pk_stim ~pins:0x14 ~bectl:0x11 ~shctl:0x1400 ~cfg_x:gcrc_cfg ~len:(tk 20 + 60) gstart_words

(* the host-error rows that are tick rows: the WCFG of BE_PINS in the cycle of a tick of core 0 *)
let s_hgtick = pk_stim ~pins:0x14 ~bectl:0x11 ~shctl:0x1400 ~cfg_x:gcrc_cfg ~extra:(hw (tk 9) 0x34) ~len:(tk 20 + 60) gcrc_words
let d0_bits = Pusb.byte_bits 0xC3 @ Pusb.bytes_bits [ 0; 1; 2; 3 ]

(* item 4: t-stray with a host WCFG BE_CTL 0x0002 (TX_EN 0, RX_EN 1) at counter 410, after the OUTB (retiring in 403)
   loaded TXHOLD with TX_EN 1; TX_EN 0 from 411 (isa 2.15 "next cycle"); the s0 tick (tk 0 = 434) is a receive slot of
   the IDLE phase, which discards the valid TXHOLD whatever TX_EN holds (isa 6.12.5 L5414-L5416, L4664-L4665) *)
let s_stray0 = pk_stim ~len:(tk 4) ~extra:[ (410, B.wcfg 0 0x08 0x0002) ] [ w_ldi_osr 1; w_outb; w_outcrc5; w_park ]

(* item 5. Host lines: batch b18-pkrx's line model (R.mk, 33.333 cycles per bit; V(c) = the line state of cycle c; e =
   the close cycle, the first J after the EOP's SE0) or Pusb's at 26.667 cycles per bit (40 MHz). The schedule after
   an anchor in d: x_k = d + ceil((H + k NCO_PER) / 256) (isa 7.5.3). *)
let xk ~h ~p d k = d + cdiv (h + (k * p)) 256
let din = Pusb.byte_bits 0xC3 @ Pusb.byte_bits 0x12 @ Pusb.byte_bits 0x34
let p_din = plan End din
let p_nak = plan End (Pusb.byte_bits 0x5A)
let p_stall = plan End (Pusb.byte_bits 0x1E)

(* fw_usb (B18_pkrx.fw_usb: the 106 words of fw/usb/usb_device.s, isa 6.14.3's test firmware, ruling W6-22 (6)) on core
   0 with the configuration of its .config records (pk-u of b18-pkrx: VPIN_IN 0x0065, line on V bits 5 and 6, T_CFG k_T
   2, NCO_H = 3 NCO_PER - 1024, NCO_CTL 0x10), Y = 5, START 380 *)
let usb_cfg ~nper ~h ~se0 =
  [ (0x11, 0x0065); (0x13, 0x0034); (0x08, 0x0007); (0x00, 0x1C00); (0x01, 0x0002); (0x02, nper); (0x03, 0x0000);
    (0x04, h); (0x05, 0x0000); (0x06, 0x0010); (0x14, se0); (0x0E, 0x0000) ]

let usb_stim ?(nper = 0x2155) ?(h = 0x5FFF) ?(se0 = 22) ~len ~vs host =
  stim ~len ~vs (prog 0 0 256 R.fw_usb @ cfgs 0 362 (usb_cfg ~nper ~h ~se0) @ [ (374, B.wreg 0 1 5); (380, B.ctrl 0 1) ] @ host)

(* the IN data of isa 6.14.3 L5790-L5793: header 24 bits (PID + 2 bytes), word 1 {byte0, PID} = 0x12C3, word 2 {byte2,
   byte1} = 0x0034; then EV5 *)
let in_push = [ (390, B.push 0 0x0018); (391, B.push 0 0x12C3); (392, B.push 0 0x0034) ]
let u_vs ln c = R.vs_of ln c lsl 5

(* t-in-ack (PKTX-042, 029): IN addr 5 endp 0 from 600; the device sends DATA0 [12 34] from s0 = x_0 (d = e + 1), its
   release slot x_rel; the host ACK starts 2 bit times (67 cycles) after the release slot. The ACK closes in e_a; the
   firmware's `WAIT PKTEOP,TR,ANC` (0x60) is met in e_a + 1 (its slot skipped), then JMP !CRCOK, MOV X,PIDREG,
   XOR #0xD2, JMP !XZ (1 cycle each) and EVTS EV1 (0x66) retires in e_a + 6 *)
let ia_ln = Array.make 6000 R.J
let ia_t = R.mk ia_ln 600 (R.tok 0x69 5 0)
let ia_d = ia_t.R.e + 1
let ia_xr = xk ~h:0x5FFF ~p:0x2155 ia_d p_din.rel
let ia_a = R.mk ia_ln (ia_xr + 67) (R.hs 0xD2)
let s_in_ack = usb_stim ~len:(ia_a.R.e + 200) ~vs:(u_vs ia_ln) (in_push @ [ (393, B.wevt ~set:0x20 ~clr:0) ])

(* t-in-noack (PKTX-043): no ACK. After CTL PKT_TX_END and CLR_OSR, WAIT TICK (0x5E) is released by the first
   delivered tick after the release slot, x_(rel+1) (the PCRC, EOP and release ticks are engine-owned, isa 6.5.2 table;
   the next is an IDLE-phase receive slot on J), LDI TR #334 in x + 2, the WAIT PKTEOP issues in w = x + 3 and times
   out after 334 * 2^2 = 1336 cycles (isa 3.5.3: retires on the timeout path in w + 1335), its slot JMP 0x68 in w + 1336,
   EVTS EV2 in w + 1337 *)
let in_ln = Array.make 6000 R.J
let in_t = R.mk in_ln 600 (R.tok 0x69 5 0)
let in_d = in_t.R.e + 1
let in_w = xk ~h:0x5FFF ~p:0x2155 in_d (p_din.rel + 1) + 3
let in_ev2 = in_w + (334 * 4) + 1
let s_in_noack = usb_stim ~len:(in_ev2 + 200) ~vs:(u_vs in_ln) (in_push @ [ (393, B.wevt ~set:0x20 ~clr:0) ])

(* t-in-nak (PKTX-044, 026): EV5 and EV7 clear: NAK from s0 = x_0; t-in-stall (PKTX-045): the IN data pushed and EV5
   and EV7 set (0xA0): STALL. The handshake's release slot is x_rel *)
let nk_ln = Array.make 4000 R.J
let nk_t = R.mk nk_ln 600 (R.tok 0x69 5 0)
let nk_d = nk_t.R.e + 1
let nk_rel = xk ~h:0x5FFF ~p:0x2155 nk_d p_nak.rel
let st_rel = xk ~h:0x5FFF ~p:0x2155 nk_d p_stall.rel
let s_in_nak = usb_stim ~len:(nk_rel + 300) ~vs:(u_vs nk_ln) []
let s_in_stall = usb_stim ~len:(st_rel + 300) ~vs:(u_vs nk_ln) (in_push @ [ (393, B.wevt ~set:0xA0 ~clr:0) ])

(* t-in-nak40 (PKTX-026 at 40 MHz, 044): NCO_PER 0x1AAB, H 0x4C01, SE0_MIN 18 (isa 6.14.2 table, 6.13.2 table); the
   host line at 26.667 cycles per bit (Pusb) *)
let n40_states = Pusb.packet_states (R.tok 0x69 5 0)
let n40_e = Pusb.close_cycle ~t0:600 ~p:26.667 n40_states
let n40_d = n40_e + 1
let n40_rel = xk ~h:0x4C01 ~p:0x1AAB n40_d p_nak.rel
let n40_v = Pusb.v_of_states ~t0:600 ~p:26.667 ~dp_bit:5 n40_states
let s_in_nak40 = usb_stim ~nper:0x1AAB ~h:0x4C01 ~se0:18 ~len:(n40_rel + 300) ~vs:(fun c -> if c < 2 then 0 else n40_v c) []

(* PKTX-025 (t-tl0..t-tl4): core 0 receives an IN token (from 500) and replies ACK: CTL CLR_PKT, LDI TR #2047, WAIT
   PKTEOP,TR,ANC (met in d = e + 1, its slot PARK skipped), k x WAIT TICK, CTL PKT_TX_START, the ACK loop. NCO_H 0x5FFF.
   The k WAIT TICKs are released by x_0 .. x_(k-1) (IDLE-phase receive slots on J: delivered); the CTL retires in
   x_(k-1) + 2 (k >= 1; d + 1 for k = 0) and is applied at x_k: s0 = x_k, label k *)
let tl_ln = Array.make 4000 R.J
let tl_t = R.mk tl_ln 500 (R.tok 0x69 5 0)
let tl_d = tl_t.R.e + 1
let tl_s0 k = xk ~h:0x5FFF ~p:0x2155 tl_d k
let tl_cfg = [ (0x06, 0x0010); (0x04, 0x5FFF); (0x05, 0x0000); (0x14, 22) ]

let s_tl k =
  mk ~cfg_x:tl_cfg ~vs:(R.vs_of tl_ln) ~len_x:(tl_s0 k - s_at + 200)
    ~pre:([ w_ldi_tr 2047; w_clr_pkt; w_wait_pkteop; w_park ] @ List.init k (fun _ -> w_wait) @ [ w_start ]) End ack

(* PKTX-040 / 041 (t-wj50, t-wj40): CTL CLR_PKT, WAIT SE0 (met in the token EOP's SE0), WAIT J,ANC (met in the close
   cycle e: d = e), CTL PKT_TX_START, the ACK loop. H = 3 NCO_PER - 3 * 256: 0x60FF (NCO_PER 0x2155), 0x4D01 (0x1AAB,
   the host line at 26.667, SE0_MIN 18). s0 = e + ceil(H / 256) = e + 1 + ceil((3 NCO_PER - 1024) / 256) *)
let wj_pre = [ w_clr_pkt; w_wait_se0; w_wait_j_anc; w_start ]
let wj50_s0 = tl_t.R.e + 1 + cdiv ((3 * 0x2155) - 1024) 256
let s_wj50 =
  mk ~cfg_x:[ (0x06, 0x0010); (0x04, 0x60FF); (0x05, 0x0000); (0x14, 22) ] ~vs:(R.vs_of tl_ln) ~len_x:(wj50_s0 - s_at + 200)
    ~pre:wj_pre End ack
let w40_v = Pusb.v_of_states ~t0:600 ~p:26.667 n40_states
let wj40_s0 = n40_e + 1 + cdiv ((3 * 0x1AAB) - 1024) 256
let s_wj40 =
  mk ~cfg_x:[ (0x02, 0x1AAB); (0x06, 0x0010); (0x04, 0x4D01); (0x05, 0x0000); (0x14, 18) ]
    ~vs:(fun c -> if c < 2 then 0 else w40_v c) ~len_x:(wj40_s0 - s_at + 200) ~pre:wj_pre End ack

(* the k-th tick (k = 0: the first) of tk at or after cycle x *)
let nth_tick (tkv : bool array) x k =
  let n = Array.length tkv in
  let rec go t c = if t >= n then -1000 else if tkv.(t) then (if c = k then t else go (t + 1) (c + 1)) else go (t + 1) c in
  go (max x 0) 0

(* PKTX-027 (t-mask): core 0 (RX_EN, NCO_CTL 0x70: the re-phase model of R.ticks, CLKREC_ADV 7) receives DATA0 with
   no payload from 600 and sends ACK: LDI TR #n, DELAY (clock units, k_T 0: the slot CTL PKT_TX_START runs in 403 + n,
   isa 3.5.3), the ACK loop. n: the CTL retires near the payload's bit 12 (RX_PH PAYLOAD), with no tick of core 0 in
   the 4 cycles up to it and none in the 3 after it. s0 = the first tick after the CTL (the ticks of R.ticks, re-phased
   by the line up to s0); from s0 no re-phase (isa 6.13.7), so the release slot is the rel-th tick after s0 of the
   masked schedule. The host EOP (e) falls between s0 and the release slot. *)
let m_ln = Array.make 4000 R.J
let m_p = R.mk m_ln 600 (R.dat 0xC3 [])
let m_tk0 = R.ticks m_ln 401
let m_free tkv c = R.next_tick tkv (c - 3) > c && R.next_tick tkv (c + 1) - (c + 1) >= 4
let m_n =
  let rec go n = if n >= 2047 then 2047 else if m_free m_tk0 (403 + n) then n else go (n + 1) in
  go (R.sstart m_p.R.t0 (R.ai m_p.R.dpos 12) - 403)
let m_s0 = R.next_tick m_tk0 (403 + m_n + 1)
let m_tk = R.ticks ~rx:(fun t -> t < m_s0) m_ln 401
let m_xr = nth_tick m_tk m_s0 p_ack.rel
let s_mask =
  mk ~cfg_x:[ (0x06, 0x0070); (0x14, 22) ] ~vs:(R.vs_of m_ln) ~len_x:(m_xr - s_at + 200) ~pre:[ w_ldi_tr m_n; w_delay; w_start ]
    End ack

(* PKTX-028 (t-eop-s0): DATA0 (the first of: no payload, or one byte 0..255) whose last data state is J, then SE0 up
   to e = the first tick of core 0 at or after 30 cycles of SE0 (R.ticks; no J/K change from the last data state
   through e, so no re-phase and no suppression there, isa 6.13.2), J from e: e would be a valid EOP cycle. The CTL
   PKT_TX_START retires in e - 16 (the tick before e is about 33 cycles earlier): s0 = e *)
let q_ok b = R.last_lv (Pusb.stuff (Pusb.sync @ b)) = 0
let q_bits =
  let rec go k = if k > 255 then R.dat 0xC3 [] else if q_ok (R.dat 0xC3 [ k ]) then R.dat 0xC3 [ k ] else go (k + 1) in
  if q_ok (R.dat 0xC3 []) then R.dat 0xC3 [] else go 0
let q_ln = Array.make 4000 R.J
let q_p = R.mk ~eop:[] q_ln 600 q_bits
let q_tk = R.ticks q_ln 401
let q_e = R.next_tick q_tk (q_p.R.dend + 30)
let () = R.fill q_ln q_p.R.dend q_e R.Z
let q_n = q_e - 16 - 403
let s_eop_s0 =
  mk ~cfg_x:[ (0x06, 0x0070); (0x14, 22) ] ~vs:(R.vs_of q_ln) ~len_x:(q_e - s_at + 200) ~pre:[ w_ldi_tr q_n; w_delay; w_start ]
    End ack

(* PKTX-014 / 035 / 036 (t-own-ack, t-own-d12, t-own-mid): core 0 sends (NoEnd: the underrun abort follows the last bit); chip OSEL_UIO_A
   0x0021 drives uio0 from core 0 vp0 (VP_A) and uio1 from vp1 (VP_B) (isa 2.15.4 code 1 + 4n + k); core 1 receives on
   inputs 5 and 6 (uio0, uio1: VPIN_IN 0x0065, the receive configuration of b18-pkrx's rxc), PARK, started at 310.
   V = 0x42 (J on inputs 0/1 and 5/6, V[4] = 0: LISTEN not active). Core 1 sees core 0's pins 2 cycles after the pin
   (RB_OUT(c) = uio_out(c - 2), SD(c) = PPOE(c - 2), isa L391-L404): the abort's J (slot ab + 9, pin from tk(ab+9) + 1)
   from tk(ab + 9) + 3 = the close cycle e *)
let own_rx = R.rxc ~ins:0x0065 ()
let s_own bits =
  mk ~vs:(fun c -> if c < 2 then 0 else 0x42) ~len_x:100
    ~extra:(cfgs 1 300 own_rx @ prog 1 0 308 [ w_park ] @ [ (309, B.wcfg 3 0x03 0x0021); (310, B.ctrl 1 1) ]) NoEnd bits
let own_e bits = tk ((plan NoEnd bits).abort + 9) + 3
let own_mid = Pusb.byte_bits 0xC3 @ Pusb.byte_bits 0x00 @ [ 0; 1 ]

(* PKTX-037 (t-tdelay): T_CFG 0x10 (T_SRC 1, tick units); LDI TR #3, CTL PKT_TX_START (403: s0 = tk 0), DELAY (issue
   404), NOP (its slot), PARK. No OUTB: the first DATA tick s8 aborts (isa 6.12.4): SYNC s0..s7, ABORT s8..s14, EOP
   s15..s17, RELEASE s18, all engine-owned; s19, s20, s21 are delivered (IDLE receive slots on J): the DELAY retires on
   its timeout path in tk 21 + 1 *)
let s_tdelay = pk_stim ~cfg_x:[ (0x01, 0x0010) ] ~len:(tk 30) [ w_ldi_tr 3; w_start; w_delay; w_nop; w_park ]

(* PKTX-038 (t-endtick): START, ACK bits 0..6 by the loop (bit k emitted at s(8+k)), OUTB bit 7 in tk 14 + 3, NOPs, CTL
   PKT_TX_END retiring in tk 15, the cycle of the tick that emits bit 7 *)
let et_nops = tk 15 - tk 14 - 4
let s_endtick =
  pk_stim ~len:(tk 24 + 60)
    ([ w_start; w_ldi_osr 0xD2; w_ldi_x 7; w_outb; w_wait; w_djnz 3; w_outb ] @ List.init et_nops (fun _ -> w_nop)
     @ [ w_end; w_clr_osr; w_wait; w_park ])

(* PKTX-039 (t-gen-setup, t-gen-d0): BE_CTL 0x1B (TX_EN, RX_EN, STUFF_EN, CRC_EN; NRZI_EN 0), CRC_POLY 0x07, BE_FMT 0x1C2 *)
let gen_cfg = [ (0x09, 0x07); (0x0D, 0x1C2) ]
let setup_bits = Pusb.byte_bits 0x2D @ bits_of "10101000111"

let stims2 =
  [ ("t-gstart", s_gstart); ("t-block-vp2", mk ~pins:0x3E ~shctl:0x0400 ~outb:w_outb2 Block d12);
    ("t-late-vp2", mk ~pins:0x3E ~outb:w_outb2 NoEnd d12); ("t-h-dtick", mk ~extra:(hw (tk 10) 0x14) End ack);
    ("t-h-dtick46", mk ~extra:(hw (tk 10) 0x24) End ack); ("t-h-ptick", mk ~extra:(hw (tk (p_d0.body - 4)) 0x14) End d0_bits);
    ("t-h-gtick", s_hgtick); ("t-stray-txen0", s_stray0);
    ("t-own-ack", s_own ack); ("t-own-d12", s_own d12); ("t-own-mid", s_own own_mid);
    ("t-tl0", s_tl 0); ("t-tl1", s_tl 1); ("t-tl2", s_tl 2); ("t-tl3", s_tl 3); ("t-tl4", s_tl 4);
    ("t-in-ack", s_in_ack); ("t-in-noack", s_in_noack); ("t-in-nak", s_in_nak); ("t-in-stall", s_in_stall);
    ("t-in-nak40", s_in_nak40); ("t-wj50", s_wj50); ("t-wj40", s_wj40); ("t-mask", s_mask); ("t-eop-s0", s_eop_s0);
    ("t-tdelay", s_tdelay); ("t-endtick", s_endtick);
    ("t-gen-setup", mk ~bectl:0x1B ~cfg_x:gen_cfg End setup_bits); ("t-gen-d0", mk ~bectl:0x1B ~cfg_x:gen_cfg End d0_bits) ]

let asm_lines = asm_lines0 @ [ (sp "LDI TR, #%d" m_n, w_ldi_tr m_n); (sp "LDI TR, #%d" q_n, w_ldi_tr q_n) ]

let stims =
  [ ("t-ack", mk ~shctl:0x0000 End ack) ]
  @ List.map (fun (n, b) -> (n, mk End b)) vec_stims
  @ [ ("t-pre", mk End pre_bits); ("t-crcstuff", mk End d_cs); ("t-pidstuff", mk End pidstuff); ("t-markf", mk MarkF d5a);
      ("t-short", mk End short4); ("t-late", mk NoEnd d12); ("t-nsu", mk Under d12); ("t-block", mk ~shctl:0x0400 Block d12);
      ("t-restart", mk ~in_loop:[ w_start ] End ack); ("t-endsync", mk ~pre:[ w_start; w_end ] NoEnd ack);
      ("t-pm0", pk_stim ~pins:0x14 ~len:(tk 4) [ w_start; w_park ]);
      ("t-txen0", pk_stim ~bectl:0x02 ~len:(tk 4) [ w_start; w_park ]);
      ("t-pm0e", pk_stim ~pins:0x14 ~bectl:0x01 ~len:(tk 4) [ w_ldi_osr 1; w_outb; w_end; w_park ]);
      ("t-stray", pk_stim ~len:(tk 4) [ w_ldi_osr 1; w_outb; w_outcrc5; w_park ]);
      ("t-txoff", mk ~extra:[ (c_txoff, B.wcfg 0 0x08 0x0002) ] End ack);
      ("t-txoff2", mk ~extra:[ (c_txoff2, B.wcfg 0 0x08 0x0002) ] End ack); ("t-se", mk ~pins:0x24 End ack);
      ("t-ber", mk ~in_loop:[ w_be_reset ] End ack); ("t-stuffab", mk NoEnd stuffab); ("t-uf", mk UnderF d12);
      ("t-shortab", mk NoEnd short4);
      ("t-h-sync", mk ~extra:(hw c_sync 0x14) End ack); ("t-h-data", mk ~extra:(hw c_data 0x14) End ack);
      ("t-h-eop", mk ~extra:(hw c_eop 0x14) End ack); ("t-h-rel", mk ~extra:(hw c_rel 0x14) End ack);
      ("t-h-abort", mk ~extra:(hw c_abort 0x14) NoEnd d12);
      ("t-h-pcrc", mk ~extra:(hw c_pcrc 0x14) End (Pusb.byte_bits 0xC3 @ Pusb.bytes_bits [ 0; 1; 2; 3 ]));
      ("t-h-diff10", mk ~extra:(hw c_diff 0x24) End ack); ("t-h-diff01", mk ~pins:0x24 ~extra:(hw c_diff 0x34) End ack);
      ("t-h-gcrc", s_hgcrc);
      ("t-oc-data", mk ~mid:[ w_outcrc5 ] End d12);
      ("t-oc-pcrc", mk ~after_end:(List.init 40 (fun _ -> w_nop) @ [ w_outcrc5 ]) End d12) ]
  @ stims2

(* ---- expectations (README P.5): rows from the plan above and the stimulus, not from a run ---- *)
let f k = P.First (rt k)
let fc c = P.First (row c)
let never = P.Never

let expects : P.expect list =
  [ ex "t-ack" "PKTX-001" "-" (f 7); ex "t-ack" "PKTX-002" "-" (f 8);
    ex "t-ack" "PKTX-003" "-" (fc (tk 20 + 1)); ex "t-ack" "PKTX-004" "handshake" (f p_ack.first_se0);
    ex "t-ack" "PKTX-006" "-" (f p_ack.rel) ]
  @ List.map (fun (l, pid, fl, _) -> ex ("t-v-" ^ l) "PKTX-005" l (f ((plan End (Pusb.byte_bits pid @ fl)).rel))) vectors
  @ [ ex "t-v-setup" "PKTX-004" "token" (f (plan End (Pusb.byte_bits 0x2D @ bits_of "10101000111")).first_se0);
      ex "t-v-data0-00010203" "PKTX-004" "data" (f p_d0.first_se0);
      ex "t-pre" "PKTX-004" "special" (f (plan End pre_bits).first_se0);
      ex "t-pre" "PKTX-008" "-" (f (plan End pre_bits).first_se0);
      ex "t-crcstuff" "PKTX-007" "-" (if crcstuff_byte >= 0 then f (plan End d_cs).first_se0 else never);
      ex "t-pidstuff" "PKTX-009" "-" (f 13);
      ex "t-markf" "PKTX-010" "-" (if stuff_after_last (Pusb.sync @ d5a) then never else f (List.length (Pusb.stuff (Pusb.sync @ d5a))));
      ex "t-short" "PKTX-011" "-" (f (plan End short4).first_se0);
      ex "t-late" "PKTX-012" "-" (f (p_late.rel)); ex "t-late" "PKTX-013" "-" never; ex "t-late" "PKTX-015" "-" never;
      ex "t-nsu" "PKTX-013" "-" (f ((plan Under d12).rel)); ex "t-nsu" "PKTX-012" "-" never; ex "t-nsu" "PKTX-015" "-" never;
      ex "t-block" "PKTX-015" "-" (f ((plan Block d12).rel)); ex "t-block" "PKTX-012" "-" never; ex "t-block" "PKTX-013" "-" never;
      ex "t-restart" "PKTX-016" "-" (f 9);
      ex "t-endsync" "PKTX-017" "-" (f 0);
      ex "t-pm0" "PKTX-018" "-" (f 0); ex "t-txen0" "PKTX-019" "-" (f 0);
      ex "t-pm0e" "PKTX-020" "-" (fc (s_at + 4)); ex "t-pm0e" "PKTX-010" "-" never;
      ex "t-stray" "PKTX-021" "-" (f 0); ex "t-stray" "PKTX-022" "-" (f 0); ex "t-stray" "PKTX-020" "-" never;
      ex "t-txoff" "PKTX-023" "-" (f (plan NoEnd [ 0; 1; 0; 0 ]).rel); ex "t-txoff2" "PKTX-023" "-" (f p_ack.rel); ex "t-se" "PKTX-024" "-" (f (p_ack.rel));
      ex "t-ber" "PKTX-030" "-" (f 9);
      ex "t-stuffab" "PKTX-032" "-" (f (plan NoEnd stuffab).abort);
      ex "t-uf" "PKTX-033" "-" (f (plan UnderF d12).abort);
      ex "t-shortab" "PKTX-034" "-" (f (plan NoEnd short4).abort);
      ex "t-h-sync" "PKTX-031" "SYNC" (fc c_sync); ex "t-h-data" "PKTX-031" "DATA" (fc c_data);
      ex "t-h-eop" "PKTX-031" "EOP" (fc c_eop); ex "t-h-rel" "PKTX-031" "RELEASE" (fc c_rel);
      ex "t-h-abort" "PKTX-031" "ABORT" (fc c_abort);
      ex "t-h-pcrc" "PKTX-049" "-" (fc c_pcrc); ex "t-h-pcrc" "PKTX-031" "DATA" never;
      ex "t-h-diff10" "PKTX-046" "1to0" (fc c_diff); ex "t-h-diff01" "PKTX-046" "0to1" (fc c_diff);
      ex "t-h-gcrc" "PKTX-050" "-" (fc c_gcrc);
      ex "t-oc-data" "PKTX-051" "DATA" (f (p_d12.rel + 1)); ex "t-oc-pcrc" "PKTX-051" "PCRC" (f (p_d12.rel + 1)) ]
  @ List.map (fun b -> ex "t-ack" b "-" never)
      [ "PKTX-007"; "PKTX-008"; "PKTX-009"; "PKTX-010"; "PKTX-011"; "PKTX-012"; "PKTX-016"; "PKTX-017"; "PKTX-022";
        "PKTX-023"; "PKTX-024"; "PKTX-030"; "PKTX-034" ]
  @ [ ex "t-ack" "PKTX-051" "DATA" never; ex "t-ack" "PKTX-051" "PCRC" never ]

(* ---- round 2 expectations (README P.5; rows from the stimuli above and the isa lines cited there) ---- *)
let expects2 : P.expect list =
  [ ex "t-gstart" "PKTX-016" "-" never;
    ex "t-block-vp2" "PKTX-015" "-" (f (plan Block d12).rel); ex "t-block-vp2" "PKTX-012" "-" never;
    ex "t-block-vp2" "PKTX-013" "-" never;
    ex "t-late-vp2" "PKTX-012" "-" (f p_late.rel); ex "t-late-vp2" "PKTX-015" "-" never;
    ex "t-h-dtick" "PKTX-031" "DATA" never; ex "t-h-dtick46" "PKTX-046" "1to0" never; ex "t-h-ptick" "PKTX-049" "-" never;
    ex "t-h-gtick" "PKTX-050" "-" never;
    ex "t-stray-txen0" "PKTX-022" "-" (f 0);
    ex "t-own-ack" "PKTX-014" "-" (fc (own_e ack)); ex "t-own-ack" "PKTX-035" "-" never; ex "t-own-ack" "PKTX-036" "-" never;
    ex "t-own-d12" "PKTX-035" "-" (fc (own_e d12)); ex "t-own-d12" "PKTX-014" "-" never; ex "t-own-d12" "PKTX-036" "-" never;
    ex "t-own-mid" "PKTX-036" "-" (fc (own_e own_mid)); ex "t-own-mid" "PKTX-035" "-" never;
    ex "t-own-mid" "PKTX-014" "-" never ]
  @ List.map (fun k -> ex (sp "t-tl%d" k) "PKTX-025" (string_of_int k) (fc (tl_s0 k))) [ 0; 1; 2; 3; 4 ]
  @ [ ex "t-tl0" "PKTX-026" "-" (fc (tl_s0 0)); ex "t-tl1" "PKTX-026" "-" never; ex "t-tl1" "PKTX-025" "0" never;
      ex "t-in-nak" "PKTX-026" "-" (fc (xk ~h:0x5FFF ~p:0x2155 nk_d 0)); ex "t-in-nak" "PKTX-044" "-" (fc nk_rel);
      ex "t-in-nak" "PKTX-045" "-" never;
      ex "t-in-nak40" "PKTX-026" "-" (fc (xk ~h:0x4C01 ~p:0x1AAB n40_d 0)); ex "t-in-nak40" "PKTX-044" "-" (fc n40_rel);
      ex "t-in-stall" "PKTX-045" "-" (fc st_rel); ex "t-in-stall" "PKTX-044" "-" never; ex "t-in-stall" "PKTX-042" "-" never;
      ex "t-in-ack" "PKTX-042" "-" (fc (ia_a.R.e + 6)); ex "t-in-ack" "PKTX-029" "-" (fc ia_a.R.e);
      ex "t-in-ack" "PKTX-043" "-" never;
      ex "t-in-noack" "PKTX-043" "-" (fc in_ev2); ex "t-in-noack" "PKTX-042" "-" never;
      ex "t-wj50" "PKTX-040" "-" (fc wj50_s0); ex "t-wj50" "PKTX-041" "-" never; ex "t-wj50" "PKTX-026" "-" never;
      ex "t-wj40" "PKTX-041" "-" (fc wj40_s0); ex "t-wj40" "PKTX-040" "-" never;
      ex "t-mask" "PKTX-027" "-" (if m_s0 < m_p.R.e && m_p.R.e <= m_xr then fc m_xr else never);
      ex "t-eop-s0" "PKTX-028" "-" (fc q_e); ex "t-eop-s0" "PKTX-027" "-" never;
      ex "t-tdelay" "PKTX-037" "-" (fc (tk 21 + 1)); ex "t-endtick" "PKTX-038" "-" (f 15);
      ex "t-gen-setup" "PKTX-039" "-" (f (plan End setup_bits).rel); ex "t-gen-d0" "PKTX-039" "-" (f p_d0.rel);
      ex "t-ack" "PKTX-038" "-" never; ex "t-ack" "PKTX-027" "-" never; ex "t-ack" "PKTX-028" "-" never;
      ex "t-ack" "PKTX-029" "-" never; ex "t-ack" "PKTX-039" "-" never ]

(* ---- plants (README P.6) ---- *)
let plants : P.plant list =
  [ { P.plant = "pktx001-jk-swapped"; target = "PKTX-001"; wrong = p001_with [| 1; 2; 1; 2; 1; 2; 1; 1 |] };
    { P.plant = "pktx003-release-s20"; target = "PKTX-003"; wrong = p003_with ~rel_k:20 };
    { P.plant = "pktx005-crc-lsb-first"; target = "PKTX-005"; wrong = p005_with ~crc_rev:true };
    { P.plant = "pktx012-at-trigger"; target = "PKTX-012"; wrong = p_abort_with ~lit:false ~at_trigger:true Late };
    { P.plant = "pktx016-no-effect-unchecked"; target = "PKTX-016"; wrong = p016_with ~pm:true ~loose:true };
    (* round 2 (W7-C2a): round 1's readings of the changed bins, and misreadings of new ones; round 1's
       pktx031-phase-after (dead only through an X export) is replaced by pktx031-pcrc-as-data *)
    { P.plant = "pktx012-literal-c400"; target = "PKTX-012"; wrong = p_abort_with ~lit:true ~at_trigger:false Late };
    { P.plant = "pktx016-no-pktmode"; target = "PKTX-016"; wrong = p016_with ~pm:false ~loose:false };
    { P.plant = "pktx031-tick-row"; target = "PKTX-031"; wrong = p031_with ~tickrow:true ~pcrc_data:false };
    { P.plant = "pktx031-pcrc-as-data"; target = "PKTX-031"; wrong = p031_with ~tickrow:false ~pcrc_data:true };
    { P.plant = "pktx046-tick-row"; target = "PKTX-046"; wrong = p046_with ~tickrow:true };
    { P.plant = "pktx049-tick-row"; target = "PKTX-049"; wrong = p049_with ~tickrow:true };
    { P.plant = "pktx050-tick-row"; target = "PKTX-050"; wrong = p050_with ~tickrow:true };
    { P.plant = "pktx025-label-plus1"; target = "PKTX-025"; wrong = p025_with ~off:1 };
    { P.plant = "pktx026-at-anchor"; target = "PKTX-026"; wrong = p026_with ~at_anchor:true };
    { P.plant = "pktx037-owned-counted"; target = "PKTX-037"; wrong = p037_with ~owned_count:true } ]

let predict =
  [ pr "pktx001-jk-swapped" "t-ack" "PKTX-001" "-" (Some (rt 7)) None;
    pr "pktx003-release-s20" "t-ack" "PKTX-003" "-" (Some (row (tk 20 + 1))) None;
    pr "pktx005-crc-lsb-first" "t-v-setup" "PKTX-005" "setup" (Some (rt ((plan End (Pusb.byte_bits 0x2D @ bits_of "10101000111")).rel))) None;
    pr "pktx012-at-trigger" "t-late" "PKTX-012" "-" (Some (rt (p_late.rel))) (Some (rt p_late.abort));
    pr "pktx016-no-effect-unchecked" "t-ack" "PKTX-016" "-" None (Some (rt 0));
    pr "pktx012-literal-c400" "t-block-vp2" "PKTX-012" "-" None (Some (rt (plan Block d12).rel));
    pr "pktx016-no-pktmode" "t-gstart" "PKTX-016" "-" None (Some (rt 9));
    pr "pktx031-tick-row" "t-h-dtick" "PKTX-031" "DATA" None (Some (rt 10));
    pr "pktx031-pcrc-as-data" "t-h-pcrc" "PKTX-031" "DATA" None (Some (row c_pcrc));
    pr "pktx046-tick-row" "t-h-dtick46" "PKTX-046" "1to0" None (Some (rt 10));
    pr "pktx049-tick-row" "t-h-ptick" "PKTX-049" "-" None (Some (rt (p_d0.body - 4)));
    pr "pktx050-tick-row" "t-h-gtick" "PKTX-050" "-" None (Some (rt 9));
    pr "pktx025-label-plus1" "t-tl0" "PKTX-025" "0" (Some (row (tl_s0 0))) None;
    pr "pktx026-at-anchor" "t-tl0" "PKTX-026" "-" (Some (row (tl_s0 0))) (Some (row tl_d));
    pr "pktx037-owned-counted" "t-tdelay" "PKTX-037" "-" (Some (row (tk 21 + 1))) None ]

(* W7-C2a green: the real predicates (red step: run w7c2a-r2 on ef182d3c, docs/plans/w7-c2a/bm-runs.txt) *)
let preds = preds_real
let batch : P.batch = { P.batch = "b22-pktx"; preds; stims; expects = expects @ expects2; plants }
