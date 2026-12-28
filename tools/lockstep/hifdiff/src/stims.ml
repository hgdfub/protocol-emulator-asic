(* tools/lockstep/hifdiff/src/stims.ml: stimuli of the host_if differential bench (W4-I part 2, role 乙, 2026-11-21;
   docs/plans/w4-i/diff/README.md sections 3-4). A builder that emits one cycle at a time (pads, rst_sync,
   environment), frames at A.2.2 timing written here (not Hif_ref.Drive), O7 windows, resets, environment scenarios
   between frames and constrained random environment changes inside them; the directed stimuli d-* and the random
   stimuli r-<seed>; the sets. Byte layouts: isa A.5, A.6, A.9, A.10, A.14. *)
module H = Hifdiff
module SP = Hif_ref.Spi_pins

let sp = Printf.sprintf

(* ------------------------------------------------------------------------------------------------ builder *)

type b = {
  rng : Random.State.t;
  mutable pins : SP.pin list;
  mutable rsts : bool list;
  mutable envs : H.env list;
  mutable n : int;
  mutable cur : H.env;
  mutable o7 : (int * int) list;
  mutable noise : float;                              (* per-cycle probability of a constrained random change *)
  mutable sched : (int * (H.env -> H.env)) list;      (* (absolute cycle, change applied before that cycle) *)
  mutable rst_from : int;
  mutable rst_until : int;
  mutable churn : bool;                               (* README 4.1: d-rword's per-cycle read-map churn *)
  mem : int array;
}

let create seed =
  let rng = Random.State.make [| seed; 0x41F |] in
  let mem = Array.init 512 (fun _ -> Random.State.int rng 0x10000) in
  { rng; pins = []; rsts = []; envs = []; n = 0; cur = H.env0; o7 = []; noise = 0.; sched = []; rst_from = 0;
    rst_until = 0; churn = false; mem }

let ri b k = Random.State.int b.rng k
let rb b = ri b 256
let upd a i v = let a = Array.copy a in a.(i) <- v; a

let readable_ra b =
  match ri b 4 with 0 -> ri b 11 | 1 -> 0x10 + ri b 11 | 2 -> 0x20 + ri b 11 | _ -> 0x30 + ri b 7

let any_ra b = let ra = ri b 64 in if ra = 0x3A || ra = 0x3B then 0x0C else ra

(* a random change allowed in any cycle (README section 3 rule 4) *)
let mutate b (e : H.env) =
  let k = ri b 3 in
  match ri b 18 with
  | 0 -> { e with H.busy = not e.H.busy }
  | 1 -> { e with H.halted = upd e.H.halted k (not e.H.halted.(k)) }
  | 2 -> { e with H.ran = upd e.H.ran k (not e.H.ran.(k)) }
  | 3 -> { e with H.ill = upd e.H.ill k (not e.H.ill.(k)) }
  | 4 -> { e with H.op_rej = not e.H.op_rej }
  | 5 -> { e with H.attn = not e.H.attn }
  | 6 -> { e with H.tx_cnt = upd e.H.tx_cnt k (ri b 9) }
  | 7 -> { e with H.rx_cnt = upd e.H.rx_cnt k (ri b 9) }
  | 8 | 9 -> { e with H.rx_head = upd e.H.rx_head k (ri b 0x10000) }
  | 10 | 11 -> { e with H.rmap = upd e.H.rmap (readable_ra b) (ri b 0x10000) }
  | 12 -> { e with H.rmap = upd e.H.rmap (any_ra b) (ri b 0x10000) }
  | 13 -> ( match e.H.rec_state with 0 -> { e with H.rec_state = 2 } | 1 -> { e with H.rec_state = 3 } | _ -> e)
  | 14 -> { e with H.rec_ovf = not e.H.rec_ovf }
  | 15 -> { e with H.chain_empty = not e.H.chain_empty }
  | 16 ->
    (* REC_WCNT changes only between two cycles with STATE <> 3: this one and the last one emitted *)
    let prev_ok = match b.envs with p :: _ -> p.H.rec_state <> 3 | [] -> true in
    if e.H.rec_state <> 3 && prev_ok then { e with H.rec_wcnt = ri b 513 } else e
  | _ -> e

(* README 4.1 churn (d-rword): every read-map word except 0x3A/0x3B gets high byte + 1 and low byte + 3 (mod 256),
   OVF and CHAIN_EMPTY toggle, REC_WCNT + 1 (mod 513); REC_STAT.STATE is not touched and must not be 3 (rule 4) *)
let churn_env (e : H.env) =
  if e.H.rec_state = 3 then failwith "stims: churn with REC_STAT.STATE 3 (README 4.1)";
  { e with
    H.rmap =
      Array.mapi
        (fun w v -> if w = 0x3A || w = 0x3B then v else ((((v lsr 8) + 1) land 255) lsl 8) lor ((v + 3) land 255))
        e.H.rmap;
    rec_ovf = not e.H.rec_ovf; chain_empty = not e.H.chain_empty; rec_wcnt = (e.H.rec_wcnt + 1) mod 513 }

let emit ?(rst = false) b (pin : SP.pin) =
  ( match b.sched with
    | [] -> ()
    | l ->
      let now, later = List.partition (fun (c, _) -> c <= b.n) l in
      b.sched <- later;
      List.iter (fun (_, f) -> b.cur <- f b.cur) now );
  if b.noise > 0. && Random.State.float b.rng 1.0 < b.noise then b.cur <- mutate b b.cur;
  if b.churn then b.cur <- churn_env b.cur;
  let r = rst || (b.n >= b.rst_from && b.n < b.rst_until) in
  b.pins <- pin :: b.pins;
  b.rsts <- r :: b.rsts;
  b.envs <- b.cur :: b.envs;
  b.n <- b.n + 1

let idle_pin = SP.idle
let idle ?(noisy = false) b k =
  for _ = 1 to k do emit b (if noisy then { idle_pin with SP.mosi = ri b 2 = 0 } else idle_pin) done

let set b f = b.cur <- f b.cur

(* an unconstrained environment change, away from every CS_n edge (README section 3 rule 4) *)
let between b f = idle b 5; set b f; idle b 5

(* REC_STAT.STATE, REC_WCNT and the other recorder fields, in three steps so that REC_WCNT changes with STATE <> 3 *)
let set_rec ?ovf ?ce b ~state ~wcnt =
  idle b 6;
  set b (fun e -> { e with H.rec_state = 0 });
  idle b 1;
  set b (fun e -> { e with H.rec_wcnt = wcnt });
  idle b 1;
  set b (fun e ->
      { e with H.rec_state = state;
               rec_ovf = (match ovf with Some v -> v | None -> e.H.rec_ovf);
               chain_empty = (match ce with Some v -> v | None -> e.H.chain_empty) });
  idle b 5

(* back to the quiet environment of env0 after a noisy section, keeping the read map and the recorder fields (whose
   changes go through [set_rec]) *)
let calm b =
  between b (fun e ->
      { H.env0 with H.rmap = e.H.rmap; rec_state = e.H.rec_state; rec_ovf = e.H.rec_ovf; chain_empty = e.H.chain_empty;
                    rec_wcnt = e.H.rec_wcnt })

(* the stream starts with 3 rst_sync cycles (README section 3 rule 3) *)
let start b = for _ = 1 to 3 do emit ~rst:true b idle_pin done

(* a reset block between frames: 4 idle cycles first, so that the release sees an idle CS_n *)
let reset b k = idle b 4; for _ = 1 to max 1 k do emit ~rst:true b idle_pin done

type timing = { d : int; hi : int; css : int; csh : int; csw : int; jitter : bool; noisy : bool }

let nominal = { d = 8; hi = 4; css = 8; csh = 5; csw = 8; jitter = false; noisy = false }

let rand_tim b =
  let d = 8 + (match ri b 4 with 0 -> ri b 5 | 1 -> (if ri b 4 = 0 then 8 else 0) | _ -> 0) in
  { d; hi = 2 + ri b (d - 3); css = 8 + ri b 5; csh = 4 + ri b 3; csw = 8 + ri b 9; jitter = ri b 2 = 0;
    noisy = ri b 2 = 0 }

let bits_of bytes = List.concat_map (fun x -> List.init 8 (fun i -> (x lsr (7 - i)) land 1 = 1)) bytes

(* One frame: t_CSW idle cycles, then CS_n low from f0 for the bits of [bytes] (then [partial] bits; only the first
   [cut] bits if given), then CS_n goes high at the next emitted cycle. [changes]: (bit, delta, f) applies f from the
   cycle (rise of bit [bit]) + delta; bit -1 = the CS_n fall, bit >= number of bits = the CS_n rise. [reset_at]:
   (bit, delta, k) rst_sync from that cycle for k cycles, extended to 3 cycles after the CS_n rise. [zlen]: CS_n low
   cycles of a frame without bits. Returns the absolute cycles of the rising SCK edges. *)
let frame ?(tim = nominal) ?(changes = []) ?reset_at ?(partial = []) ?cut ?(zlen = 6) b bytes =
  let bits = bits_of bytes @ partial in
  let bits = match cut with Some k -> List.filteri (fun i _ -> i < k) bits | None -> bits in
  let bits = Array.of_list bits in
  let nb = Array.length bits in
  for _ = 1 to max 8 tim.csw do emit b (if tim.noisy then { idle_pin with SP.mosi = ri b 2 = 0 } else idle_pin) done;
  let f0 = b.n in
  let per =
    Array.init nb (fun _ ->
        if tim.jitter then tim.d + (match ri b 10 with 0 -> 8 | 1 | 2 -> ri b 4 | _ -> 0) else max 8 tim.d)
  in
  let hi =
    Array.init nb (fun m -> if tim.jitter then 2 + ri b (per.(m) - 3) else max 2 (min tim.hi (per.(m) - 2)))
  in
  let css = if tim.jitter then max 8 tim.css + ri b 3 else max 8 tim.css in
  let rises = Array.make nb 0 in
  for m = 0 to nb - 1 do rises.(m) <- (if m = 0 then css else rises.(m - 1) + per.(m - 1)) done;
  let len =
    if nb = 0 then max 1 zlen
    else
      let h = hi.(nb - 1) in
      rises.(nb - 1) + max (max 4 tim.csh) (h + 1) + (if tim.jitter then ri b 3 else 0)
  in
  List.iter
    (fun (bit, delta, f) ->
       let rel = if bit < 0 then 0 else if bit < nb then rises.(bit) else len in
       b.sched <- b.sched @ [ (f0 + rel + delta, f) ])
    changes;
  ( match reset_at with
    | Some (bit, delta, k) ->
      let rel = if bit < 0 then 0 else if bit < nb then rises.(bit) else len in
      b.rst_from <- f0 + rel + delta;
      b.rst_until <- max (b.rst_from + max 1 k) (f0 + len + 3)
    | None -> () );
  let protected = Array.make len false in
  Array.iter (fun r -> for o = r - 1 to r + 1 do if o >= 0 && o < len then protected.(o) <- true done) rises;
  let m = ref 0 in
  (* number of falling SCK edges so far = the index of the bit MOSI carries (mode 0) *)
  for o = 0 to len - 1 do
    while !m < nb && rises.(!m) + hi.(!m) <= o do incr m done;
    let sck = !m < nb && o >= rises.(!m) && o < rises.(!m) + hi.(!m) in
    let nat = if nb = 0 then false else bits.(min !m (nb - 1)) in
    let mosi = if tim.noisy && (not protected.(o)) && ri b 4 = 0 then ri b 2 = 0 else nat in
    emit b { SP.sck; cs_n = false; mosi }
  done;
  (* a reset that covers the frame's end: idle rst_sync cycles up to its end *)
  if b.rst_until > b.n then while b.n < b.rst_until do emit b idle_pin done;
  b.rst_from <- 0;
  b.rst_until <- 0;
  Array.map (fun r -> f0 + r) rises

let fr ?tim ?changes ?reset_at ?partial ?cut ?zlen b bytes = ignore (frame ?tim ?changes ?reset_at ?partial ?cut ?zlen b bytes)

(* an O7 window: [pre] idle cycles, SCK high with CS_n high for the cycles of [mosi], [post] idle cycles *)
let o7 ?(pre = 8) ?(post = 8) b (mosi : bool array) =
  for _ = 1 to max 4 pre do emit b idle_pin done;
  let a = b.n in
  Array.iter (fun x -> emit b { SP.sck = true; cs_n = true; mosi = x }) mosi;
  b.o7 <- (a, b.n) :: b.o7;
  for _ = 1 to max 4 post do emit b idle_pin done

(* isa §9.14 host procedure: SCK = 1, wait >= 8, read; then 31 times MOSI = 1, wait >= 8, read, MOSI = 0, wait >= 4 *)
let o7_walk () = Array.concat (Array.make 10 false :: List.concat (List.init 31 (fun _ -> [ Array.make 9 true; Array.make 5 false ])))

let finish b ~name ~seed ~expect =
  idle b 24;
  { H.name; seed; pins = Array.of_list (List.rev b.pins); rst = Array.of_list (List.rev b.rsts);
    env = Array.of_list (List.rev b.envs); rec_mem = b.mem; o7 = List.rev b.o7; expect }

(* ------------------------------------------------------------------------------------------------ commands *)

let xfer_c tt rr = 0x80 lor (tt lsl 4) lor (rr lsl 2)

let legal_xfer =
  List.concat_map (fun tt -> List.filter_map (fun rr -> if tt = 3 && rr = 3 then None else Some (xfer_c tt rr)) [ 0; 1; 2; 3 ]) [ 0; 1; 2; 3 ]

let legal_cmds =
  [ 0x01; 0x02; 0x03; 0x04; 0x05; 0x06; 0x07; 0x08; 0x10; 0x11; 0x12; 0x20; 0x21; 0x22; 0x23; 0x30; 0x31; 0x32; 0x33;
    0x40; 0x50; 0x51; 0x52; 0x53 ] @ legal_xfer

let words b k = List.concat (List.init k (fun _ -> [ rb b; rb b ]))
let w16 v = [ (v lsr 8) land 255; v land 255 ]

(* environment helpers *)
let busy v e = { e with H.busy = v }
let halted n v e = { e with H.halted = upd e.H.halted n v }
let ran n v e = { e with H.ran = upd e.H.ran n v }
let txc n v e = { e with H.tx_cnt = upd e.H.tx_cnt n v }
let rxc n v e = { e with H.rx_cnt = upd e.H.rx_cnt n v }
let head n v e = { e with H.rx_head = upd e.H.rx_head n v }
let state v e = { e with H.rec_state = v }
let ( ++ ) f g e = g (f e)

let nop b = fr b [ 0x01; 0x00 ]
let read b ra k = fr b ([ 0x02; ra; 0x00 ] @ List.concat (List.init k (fun _ -> [ 0; 0 ])))
let hifclr b m = fr b [ 0x04; m ]

(* every RA in the read map that comes from the boundary, plus the unused words (not 0x3A/0x3B) *)
let scramble_rmap b e = { e with H.rmap = Array.init 64 (fun i -> if i = 0x3A || i = 0x3B then e.H.rmap.(i) else ri b 0x10000) }

(* a random environment scenario between frames (unconstrained, README section 3 rule 4) *)
let scene b =
  let state_ = ri b 4 and wcnt = ri b 513 in
  set_rec b ~state:state_ ~wcnt ~ovf:(ri b 3 = 0) ~ce:(ri b 5 <> 0);
  set b (fun e ->
      { e with H.busy = ri b 6 = 0; halted = Array.init 3 (fun _ -> ri b 4 <> 0);
               ran = (if ri b 2 = 0 then [| false; false; false |] else Array.init 3 (fun _ -> ri b 4 = 0));
               ill = Array.init 3 (fun _ -> ri b 10 = 0); op_rej = ri b 7 = 0; attn = ri b 7 = 0;
               tx_cnt = Array.init 3 (fun _ -> ri b 9); rx_cnt = Array.init 3 (fun _ -> ri b 9);
               rx_head = Array.init 3 (fun _ -> ri b 0x10000) });
  if ri b 2 = 0 then set b (scramble_rmap b);
  idle b 5

(* a legal-biased random frame (README section 4) *)
let rand_bytes b =
  let r k = ri b k in
  let nw () = match r 20 with 0 -> 8 + r 8 | 1 | 2 -> 0 | _ -> 1 + r 4 in
  let opt () = if r 3 = 0 then [ rb b ] else [] in
  let c =
    match r 20 with
    | 0 | 1 -> rb b
    | 2 | 3 | 4 -> List.nth legal_xfer (r 15)
    | 5 | 6 -> 0x10 + r 3
    | 7 -> 0x02
    | 8 -> 0x03
    | _ -> List.nth legal_cmds (r 39)
  in
  if not (List.mem c legal_cmds) then c :: List.init (r 4) (fun _ -> rb b)
  else
    match c with
    | 0x01 -> c :: List.init (r 3) (fun _ -> rb b)
    | 0x02 ->
      [ c; (match r 3 with 0 -> 0x38 + r 14 | 1 -> r 0x40 | _ -> rb b); rb b ] @ words b (nw ())
    | 0x03 ->
      let a = match r 4 with 0 -> r 4 | 1 -> 0xFFF0 + r 16 | 2 -> r 520 | _ -> r 0x10000 in
      [ c; a lsr 8; a land 255; rb b ] @ words b (nw ())
    | 0x04 -> [ c; (match r 4 with 0 -> rb b | _ -> let m = r 32 lor (if r 2 = 0 then 0x80 else 0) in if m = 0 then 0x01 else m) ] @ opt ()
    | 0x05 ->
      let r0 = if r 6 = 0 then r 0x10000 else (let v = r 0x1000 in if (v lsr 1) land 3 = 3 then v lxor 2 else v) in
      let r1 =
        match r 6 with
        | 0 -> r 0x10000
        | 1 | 2 -> r 0x200 land 0x1FE
        | _ -> let a = r 13 in let bb = (a + 1 + r 12) mod 13 in 1 lor (a lsl 1) lor (bb lsl 5)
      in
      [ c ] @ w16 r0 @ w16 r1 @ opt ()
    | 0x06 | 0x08 -> c :: opt ()
    | 0x07 -> [ c; rb b; rb b ] @ opt ()
    | 0x10 | 0x11 | 0x12 -> [ c; rb b ] @ words b (nw ())
    | 0x20 | 0x21 | 0x22 | 0x23 -> [ c; (if r 6 = 0 then rb b else r 64) ] @ words b (nw ())
    | 0x30 | 0x31 | 0x32 | 0x33 -> [ c; (if r 5 = 0 then rb b else if c = 0x33 then 1 else 1 + r 6) ] @ opt ()
    | 0x40 -> (if r 6 = 0 then [ c; 0; 0 ] else [ c; rb b; rb b ]) @ opt ()
    | 0x50 | 0x51 | 0x52 | 0x53 -> [ c; (if r 2 = 0 then r 6 else rb b); rb b; rb b ] @ opt ()
    | _ -> [ c; rb b ] @ words b (r 10)

(* ------------------------------------------------------------------------------------------------ directed *)

let d_a14 seed =
  let b = create seed in
  start b; idle b 8; nop b;
  between b (busy true);
  fr b [ 0x01 ];                                                     (* #1 status poll during the scrub *)
  between b (busy false);
  fr b [ 0x01; 0x00 ];                                               (* #2 link check *)
  read b 0x38 2;                                                     (* #3 design ID *)
  hifclr b 0x9F;                                                     (* #4 reset the CRC, clear errors *)
  fr b [ 0x11; 0x10; 0xC6; 0x00; 0x45; 0x10 ];                       (* #5 core 1, pc 0x10 *)
  read b 0x41 1;                                                     (* #6 CRC = 0x90A8 *)
  fr b [ 0x31; 0x01 ];                                               (* #7 START core 1 *)
  fr b [ 0x23; 0x05; 0x00; 0x00 ];                                   (* #8 chip config 0x05 = 0 *)
  between b (txc 0 5 ++ rxc 1 5 ++ head 1 0x1234);
  (* #9: CNT 0x53; the RX head of core 1 changes after each pop (pop at launch + 4) *)
  fr b
    ~changes:(List.init 5 (fun j -> (15 + (16 * j), 7, head 1 (0x2000 + j))))
    ([ 0x84; 0x84 ] @ List.concat (List.init 5 (fun j -> w16 (0xA000 + j))));
  fr b [ 0x13; 0x00 ];                                               (* #10 illegal *)
  between b (halted 0 false);
  fr b [ 0x10; 0x00; 0x12; 0x34 ];                                   (* #11 refused: PROG_REF *)
  between b (halted 0 true);
  fr b [ 0x33; 0x01 ];                                               (* #12 latch clear *)
  read b 0x40 2;
  hifclr b 0x81;
  read b 0x40 2;
  finish b ~name:"d-a14" ~seed
    ~expect:
      [ H.Min_op (0, 2); H.Min_op (1, 1); H.Min_op (2, 2); H.Min_op (3, 3); H.Min_op (4, 5); H.Min_err_set (0, 1);
        H.Min_local ("hifclr", 2); H.Min_illegal 1 ]

let d_read seed =
  let b = create seed in
  start b; idle b 8; nop b;
  for ra = 0 to 255 do
    between b (scramble_rmap b);
    if ra land 15 = 0 then set_rec b ~state:(ri b 4) ~wcnt:(ri b 513) ~ovf:(ri b 2 = 0) ~ce:(ri b 2 = 0);
    fr b ([ 0x02; ra; rb b ] @ words b 2)
  done;
  (* a 260-word burst from 0xF0 with the read map changing every few cycles *)
  b.noise <- 0.08;
  fr b ([ 0x02; 0xF0; 0x00 ] @ words b 260);
  b.noise <- 0.;
  calm b;
  (* HIF_ERR, HIF_CRC, REC_CFG, REC_STAT, REC_WCNT then read back *)
  between b (halted 2 false);
  fr b [ 0x12; 0x00; 0x11; 0x22 ];
  between b (halted 2 true);
  fr b [ 0x12; 0x07; 0xBE; 0xEF ];
  fr b [ 0x05; 0x0A; 0xBD; 0x00; 0x2B ];
  set_rec b ~state:3 ~wcnt:0x1A5 ~ovf:true ~ce:true;
  read b 0x3E 8;
  read b 0x00 0x48;
  (* READ and NOP in BUSY frames *)
  between b (busy true);
  read b 0x40 3;
  fr b [ 0x01 ]; fr b [ 0x01; 0x00 ]; fr b [ 0x01; 0x00; 0x00 ];
  between b (busy false);
  fr b [ 0x01; 0x00; 0x00; 0x00 ];
  finish b ~name:"d-read" ~seed ~expect:[ H.Min_frames 265; H.Min_op (0, 1); H.Min_local ("reccfg", 1); H.Min_err_set (0, 1) ]

let uart_loop = [ 0xC600; 0x4510; 0xC810; 0x8008; 0x4000; 0xC400; 0xC004; 0x4000; 0xC811; 0x4000 ]

let d_wprog seed =
  let b = create seed in
  start b; idle b 8; nop b;
  (* the A.10.2 vectors *)
  hifclr b 0x80; fr b [ 0x10; 0x00; 0x25; 0x00 ]; read b 0x41 1;
  hifclr b 0x80; fr b [ 0x11; 0x10; 0xC6; 0x00; 0x45; 0x10 ]; read b 0x41 1;
  hifclr b 0x80; fr b ([ 0x10; 0x00 ] @ List.concat_map w16 uart_loop); read b 0x41 1;
  fr b ([ 0x12; 0x80 ] @ words b 3);
  (* refused: core not HALTED (PROG_REF), BUSY (BUSY_REF), both (BUSY_REF) *)
  for n = 0 to 2 do
    between b (halted n false);
    fr b ([ 0x10 + n; 0x20 ] @ words b 2);
    between b (halted n true);
    read b 0x40 1;
    hifclr b 0x01
  done;
  between b (busy true);
  fr b ([ 0x10; 0x00 ] @ words b 2);
  between b (halted 1 false);
  fr b ([ 0x11; 0x00 ] @ words b 1);
  between b (busy false ++ halted 1 true);
  read b 0x40 1;
  hifclr b 0x03;
  (* wrap, a long burst, partial words *)
  fr b ([ 0x10; 0xFE ] @ words b 4);
  fr b ([ 0x11; 0x00 ] @ words b 20);
  fr b [ 0x10; 0x05; 0xAA ];
  fr b ~cut:29 [ 0x10; 0x05; 0xAA; 0xBB ];
  fr b ~cut:11 [ 0x10; 0x05 ];
  read b 0x41 1;
  (* HALTED changing after byte 0 *)
  fr b ~changes:[ (9, 0, halted 0 false) ] ([ 0x10; 0x30 ] @ words b 2);
  between b (halted 0 true);
  between b (halted 0 false);
  fr b ~changes:[ (9, 0, halted 0 true) ] ([ 0x10; 0x30 ] @ words b 2);
  hifclr b 0x01;
  (* HALTED changing 0..4 cycles after the pad rise of byte 0's last bit (detected 2 cycles later) *)
  for delta = 0 to 4 do
    between b (halted 0 false);
    fr b ~changes:[ (7, delta, halted 0 true) ] ([ 0x10; 0x40 + delta ] @ words b 1);
    read b 0x40 1;
    hifclr b 0x01
  done;
  read b 0x41 1;
  hifclr b 0x9F;
  finish b ~name:"d-wprog" ~seed
    ~expect:[ H.Min_op (0, 42); H.Min_err_set (0, 4); H.Min_err_set (1, 1); H.Min_local ("hifclr", 10) ]

let d_cfg seed =
  let b = create seed in
  start b; idle b 8; nop b;
  for u = 0 to 3 do
    fr b ([ 0x20 + u; 0x00 ] @ words b 1);
    fr b ([ 0x20 + u; 0x3E ] @ words b 3);
    fr b ([ 0x20 + u; 0x3F ] @ words b 1)
  done;
  List.iter (fun a -> fr b ([ 0x20; a ] @ words b 1)) [ 0x40; 0x80; 0xFF ];
  between b (busy true);
  fr b ([ 0x21; 0x01 ] @ words b 2);
  fr b ([ 0x21; 0x40 ] @ words b 1);
  between b (busy false);
  read b 0x40 1; hifclr b 0x1F;
  fr b ~cut:26 ([ 0x22; 0x01 ] @ words b 2);
  (* CTRL: every unit with a list of SUB values, some frames with the optional third byte *)
  for u = 0 to 3 do
    List.iter (fun sub -> fr b ([ 0x30 + u; sub ] @ (if sub land 1 = 0 then [ 0x00 ] else [])))
      [ 0x00; 0x01; 0x02; 0x03; 0x04; 0x05; 0x06; 0x07; 0x08; 0x10; 0x81; 0xF1; 0xFF ]
  done;
  between b (busy true);
  fr b [ 0x30; 0x01 ];
  read b 0x40 1;
  hifclr b 0x02;
  fr b [ 0x32; 0x07 ];
  fr b [ 0x33; 0x02 ];
  between b (busy false);
  read b 0x40 1; hifclr b 0x1F;
  (* WEVT *)
  List.iter (fun l -> fr b l)
    [ [ 0x40; 0x01; 0x00 ]; [ 0x40; 0x00; 0x80 ]; [ 0x40; 0xFF; 0xFF; 0x00 ]; [ 0x40; 0x00; 0x00 ]; [ 0x40; 0x00; 0x00; 0x00 ] ];
  fr b ~cut:20 [ 0x40; 0x01; 0x02 ];
  between b (busy true);
  fr b [ 0x40; 0x01; 0x00 ];
  read b 0x40 1; hifclr b 0x02;
  fr b [ 0x40; 0x00; 0x00 ];
  between b (busy false);
  read b 0x40 1;
  (* WREG *)
  for u = 0 to 3 do
    List.iter (fun idx -> fr b ([ 0x50 + u; idx; rb b; rb b ] @ (if idx = 2 then [ 0x00 ] else []))) [ 0; 1; 2; 3; 4; 0xFF ]
  done;
  between b (busy true);
  fr b [ 0x52; 0x00; 0x12; 0x34 ];
  between b (busy false);
  read b 0x40 1; hifclr b 0x1F;
  fr b ~cut:29 [ 0x51; 0x01; 0x12; 0x34 ];
  finish b ~name:"d-cfg" ~seed
    ~expect:
      [ H.Min_op (1, 20); H.Min_op (2, 19); H.Min_op (5, 3); H.Min_op (6, 24); H.Min_illegal 30; H.Min_err_set (1, 3) ]

let d_xfer seed =
  let b = create seed in
  start b; idle b 8; nop b;
  (* every legal XFER byte *)
  List.iter
    (fun c ->
       between b (fun e -> { e with H.rx_cnt = Array.init 3 (fun _ -> ri b 9); tx_cnt = Array.init 3 (fun _ -> ri b 9);
                                    rx_head = Array.init 3 (fun _ -> ri b 0x10000) });
       let n = rb b in
       fr b ([ c; n ] @ words b (1 + max (n lsr 4) (n land 15))))
    legal_xfer;
  (* snapshots rx_avail / tx_free 0..8 *)
  for i = 0 to 8 do
    between b (rxc 1 i ++ txc 0 (8 - i) ++ head 1 (0x1100 + i));
    fr b ([ 0x84; 0xFF ] @ words b 9);
    between b (rxc 1 i ++ txc 0 i);
    fr b ([ 0x84; 0x99 ] @ words b 9)
  done;
  (* #9, then N = 0xFF with full counts *)
  between b (rxc 1 5 ++ txc 0 5);
  fr b ([ 0x84; 0x84 ] @ words b 5);
  between b (rxc 1 8 ++ txc 0 0);
  fr b ([ 0x84; 0xFF ] @ words b 17);
  (* BUSY *)
  between b (busy true);
  fr b ([ 0x84; 0x44 ] @ words b 4);
  between b (busy false);
  read b 0x40 1; hifclr b 0x02;
  (* rr = tt, rr = 3, tt = 3 *)
  between b (rxc 1 3 ++ txc 1 2 ++ rxc 0 4 ++ txc 0 1);
  fr b ([ xfer_c 1 1; 0x33 ] @ words b 4);
  fr b ([ xfer_c 0 3; 0x33 ] @ words b 4);
  fr b ([ xfer_c 3 0; 0x33 ] @ words b 5);
  (* more words than eff: rxl and txl at 0 *)
  between b (rxc 1 2 ++ txc 0 7);
  fr b ([ 0x84; 0xF2 ] @ words b 6);
  (* a frame ended mid-word; frames ended right after a launch with t_CSH = 4 *)
  between b (rxc 1 4 ++ txc 0 4);
  fr b ~cut:43 ([ 0x84; 0x22 ] @ words b 2);
  let t4 = { nominal with hi = 3; csh = 4 } in
  fr b ~tim:t4 [ 0x84; 0x11 ];
  fr b ~tim:t4 ([ 0x84; 0x22 ] @ words b 1);
  fr b ~tim:{ nominal with hi = 2; csh = 4 } ([ 0x84; 0x33 ] @ words b 2);
  (* counts changing between byte 0 and byte 1, and 0..4 cycles after byte 0's last pad rise *)
  between b (rxc 1 1 ++ txc 0 7);
  fr b ~changes:[ (9, 0, rxc 1 6 ++ txc 0 1) ] ([ 0x84; 0x88 ] @ words b 8);
  for delta = 0 to 4 do
    between b (rxc 1 1 ++ txc 0 6);
    fr b ~changes:[ (7, delta, rxc 1 3 ++ txc 0 2) ] ([ 0x84; 0x44 ] @ words b 4)
  done;
  (* RX heads changing between a launch and its low byte, and 1..3 cycles after the launch's pad rise *)
  between b (rxc 1 3 ++ txc 0 0 ++ head 1 0xAAAA);
  fr b ~changes:[ (15, 5, head 1 0xBBBB); (23, 0, head 1 0xCCCC); (31, 4, head 1 0xDDDD); (39, 0, head 1 0xEEEE) ]
    ([ 0x84; 0x30 ] @ words b 3);
  for delta = 1 to 3 do
    between b (rxc 2 2 ++ head 2 0x5555);
    fr b ~changes:[ (15, delta, head 2 (0x6000 + delta)) ] ([ xfer_c 3 2; 0x20 ] @ words b 2)
  done;
  b.noise <- 0.1;
  between b (rxc 1 8 ++ txc 1 0);
  fr b ([ xfer_c 1 1; 0xFF ] @ words b 9);
  b.noise <- 0.;
  finish b ~name:"d-xfer" ~seed ~expect:[ H.Min_op (3, 60); H.Min_op (4, 60); H.Min_err_set (1, 1) ]

let d_rec seed =
  let b = create seed in
  start b; idle b 8; nop b;
  (* HIF_ERR bits from refusals, then HIFCLR of each bit *)
  between b (halted 0 false); fr b ([ 0x10; 0x00 ] @ words b 1); between b (halted 0 true);
  between b (busy true); fr b ([ 0x20; 0x00 ] @ words b 1); between b (busy false);
  set_rec b ~state:2 ~wcnt:0 ~ce:true;
  between b (ran 1 true); fr b [ 0x06 ]; between b (ran 1 false);
  fr b [ 0x07; 0x12; 0x34 ];
  fr b [ 0x08 ];
  read b 0x40 1;
  List.iter (fun m -> hifclr b m; read b 0x40 1) [ 0x01; 0x02; 0x04; 0x08; 0x10 ];
  List.iter (fun m -> fr b [ 0x04; m; 0x00 ]) [ 0x00; 0x20; 0x40; 0x60; 0xE0; 0xBF ];
  hifclr b 0x9F; hifclr b 0x80;
  (* RECCFG: legal, each illegal position (RD-53), PAIR_EN = 0 with bad indices, partial *)
  let reccfg r0 r1 = fr b ([ 0x05 ] @ w16 r0 @ w16 r1); read b 0x44 2 in
  reccfg 0x0F14 0x0000;
  reccfg 0x0ABD 0x002B;
  reccfg 0x1F14 0x0000;
  reccfg 0x0F16 0x0000;
  reccfg 0x0F14 0x0200;
  reccfg 0x0F14 0x001B;
  reccfg 0x0F14 0x01A3;
  reccfg 0x0F14 0x0067;
  reccfg 0x0E1A 0x0066;
  reccfg 0x0F14 0x001E;
  fr b ~cut:32 [ 0x05; 0x01; 0x02; 0x00; 0x00 ];
  read b 0x44 2;
  fr b ~cut:20 [ 0x05; 0x00; 0x00; 0x00; 0x00 ];
  read b 0x44 2;
  (* ARM: accepted from STATE 2 and 3; refused for BUSY, RAN on each core, STATE 0/1, CHAIN_EMPTY 0 *)
  set_rec b ~state:2 ~wcnt:0 ~ce:true; fr b [ 0x06 ];
  set_rec b ~state:3 ~wcnt:40 ~ce:true; fr b [ 0x06; 0x00 ];
  between b (busy true); fr b [ 0x06 ]; between b (ran 1 true); fr b [ 0x06 ];
  between b (busy false ++ ran 1 false);
  read b 0x40 1; hifclr b 0x06;
  for n = 0 to 2 do between b (ran n true); fr b [ 0x06; 0x00 ]; between b (ran n false); hifclr b 0x04 done;
  set_rec b ~state:0 ~wcnt:40 ~ce:true; fr b [ 0x06 ]; hifclr b 0x04;
  set_rec b ~state:1 ~wcnt:40 ~ce:true; fr b [ 0x06 ]; hifclr b 0x04;
  set_rec b ~state:3 ~wcnt:40 ~ce:false; fr b [ 0x06 ]; hifclr b 0x04;
  set_rec b ~state:2 ~wcnt:40 ~ce:true;
  for delta = 0 to 4 do
    fr b ~changes:[ (7, delta, ran 0 true) ] [ 0x06; 0x00 ];
    between b (ran 0 false);
    read b 0x40 1; hifclr b 0x04
  done;
  (* MARK *)
  set_rec b ~state:0 ~wcnt:40; fr b [ 0x07; 0x12; 0x34 ];
  set_rec b ~state:1 ~wcnt:40; fr b [ 0x07; 0xAB; 0xCD; 0x00; 0x00 ];
  between b (busy true); fr b [ 0x07; 0x55; 0xAA ]; between b (busy false);
  set_rec b ~state:2 ~wcnt:40; fr b [ 0x07; 0x01; 0x02; 0x00 ]; read b 0x40 1; hifclr b 0x08;
  set_rec b ~state:3 ~wcnt:40; fr b [ 0x07; 0x01; 0x02 ]; hifclr b 0x08;
  set_rec b ~state:2 ~wcnt:40; between b (busy true); fr b [ 0x07; 0x01; 0x02 ]; between b (busy false);
  read b 0x40 1; hifclr b 0x0A;
  set_rec b ~state:0 ~wcnt:40; fr b ~changes:[ (12, 0, state 2) ] [ 0x07; 0x31; 0x32; 0x00 ]; read b 0x40 1; hifclr b 0x08;
  set_rec b ~state:1 ~wcnt:40; fr b ~changes:[ (20, 3, state 3) ] [ 0x07; 0x41; 0x42; 0x00 ]; read b 0x40 1; hifclr b 0x08;
  for delta = 0 to 4 do
    set_rec b ~state:0 ~wcnt:40;
    fr b ~changes:[ (23, delta, state 2) ] [ 0x07; 0x50; 0x50 + delta; 0x00 ];
    read b 0x40 1; hifclr b 0x08
  done;
  set_rec b ~state:0 ~wcnt:40; fr b ~cut:20 [ 0x07; 0x12; 0x34 ];
  set_rec b ~state:2 ~wcnt:40; fr b ~cut:20 [ 0x07; 0x12; 0x34 ]; read b 0x40 1;
  (* RECCLOSE *)
  set_rec b ~state:0 ~wcnt:40; fr b [ 0x08 ];
  set_rec b ~state:1 ~wcnt:40; fr b [ 0x08; 0x00 ];
  set_rec b ~state:2 ~wcnt:40; fr b [ 0x08; 0x00 ]; read b 0x40 1; hifclr b 0x10;
  set_rec b ~state:3 ~wcnt:40; fr b [ 0x08 ]; hifclr b 0x10;
  set_rec b ~state:2 ~wcnt:40; between b (busy true); fr b [ 0x08; 0x00 ]; between b (busy false); read b 0x40 1;
  hifclr b 0x10;
  set_rec b ~state:0 ~wcnt:40; between b (busy true); fr b [ 0x08 ]; between b (busy false);
  (* RDBOOT *)
  let rdboot a k = fr b ([ 0x03; a lsr 8; a land 255; 0x00 ] @ words b k) in
  set_rec b ~state:3 ~wcnt:5 ~ce:true;
  rdboot 0x0000 7; rdboot 0x0003 4; read b 0x42 2;
  set_rec b ~state:3 ~wcnt:0; rdboot 0x0000 2;
  set_rec b ~state:3 ~wcnt:512;
  rdboot 0x01FE 4; rdboot 0xFFFE 4; rdboot 0x0100 3; rdboot 0x0040 20; read b 0x42 2;
  fr b ~cut:50 [ 0x03; 0x00; 0x10; 0x00; 0x00; 0x00 ];
  List.iter (fun st -> set_rec b ~state:st ~wcnt:100; rdboot 0x0000 2; read b 0x42 2) [ 0; 1; 2 ];
  read b 0x40 6;
  finish b ~name:"d-rec" ~seed
    ~expect:
      [ H.Min_local ("arm", 2); H.Min_local ("mark", 3); H.Min_local ("recclose", 2); H.Min_local ("reccfg", 2);
        H.Min_local ("hifclr", 20); H.Min_err_set (2, 5); H.Min_err_set (3, 5); H.Min_err_set (4, 3);
        H.Min_mem_reads 20 ]

let d_illegal seed =
  let b = create seed in
  start b; idle b 8; nop b;
  let k = ref 0 in
  for c = 0 to 255 do
    if not (List.mem c legal_cmds) then begin
      incr k;
      if !k mod 8 = 0 then between b (busy true);
      fr b [ c; rb b; rb b ];
      if !k mod 8 = 0 then between b (busy false)
    end
  done;
  read b 0x40 1; read b 0x41 1;
  finish b ~name:"d-illegal" ~seed ~expect:[ H.Min_illegal 190; H.Min_cmds 218 ]

let d_status seed =
  let b = create seed in
  start b; idle b 8; nop b;
  let src =
    [ busy true; (fun e -> { e with H.attn = true }); (fun e -> { e with H.op_rej = true }); (fun e -> { e with H.ill = upd e.H.ill 0 true });
      (fun e -> { e with H.ill = upd e.H.ill 1 true }); (fun e -> { e with H.ill = upd e.H.ill 2 true }); rxc 0 1; rxc 1 2; rxc 2 8 ]
  in
  List.iter (fun f -> between b f; fr b [ 0x01; 0x00 ]; between b (fun _ -> H.env0)) src;
  set_rec b ~state:2 ~wcnt:0; fr b [ 0x01; 0x00 ];
  set_rec b ~state:3 ~wcnt:0; fr b [ 0x01; 0x00 ];
  set_rec b ~state:0 ~wcnt:0;
  between b (halted 0 false); fr b ([ 0x10; 0x00 ] @ words b 1); between b (halted 0 true);
  fr b [ 0x01; 0x00 ]; hifclr b 0x01; fr b [ 0x01; 0x00 ];
  (* status sources changing 0..4 cycles after the CS_n pad fall (detected 2 cycles later) *)
  for delta = 0 to 4 do
    between b (fun _ -> H.env0);
    fr b ~changes:[ (-1, delta, busy true) ] [ 0x01; 0x00 ];
    between b (fun _ -> H.env0);
    fr b ~changes:[ (-1, delta, fun e -> { e with H.attn = true; rx_cnt = [| 1; 0; 3 |] }) ] [ 0x01; 0x00 ];
    between b (busy true);
    fr b ~changes:[ (-1, delta, busy false) ] ([ 0x21; 0x00 ] @ words b 1)
  done;
  between b (fun _ -> H.env0);
  (* BUSY changing inside the frame after the fall: the frame keeps the value of the fall *)
  fr b ~changes:[ (3, 0, busy true) ] ([ 0x21; 0x00 ] @ words b 1);
  fr b ~changes:[ (3, 0, busy false) ] ([ 0x21; 0x01 ] @ words b 1);
  between b (busy false);
  read b 0x40 1; hifclr b 0x1F;
  (* random environment changes every few cycles inside status polls *)
  b.noise <- 0.2;
  for _ = 1 to 30 do fr b [ 0x01; 0x00 ] done;
  b.noise <- 0.;
  finish b ~name:"d-status" ~seed ~expect:[ H.Min_frames 60; H.Min_err_set (0, 1) ]

let d_frame seed =
  let b = create seed in
  start b; idle b 8; nop b;
  (* WPROG cut after 0..17 bits, each followed by a NOP *)
  for k = 0 to 17 do fr b ~cut:k [ 0x10; 0x00; 0x12; 0x34 ]; nop b done;
  read b 0x41 1;
  (* CS_n low without SCK *)
  for z = 1 to 10 do fr b ~zlen:z [] done;
  nop b;
  (* minimum timing *)
  for hi = 2 to 6 do
    let tim = { d = 8; hi; css = 8; csh = max 4 (hi + 1); csw = 8; jitter = false; noisy = false } in
    fr b ~tim [ 0x02; 0x41; 0x00; 0x00; 0x00 ];
    fr b ~tim ([ 0x21; 0x00 ] @ words b 2);
    fr b ~tim:{ tim with noisy = true } ([ 0x11; 0x00 ] @ words b 2)
  done;
  (* frames over 8 bytes for every burst command *)
  between b (rxc 1 8 ++ txc 0 0);
  fr b ([ 0x10; 0x80 ] @ words b 12);
  fr b ([ 0x22; 0x30 ] @ words b 12);
  read b 0x30 12;
  fr b ([ 0x84; 0xCC ] @ words b 12);
  set_rec b ~state:3 ~wcnt:512;
  fr b ([ 0x03; 0x00; 0x20; 0x00 ] @ words b 12);
  set_rec b ~state:0 ~wcnt:0;
  (* resets inside frames *)
  fr b ~reset_at:(20, 3, 5) ([ 0x10; 0x00 ] @ words b 2);
  nop b; read b 0x41 1;
  between b (rxc 1 4 ++ txc 0 4);
  fr b ~reset_at:(15, 3, 2) ([ 0x84; 0x11 ] @ words b 1);
  nop b;
  fr b ~reset_at:(15, 1, 1) ([ 0x84; 0x22 ] @ words b 2);
  nop b;
  fr b ~reset_at:(30, 0, 40) [ 0x05; 0x01; 0x02; 0x00; 0x00 ];
  read b 0x44 2;
  fr b ~reset_at:(10, 0, 3) ([ 0x02; 0x38; 0x00 ] @ words b 2);
  fr b ~reset_at:(-1, 1, 1) [ 0x01; 0x00 ];
  reset b 5;
  nop b;
  reset b 1;
  read b 0x40 2;
  finish b ~name:"d-frame" ~seed ~expect:[ H.Min_resets 8; H.Min_frames 70; H.Min_op (0, 15) ]

let d_o7 seed =
  let b = create seed in
  start b; idle b 8; nop b;
  o7 b (o7_walk ());
  o7 b (Array.concat [ [| true; true; true |]; Array.make 8 false; Array.make 4 true; Array.make 10 false ]);
  o7 b (o7_walk ());
  idle b 10;
  o7 b (o7_walk ());
  o7 b (Array.init 70 (fun i -> i land 1 = 1));
  o7 b [| false |];
  o7 b [| true |];
  o7 b (Array.init 40 (fun i -> i mod 6 < 3));
  nop b;
  o7 b ~pre:4 ~post:4 (Array.init 30 (fun i -> i mod 10 >= 5));
  nop b;
  o7 b ~pre:4 ~post:4 (o7_walk ());
  read b 0x38 2;
  finish b ~name:"d-o7" ~seed ~expect:[ H.Min_o7 300; H.Min_frames 3 ]

(* ------------------------------------------------------------------------------------------------ gap stimuli *)

(* README 4.1 (added 2026-11-21 after role 丁's mutant runs): read-map words churned in every cycle of every READ frame,
   so that the launch cycle of each word, the cycles before it and the launch of its low byte see different values *)
let d_rword seed =
  let b = create seed in
  start b; idle b 8;
  set b (scramble_rmap b);
  let nfr = ref 0 in
  let rd ?tim ?cut ra k =
    b.churn <- true;
    fr b ?tim ?cut ([ 0x02; ra; rb b ] @ words b k);
    b.churn <- false;
    incr nfr
  in
  (* every RA 0x00..0x47 with 3 words, nominal timing; STATE 0, 1, 2 in turn (every 8 RAs) *)
  for ra = 0 to 0x47 do
    if ra mod 8 = 0 then set_rec b ~state:(ra / 8 mod 3) ~wcnt:(ri b 513) ~ovf:(ri b 2 = 0) ~ce:(ri b 2 = 0);
    rd ra 3
  done;
  rd 0xFE 4;
  (* 12 bursts of 16 words at random A.2.2 timing (rand_tim: SCK period at most 24) *)
  for _ = 1 to 12 do rd ~tim:(rand_tim b) (ri b 0x50) 16 done;
  (* 5 bursts of 72 words from 0x00 at minimum timing *)
  for hi = 2 to 6 do rd ~tim:{ d = 8; hi; css = 8; csh = 4; csw = 8; jitter = false; noisy = false } 0x00 72 done;
  (* frames ended right after the launch of word j: cut after the last bit of byte 2 + 2j, t_CSH 4 *)
  List.iter (fun j -> rd ~tim:{ nominal with hi = 3; csh = 4 } ~cut:(8 * (3 + (2 * j))) (ri b 0x48) 4) [ 0; 1; 2; 0; 1; 3 ];
  (* READ in BUSY frames *)
  between b (busy true);
  for _ = 1 to 4 do rd (ri b 0x48) 3 done;
  between b (busy false);
  finish b ~name:"d-rword" ~seed ~expect:[ H.Min_frames !nfr ]

(* README 4.1: RECCFG accepted with R1H[0] = 1 (REC_CFG1[8] = PAIR_B[3], A.10.3) *)
let d_reccfg_hi seed =
  let b = create seed in
  start b; idle b 8; nop b;
  let r0 () = let v = ri b 0x1000 in if (v lsr 1) land 3 = 3 then v lxor 2 else v in
  let pair a bb en = (if en then 1 else 0) lor (a lsl 1) lor (bb lsl 5) in
  let reccfg ?(extra = false) x0 x1 = fr b ([ 0x05 ] @ w16 x0 @ w16 x1 @ (if extra then [ rb b ] else [])); read b 0x44 2 in
  (* PAIR_EN = 1, PAIR_B = 8..12, PAIR_A <= 12 and <> PAIR_B *)
  List.iteri
    (fun i pb ->
       let pa = (pb + 1 + (3 * i)) mod 13 in
       let pa = if pa = pb then (pa + 1) mod 13 else pa in
       reccfg ~extra:(i = 2) (r0 ()) (pair pa pb true))
    [ 8; 9; 10; 11; 12 ];
  (* illegal, with R1H[0] = 1: PAIR_B 13 and 15 with PAIR_EN = 1, PAIR_A = PAIR_B = 9, R1[9] = 1 *)
  reccfg (r0 ()) (pair 3 13 true);
  reccfg (r0 ()) (pair 4 15 true);
  reccfg (r0 ()) (pair 9 9 true);
  reccfg (r0 ()) (0x200 lor pair 2 9 true);
  (* PAIR_EN = 0, PAIR_B = 8..15, PAIR_A any; three in BUSY frames, one with a 6th byte *)
  List.iteri
    (fun i pb ->
       let bz = i = 1 || i = 4 || i = 6 in
       if bz then between b (busy true);
       reccfg ~extra:(i = 5) (r0 ()) (pair (ri b 16) pb false);
       if bz then between b (busy false))
    [ 8; 9; 10; 11; 12; 13; 14; 15 ];
  (* cut after 39 and after 28 bits: nothing written *)
  fr b ~cut:39 ([ 0x05 ] @ w16 0x0F14 @ w16 (pair 1 10 true)); read b 0x44 2;
  fr b ~cut:28 ([ 0x05 ] @ w16 0x0F14 @ w16 (pair 1 11 true)); read b 0x44 2;
  reccfg 0x0F14 0x0000;
  finish b ~name:"d-reccfg-hi" ~seed ~expect:[ H.Min_local ("reccfg", 14) ]

(* README 4.2 (W7-R2M, 2026-12-11; design v1 §13 change record S82 L735; isa A.6.14 L10555-10557, A.3.3 L10200):
   RDBOOT around the window REC_STAT.STATE = 3 with CHAIN_EMPTY = 0 (the BOOT tape's closing words still being
   written). Refused in the window, accepted with CHAIN_EMPTY = 1, refused in STATE 0-2 with either CHAIN_EMPTY;
   CHAIN_EMPTY 0 -> 1 swept across the cycle byte 0 completes and later in the frame; STATE 1 -> 3 next to the frame
   with CHAIN_EMPTY rising after it (the chip's close: STATE 3 from the end cycle e, tape §8.3); the window in BUSY.
   CHAIN_EMPTY falls only through [set_rec] (STATE 0 first), never inside STATE 3. *)
let d_rdboot_ce seed =
  let b = create seed in
  start b; idle b 8; nop b;
  let rdboot ?changes a k = fr b ?changes ([ 0x03; a lsr 8; a land 255; 0x00 ] @ words b k) in
  let ce v e = { e with H.chain_empty = v } in
  List.iter
    (fun (w, a, k) -> set_rec b ~state:3 ~wcnt:w ~ce:false; rdboot a k; read b 0x42 2; read b 0x40 1)
    [ (5, 0x0000, 7); (40, 0x0003, 4); (512, 0x01FE, 4); (0, 0x0000, 2); (100, 0x0040, 12); (512, 0xFFFE, 4) ];
  set_rec b ~state:3 ~wcnt:40 ~ce:true; rdboot 0x0000 6; rdboot 0x0024 6; read b 0x42 2;
  List.iter
    (fun (st, c) -> set_rec b ~state:st ~wcnt:40 ~ce:c; rdboot 0x0000 3; read b 0x40 1)
    [ (0, true); (1, true); (2, true); (0, false); (1, false); (2, false) ];
  for delta = -8 to 8 do
    set_rec b ~state:3 ~wcnt:40 ~ce:false;
    rdboot ~changes:[ (7, delta, ce true) ] 0x0000 3
  done;
  List.iter
    (fun bit -> set_rec b ~state:3 ~wcnt:40 ~ce:false; rdboot ~changes:[ (bit, 0, ce true) ] 0x0000 4)
    [ 12; 15; 23; 31; 40; 60 ];
  List.iter
    (fun (bs, bc) ->
       set_rec b ~state:1 ~wcnt:40 ~ce:false;
       rdboot ~changes:[ (bs, 0, state 3); (bc, 0, ce true) ] 0x0000 3;
       read b 0x42 2)
    [ (-1, 4); (3, 7); (5, 30); (-1, 60); (0, 9) ];
  set_rec b ~state:3 ~wcnt:40 ~ce:false;
  between b (busy true); rdboot 0x0000 3; between b (ce true); rdboot 0x0000 3; between b (busy false);
  read b 0x40 1;
  finish b ~name:"d-rdboot-ce" ~seed ~expect:[ H.Min_frames 65; H.Min_mem_reads 12 ]

(* ------------------------------------------------------------------------------------------------ random *)

let random seed =
  let b = create seed in
  start b; idle b 8; nop b;
  b.noise <- 0.02;
  for _ = 1 to 250 do
    if ri b 3 = 0 then scene b;
    let tim = rand_tim b in
    let bytes = rand_bytes b in
    let cut = if ri b 100 < 15 then Some (ri b (max 1 (8 * List.length bytes))) else None in
    match ri b 50 with
    | 0 | 1 -> o7 b (Array.init (1 + ri b 60) (fun _ -> ri b 2 = 0))
    | 2 | 3 -> reset b (1 + ri b 6)
    | 4 | 5 -> fr b ~tim ?cut ~reset_at:(ri b (max 1 (8 * List.length bytes)), ri b 8, 1 + ri b 20) bytes
    | _ -> fr b ~tim ?cut bytes
  done;
  finish b ~name:(sp "r-%d" seed) ~seed ~expect:[ H.Min_frames 200; H.Min_ops 30; H.Min_cmds 30 ]

(* ------------------------------------------------------------------------------------------------ catalogue *)

let directed = [ "d-a14"; "d-read"; "d-wprog"; "d-cfg"; "d-xfer"; "d-rec"; "d-illegal"; "d-status"; "d-frame"; "d-o7" ]

let stims =
  [ ("d-a14", d_a14); ("d-read", d_read); ("d-wprog", d_wprog); ("d-cfg", d_cfg); ("d-xfer", d_xfer); ("d-rec", d_rec);
    ("d-illegal", d_illegal); ("d-status", d_status); ("d-frame", d_frame); ("d-o7", d_o7); ("d-rword", d_rword);
    ("d-reccfg-hi", d_reccfg_hi); ("d-rdboot-ce", d_rdboot_ce); ("r", random) ]

let get name seed =
  if String.length name > 2 && String.sub name 0 2 = "r-" then
    match int_of_string_opt (String.sub name 2 (String.length name - 2)) with
    | Some n when n >= 0 -> random n
    | _ -> raise Not_found
  else (List.assoc name stims) seed

let comp_id = H.default_design_id lxor 0xFFFFFFFF

(* README 4.1: the gap stimuli, in both sets after the 10 directed ones, then the complement-ID runs; README 4.2 added
   d-rdboot-ce (2026-12-11) *)
let gaps = [ "d-rword"; "d-reccfg-hi"; "d-rdboot-ce" ]   (* d-rdboot-ce: README 4.2, W7-R2M (S82) *)

let sets =
  let id = H.default_design_id in
  [ ( "all",
      List.map (fun d -> (d, id)) (directed @ gaps) @ [ ("d-o7", comp_id); ("d-read", comp_id) ]
      @ List.init 8 (fun i -> (sp "r-%d" (i + 1), id)) );
    ( "mutant",
      List.map (fun d -> (d, id)) (directed @ gaps) @ [ ("d-o7", comp_id); ("d-read", comp_id) ]
      @ List.init 3 (fun i -> (sp "r-%d" (i + 1), id)) );
    ("quick", [ ("d-a14", id); ("r-1", id) ]) ]
