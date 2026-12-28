(* W7-R1 (role 甲, 2026-12-07): generic CRC_OK at a tick that applies CRC_INIT, in particular at a tick that is also
   the first CRC slot of the CRC phase an OUTCRC request opens (hw/README.md section 24). Cyclesim, Engine.circuit
   alone (core 0, PKT_MODE = 0, no engine learn), driven through its input ports; every expected value below is
   computed here from the isa text (HEAD of w7; unchanged since 373eea05), never from another implementation:

   - isa §6.9.2 L5088: generic CRC_OK is recomputed "at every tick that updates CRC_R: a data bit with CRC_EN = 1, and
     every CRC_INIT application, whether or not the value of CRC_R changes: CRC_OK <- ((CRC_R AND mask) = (CRC_RESID
     AND mask)) with the new value; visible next cycle; cleared by CTL CLR_PKT (event beats clear). These two events
     are the complete list ...; the other changes of CRC_R (the CRC_XOROUT step and the shift of every CRC slot of a
     CRC phase, §6.5.4) do not recompute CRC_OK"; decision rows 159 (L11260) and 346 (L11447) give the same list.
   - isa §6.5.5 L4951: CRC_INIT: CRC_R <- CRC_INIT AND mask, at the tick event that applies it whatever its slot.
   - isa §6.4.2 L4681-4706 and decision row 148 (L11249): order within a tick update Config -> BE_RESET -> CRC_INIT ->
     PKT_TX_START -> latch END/OUTCRC -> slot decision -> outputs; requests retired in cycles <= x-1 apply at the tick
     of cycle x.
   - isa §6.5.4 L4889-4912: the OUTCRC request is latched at the first tick event with TX_PH = 0 (CRC_P, SLOT_CNT <-
     n-1) and starts the CRC phase at the first slot with no F-marked bit pending; first slot: CRC_R <- (CRC_R XOR
     CRC_XOROUT) AND mask before the bit is taken; each CRC slot emits bit W-1 (CRC_MSB_OUT = 1) or bit 0 and shifts
     (0 enters, low W bits kept); after the last slot TX_PH <- 0.
   - isa §6.9.1 L5062: crc_step(R, b): fb = R[W-1] XOR b; R = ((R << 1) AND mask) XOR (fb ? (CRC_POLY AND mask) : 0).
   - isa §4.17 L1022, §6.4.3 L4798: CTL CLR_PKT acts from the next cycle.
   - Main-session ruling of DISPATCH.md (W7-R1): at a tick that applies CRC_INIT in a CRC slot the one CRC_OK event is
     the CRC_INIT application; CRC_OK follows CRC_INIT AND mask, and holds that value until the next data bit with
     CRC_EN = 1, the next CRC_INIT application or CTL CLR_PKT.

   Cases (each begins with a per-core RESET OP; CRC_OK is first set to the opposite of the case's expected value by a
   CRC_INIT alone at a hold tick, so that a missing recompute shows):
     io/...    CRC_INIT and OUTCRC n retired in two cycles (both orders) before one tick: that tick applies CRC_INIT and
               is the first CRC slot. Checked: the emitted CRC bit and CRC_R after every slot (the situation is real),
               CRC_OK in every cycle from the cycle after the tick to two hold ticks after the phase. The five
               parameter sets of the W7-T1 minimal reproduction (W 3) and sets at W 5, W 16 with CRC_MSB_OUT = 0,
               W 1 (n = 1, the first slot is also the last) and W 3 with n = 1; with CRC_EN = 1; with CLR_PKT in the
               tick's cycle (the event wins) and in the cycle after the tick (CRC_OK 0 from the next cycle on).
     mid/...   CRC_INIT applied at a later CRC slot of a running phase (row 2): CRC_OK from CRC_INIT AND mask.
     alone/... CRC_INIT alone at a hold tick and at a no-direction tick.
     data/...  a transmit and a receive data bit with CRC_EN = 1, with and without CRC_INIT at the same tick: CRC_OK from
               the value after the data step.
     phase/... a CRC phase without CRC_INIT: CRC_OK unchanged through the XOROUT step and every CRC slot, also where
               CRC_R passes through CRC_RESID.
     clr/...   CTL CLR_PKT alone clears CRC_OK from the next cycle.
   Every case is straight-line with at most 16 CRC slots (no wait loop): the test is cycle-bounded on any
   implementation. Prints one "case <tag>: ok|RED (k failed checks)" line per case.

   usage: test_crc_ok.exe [good|VARIANT]      VARIANT = a planted defect of Engine.Variant.planted (must FAIL)
          test_crc_ok.exe verilog FILE         writes the Verilog of Engine.circuit (core 0) to FILE (cell count) *)

open Hardcaml
module Engine = Protoemu_rtl.Engine

let b2i b = if b then 1 else 0
let bit v k = (v lsr k) land 1 = 1

type t =
  { sim : Cyclesim.t_port_list
  ; ins : (string, Bits.t ref) Hashtbl.t
  ; found : (string, Cyclesim.Traced.internal_signal option) Hashtbl.t
  ; mutable tag : string
  }

let set t n v =
  match Hashtbl.find_opt t.ins n with
  | Some r -> r := Bits.of_int ~width:(Bits.width !r) v
  | None -> ()
;;

(* a register by its MAPPING name (hw/README.md 18.6), after the last edge; -1 when it is not in the circuit *)
let reg t n =
  let s =
    match Hashtbl.find_opt t.found n with
    | Some s -> s
    | None ->
      let s =
        match Lookup.find t.sim ("core0_" ^ n) with
        | [ s ] -> Some s
        | _ -> None
      in
      Hashtbl.replace t.found n s;
      s
  in
  match Option.bind s (Lookup.read_signal t.sim) with
  | Some v -> v
  | None -> -1
;;

let make variant =
  let sim = Cyclesim.create ~config:Cyclesim.Config.trace_all (Engine.circuit ~variant ~index:0 ()) in
  let ins = Hashtbl.of_seq (List.to_seq (Cyclesim.in_ports sim)) in
  let t = { sim; ins; found = Hashtbl.create 16; tag = "init" } in
  let need =
    [ "rst_sync_n"; "op_reset"; "retire"; "dout"; "txh_wr"; "txh_bit"; "tick"; "vis"; "be_ctl"; "be_fmt"; "be_pins"
    ; "crc_poly"; "crc_init"; "crc_xorout"; "crc_resid" ]
  in
  let missing = List.filter (fun n -> not (Hashtbl.mem ins n)) need in
  (* a planted defect may drop a port (lessons-rtl item 4): note it, never crash *)
  if variant = Engine.Variant.Good
  then Check.check (missing = []) "inputs not in the circuit: %s (want none)" (String.concat " " missing)
  else if missing <> []
  then Printf.printf "   note: inputs not read: %s\n%!" (String.concat " " missing);
  List.iter
    (fun n -> Check.check (reg t n >= 0) "register core0_%s not found" n)
    [ "crc_ok"; "crc_r"; "tx_ph"; "crc_p"; "req_crc_init"; "req_outcrc" ];
  set t "rst_sync_n" 0;
  Cyclesim.reset sim;
  Cyclesim.cycle sim;
  Cyclesim.cycle sim;
  set t "rst_sync_n" 1;
  t
;;

(* one cycle; [word] retires in it, [txh] is an OUTB to the engine in it; returns the write of vpin 0 in it *)
let step ?(tick = false) ?word ?txh t =
  set t "tick" (b2i tick);
  set t "tick_u" (b2i tick);
  (match word with
   | Some w ->
     set t "retire" 1;
     set t "dout" w
   | None -> set t "retire" 0);
  (match txh with
   | Some b ->
     set t "txh_wr" 1;
     set t "txh_bit" (b2i b)
   | None -> set t "txh_wr" 0);
  Cyclesim.cycle t.sim;
  let g n = Bits.to_int !(Cyclesim.out_port ~clock_edge:Before t.sim n) in
  let w = if bit (g "out_we") 0 then Some (bit (g "out_val") 0) else None in
  List.iter (fun n -> set t n 0) [ "tick"; "tick_u"; "retire"; "txh_wr"; "txh_bit" ];
  w
;;

let op_reset t =
  set t "op_reset" 1;
  ignore (step t);
  set t "op_reset" 0
;;

let chk t cond fmt = Check.check cond ("%s: " ^^ fmt) t.tag

(* words (§5.2 rows): CTL bank 1 s0 CRC_INIT, CTL bank 0 s4 CLR_PKT, OUTCRC n *)
let crc_init_w = Core_ref.ctl 1 0x01
let clr_pkt_w = Core_ref.ctl 0 0x10
let outcrc_w n = Core_ref.outcrc (n - 1)

(* configuration (BE_CTL [0] TX_EN [1] RX_EN [4] CRC_EN; BE_FMT [5] CRC_MSB_OUT [9:6] CRC_W; BE_PINS 0: VP_A = VP_B =
   vpin 0, single-ended, PKT_MODE 0) *)
let config t ~be_ctl ~w ~msb ~poly ~init ~xorout ~resid =
  set t "be_ctl" be_ctl;
  set t "be_fmt" (((w - 1) lsl 6) lor (b2i msb lsl 5));
  set t "be_pins" 0;
  set t "crc_poly" poly;
  set t "crc_init" init;
  set t "crc_xorout" xorout;
  set t "crc_resid" resid
;;

let tx_en = 0x01
let rx_en = 0x02
let crc_en = 0x10
let mask w = (1 lsl w) - 1

(* the spec's CRC slot (§6.5.4 items 1-2): [first] applies the XOROUT step; returns (emitted bit, CRC_R after) *)
let crc_slot ~w ~msb ~xorout ~first r =
  let m = mask w in
  let src = if first then (r lxor xorout) land m else r land m in
  if msb then bit src (w - 1), (src lsl 1) land m else bit src 0, (src lsr 1) land m
;;

(* §6.9.1 *)
let crc_step ~w ~poly r b =
  let m = mask w in
  let fb = bit r (w - 1) <> b in
  ((r lsl 1) land m) lxor if fb then poly land m else 0
;;

let ok_of ~w a b = a land mask w = b land mask w

(* set CRC_OK to [v] by a CRC_INIT alone at a hold tick (TX_EN 1, TXHOLD empty, no CRC_P); leaves CRC_INIT
   configured as [restore]; returns CRC_R (the value loaded) *)
let preset t ~w ~resid ~restore v =
  let p = if v then resid land mask w else (resid lxor 1) land mask w in
  set t "crc_init" p;
  ignore (step ~word:crc_init_w t);
  ignore (step ~tick:true t);
  chk
    t
    (reg t "crc_ok" = b2i v && reg t "crc_r" = p)
    "preset: CRC_INIT alone gives CRC_R %x, CRC_OK %d (got %x, %d)"
    p
    (b2i v)
    (reg t "crc_r")
    (reg t "crc_ok");
  set t "crc_init" restore;
  p
;;

(* one case on [t], after a per-core RESET OP *)
let case t tag f =
  let before = !Check.failures in
  op_reset t;
  t.tag <- tag;
  f t;
  let k = !Check.failures - before in
  Printf.printf "case %s: %s\n%!" tag (if k = 0 then "ok" else Printf.sprintf "RED (%d failed checks)" k)
;;

(* io: CRC_INIT and OUTCRC n before one tick (order [oc_first]); the tick is the first CRC slot *)
let io t ~w ~msb ~poly ~init ~xorout ~resid ~n ~oc_first ~ce ~clr =
  let be_ctl = tx_en lor if ce then crc_en else 0 in
  config t ~be_ctl ~w ~msb ~poly ~init ~xorout ~resid;
  let want = ok_of ~w init resid in
  ignore (preset t ~w ~resid ~restore:init (not want));
  let words = if oc_first then [ outcrc_w n; crc_init_w ] else [ crc_init_w; outcrc_w n ] in
  List.iter (fun wd -> ignore (step ~word:wd t)) words;
  ignore (step t);
  chk
    t
    (reg t "req_crc_init" = 1 && reg t "req_outcrc" = 16 + n - 1 && reg t "crc_ok" = b2i (not want))
    "before the tick: both requests pending, CRC_OK %d (got req_crc_init %d req_outcrc %d crc_ok %d)"
    (b2i (not want))
    (reg t "req_crc_init")
    (reg t "req_outcrc")
    (reg t "crc_ok");
  (* the tick x: CRC_INIT (CRC_R <- INIT AND mask, the CRC_OK event), OUTCRC latched, first CRC slot *)
  let r = ref (init land mask w) in
  let emit_check k got first =
    let b, r' = crc_slot ~w ~msb ~xorout ~first !r in
    r := r';
    chk
      t
      (got = Some b && reg t "crc_r" = r')
      "CRC slot %d of %d: emits %d and CRC_R %x (got %s, CRC_R %x)"
      k
      n
      (b2i b)
      r'
      (match got with
       | Some v -> string_of_int (b2i v)
       | None -> "no write")
      (reg t "crc_r")
  in
  let got = step ~tick:true ?word:(if clr = `At_tick then Some clr_pkt_w else None) t in
  emit_check 1 got true;
  chk
    t
    (reg t "crc_ok" = b2i want)
    "cycle after the tick: CRC_OK %d = (CRC_INIT AND mask = CRC_RESID AND mask) (got %d)"
    (b2i want)
    (reg t "crc_ok");
  chk t (reg t "tx_ph" = (if n = 1 then 0 else 3)) "TX_PH after the first slot (got %d)" (reg t "tx_ph");
  let cur = ref want in
  for k = 2 to n do
    let got_nt = step ?word:(if clr = `In_phase && k = 2 then Some clr_pkt_w else None) t in
    if clr = `In_phase && k = 2 then cur := false;
    chk
      t
      (got_nt = None && reg t "crc_ok" = b2i !cur)
      "cycle without tick before CRC slot %d: CRC_OK %d (got %d)"
      k
      (b2i !cur)
      (reg t "crc_ok");
    let got = step ~tick:true t in
    emit_check k got false;
    chk t (reg t "crc_ok" = b2i !cur) "after CRC slot %d: CRC_OK %d (got %d)" k (b2i !cur) (reg t "crc_ok")
  done;
  chk t (reg t "tx_ph" = 0 && reg t "crc_p" = 0) "the CRC phase ends (TX_PH %d CRC_P %d)" (reg t "tx_ph") (reg t "crc_p");
  for k = 1 to 2 do
    let got = step ~tick:true t in
    chk
      t
      (got = None && reg t "crc_ok" = b2i !cur)
      "hold tick %d after the phase: no write, CRC_OK %d (got %d)"
      k
      (b2i !cur)
      (reg t "crc_ok")
  done
;;

(* mid: a phase of n slots opened without CRC_INIT (from the preset's CRC_R); CRC_INIT [b] applied at CRC slot [j]
   (2 <= j <= n) *)
let mid t ~w ~msb ~poly ~b ~xorout ~resid ~n ~j =
  config t ~be_ctl:tx_en ~w ~msb ~poly ~init:b ~xorout ~resid;
  let want = ok_of ~w b resid in
  let p = preset t ~w ~resid ~restore:b (not want) in
  ignore (step ~word:(outcrc_w n) t);
  let r = ref p in
  let cur = ref (not want) in
  for k = 1 to n do
    if k = j then ignore (step ~word:crc_init_w t);
    let got = step ~tick:true t in
    if k = j
    then (
      r := b land mask w;
      cur := want);
    let e, r' = crc_slot ~w ~msb ~xorout ~first:(k = 1) !r in
    r := r';
    chk
      t
      (got = Some e && reg t "crc_r" = r' && reg t "crc_ok" = b2i !cur)
      "CRC slot %d of %d%s: emits %d, CRC_R %x, CRC_OK %d (got %s, %x, %d)"
      k
      n
      (if k = j then " applying CRC_INIT" else "")
      (b2i e)
      r'
      (b2i !cur)
      (match got with
       | Some v -> string_of_int (b2i v)
       | None -> "no write")
      (reg t "crc_r")
      (reg t "crc_ok")
  done;
  ignore (step ~tick:true t);
  chk t (reg t "tx_ph" = 0 && reg t "crc_ok" = b2i want) "after the phase: TX_PH 0, CRC_OK %d" (b2i want)
;;

(* alone: CRC_INIT alone at a hold tick (TX_EN 1) or a no-direction tick (BE_CTL 0) *)
let alone t ~be_ctl ~w ~init ~resid =
  config t ~be_ctl:tx_en ~w ~msb:true ~poly:0 ~init ~xorout:0 ~resid;
  let want = ok_of ~w init resid in
  ignore (preset t ~w ~resid ~restore:init (not want));
  set t "be_ctl" be_ctl;
  ignore (step ~word:crc_init_w t);
  ignore (step t);
  chk t (reg t "crc_ok" = b2i (not want)) "no tick yet: CRC_OK unchanged";
  let got = step ~tick:true t in
  chk
    t
    (got = None && reg t "crc_r" = init land mask w && reg t "crc_ok" = b2i want)
    "CRC_INIT applied: CRC_R %x, CRC_OK %d (got %x, %d)"
    (init land mask w)
    (b2i want)
    (reg t "crc_r")
    (reg t "crc_ok")
;;

(* data: one data bit [b] with CRC_EN = 1, transmit (OUTB, data slot) or receive (VIS[VP_B] = vpin 0). Set-up at
   no-direction ticks (BE_CTL 0): CRC_INIT [r0] (CRC_OK = (r0 = RESID)), then CLR_PKT when the expected value is 1, so
   that CRC_OK before the data tick is the opposite of the expected value (a case expecting 0 uses r0 = RESID).
   [same_init]: a CRC_INIT request with that value applied at the data tick (step 2 before the data bit) *)
let data t ~rx ~w ~poly ~r0 ~same_init ~b ~resid =
  let be_ctl = crc_en lor if rx then rx_en else tx_en in
  config t ~be_ctl:0 ~w ~msb:true ~poly ~init:r0 ~xorout:0 ~resid;
  let base =
    match same_init with
    | Some v -> v land mask w
    | None -> r0 land mask w
  in
  let after = crc_step ~w ~poly base b in
  let want = after = resid land mask w in
  ignore (step ~word:crc_init_w t);
  ignore (step ~tick:true t);
  if want then ignore (step ~word:clr_pkt_w t);
  ignore (step t);
  chk
    t
    (reg t "crc_ok" = b2i (not want) && reg t "crc_r" = r0 land mask w)
    "set-up: CRC_OK %d, CRC_R %x (got %d, %x)"
    (b2i (not want))
    (r0 land mask w)
    (reg t "crc_ok")
    (reg t "crc_r");
  (match same_init with
   | Some v ->
     set t "crc_init" v;
     ignore (step ~word:crc_init_w t)
   | None -> ());
  set t "be_ctl" be_ctl;
  if rx then set t "vis" (b2i b) else ignore (step ~txh:b t);
  ignore (step t);
  let got = step ~tick:true t in
  set t "vis" 0;
  chk
    t
    ((if rx then got = None else got = Some b) && reg t "crc_r" = after && reg t "crc_ok" = b2i want)
    "data bit %d: CRC_R %x, CRC_OK %d (got CRC_R %x, CRC_OK %d)"
    (b2i b)
    after
    (b2i want)
    (reg t "crc_r")
    (reg t "crc_ok")
;;

(* phase: CRC_OK [v] (CRC_INIT alone, init [init]) then OUTCRC n: CRC_OK unchanged through the whole phase *)
let phase t ~w ~msb ~poly ~init ~xorout ~resid ~n =
  config t ~be_ctl:tx_en ~w ~msb ~poly ~init ~xorout ~resid;
  ignore (step ~word:crc_init_w t);
  ignore (step ~tick:true t);
  let v = ok_of ~w init resid in
  chk t (reg t "crc_ok" = b2i v) "CRC_INIT alone: CRC_OK %d" (b2i v);
  ignore (step ~word:(outcrc_w n) t);
  let r = ref (init land mask w) in
  let passes = ref 0 in
  for k = 1 to n do
    let got = step ~tick:true t in
    let e, r' = crc_slot ~w ~msb ~xorout ~first:(k = 1) !r in
    if k = 1 && (!r lxor xorout) land mask w = resid land mask w then incr passes;
    if r' = resid land mask w then incr passes;
    r := r';
    chk
      t
      (got = Some e && reg t "crc_r" = r' && reg t "crc_ok" = b2i v)
      "CRC slot %d of %d: emits %d, CRC_R %x, CRC_OK unchanged %d (got CRC_R %x, CRC_OK %d)"
      k
      n
      (b2i e)
      r'
      (b2i v)
      (reg t "crc_r")
      (reg t "crc_ok")
  done;
  chk t (reg t "tx_ph" = 0) "the phase ends";
  Printf.printf "   %s: CRC_R equal to CRC_RESID inside the phase %d time(s)\n%!" t.tag !passes
;;

let run variant =
  let t = make variant in
  let case = case t in
  let p3 = 0x5864 in
  (* the five parameter sets of the W7-T1 minimal reproduction: W 3, CRC_INIT 5, n 3 (name, XOROUT, RESID) *)
  let w3 =
    [ "mA", 0x0000, 0x0000; "mB", 0x0000, 0x0005; "mC", 0x0000, 0x0002; "mG", 0x0003, 0x0006; "mH", 0x0003, 0x0004 ]
  in
  (* W 5, CRC_INIT 0xFFF3 (0x13 masked), n 5: XOROUT 0 gives CRC_R 0x13 -> 0x06 after the first slot, XOROUT 0x0A
     gives 0x19 -> 0x12 *)
  let w5 =
    [ "w5x00r06", 0x0000, 0xFF06
    ; "w5x0Ar12", 0x000A, 0x0012
    ; "w5x00r13", 0x0000, 0x0013
    ; "w5x0Ar13", 0x000A, 0x0013
    ; "w5x0Ar19", 0x000A, 0x0019
    ]
  in
  (* W 16, CRC_MSB_OUT 0, CRC_INIT 0xA5C3, XOROUT 0x0F0F: 0xAACC -> 0x5566 after the first slot *)
  let w16 = [ "w16lsb-r5566", 0x0F0F, 0x5566; "w16lsb-rA5C3", 0x0F0F, 0xA5C3 ] in
  (* W 1 (parity), CRC_INIT 1, n 1: CRC_R 1 -> 0 *)
  let w1 = [ "w1n1-r0", 0, 0; "w1n1-r1", 0, 1 ] in
  List.iter
    (fun oc_first ->
      let o = if oc_first then "oc-first" else "init-first" in
      let io_set ~w ~msb ~poly ~init ~n ~ce ~clr (name, xorout, resid) =
        let sfx =
          match clr with
          | `At_tick -> "/clr-at-tick"
          | `In_phase -> "/clr-in-phase"
          | `None -> if ce then "/crc_en" else ""
        in
        case (Printf.sprintf "io/%s/%s%s" name o sfx) (fun t ->
          io t ~w ~msb ~poly ~init ~xorout ~resid ~n ~oc_first ~ce ~clr)
      in
      List.iter (fun s -> io_set ~w:3 ~msb:true ~poly:p3 ~init:0x0005 ~n:3 ~ce:false ~clr:`None s) w3;
      List.iter (fun s -> io_set ~w:5 ~msb:true ~poly:0x05 ~init:0xFFF3 ~n:5 ~ce:false ~clr:`None s) w5;
      List.iter (fun s -> io_set ~w:16 ~msb:false ~poly:0x8005 ~init:0xA5C3 ~n:16 ~ce:false ~clr:`None s) w16;
      List.iter (fun s -> io_set ~w:1 ~msb:true ~poly:1 ~init:1 ~n:1 ~ce:false ~clr:`None s) w1;
      List.iter
        (fun s -> io_set ~w:3 ~msb:true ~poly:p3 ~init:0x0005 ~n:1 ~ce:false ~clr:`None s)
        [ "mC-n1", 0, 2; "mB-n1", 0, 5 ];
      let mb = List.nth w3 1
      and mc = List.nth w3 2 in
      List.iter (fun s -> io_set ~w:3 ~msb:true ~poly:p3 ~init:0x0005 ~n:3 ~ce:true ~clr:`None s) [ mb; mc ];
      List.iter (fun s -> io_set ~w:3 ~msb:true ~poly:p3 ~init:0x0005 ~n:3 ~ce:false ~clr:`At_tick s) [ mb; mc ];
      io_set ~w:3 ~msb:true ~poly:p3 ~init:0x0005 ~n:3 ~ce:false ~clr:`In_phase mb)
    [ true; false ];
  (* CRC_INIT at a later CRC slot (row 2): W 5 CRC_INIT 0x13 at slot 3 of 5 (0x13 -> 0x06 after the slot); W 8
     CRC_MSB_OUT 0, CRC_INIT 0x5A at slot 2 of 8 (0x5A -> 0x2D) *)
  case "mid/w5-slot3-r13" (fun t -> mid t ~w:5 ~msb:true ~poly:0x05 ~b:0x13 ~xorout:0x0A ~resid:0x13 ~n:5 ~j:3);
  case "mid/w5-slot3-r06" (fun t -> mid t ~w:5 ~msb:true ~poly:0x05 ~b:0x13 ~xorout:0x0A ~resid:0x06 ~n:5 ~j:3);
  case "mid/w8lsb-slot2-r5A" (fun t -> mid t ~w:8 ~msb:false ~poly:0x07 ~b:0x5A ~xorout:0 ~resid:0x5A ~n:8 ~j:2);
  case "mid/w8lsb-slot2-r2D" (fun t -> mid t ~w:8 ~msb:false ~poly:0x07 ~b:0x5A ~xorout:0 ~resid:0x2D ~n:8 ~j:2);
  (* neighbours: CRC_INIT alone *)
  case "alone/hold/equal" (fun t -> alone t ~be_ctl:tx_en ~w:8 ~init:0xFFA5 ~resid:0x00A5);
  case "alone/hold/differ" (fun t -> alone t ~be_ctl:tx_en ~w:8 ~init:0xFFA5 ~resid:0x00A4);
  case "alone/no-direction/equal" (fun t -> alone t ~be_ctl:0 ~w:5 ~init:0x13 ~resid:0x13);
  case "alone/no-direction/differ" (fun t -> alone t ~be_ctl:0 ~w:5 ~init:0x13 ~resid:0x06);
  (* data bits (W 5, POLY 0x05): crc_step(0x13, 1) = 0x06, crc_step(0x13, 0) = 0x06 XOR 0x05 = 0x03 *)
  let dcase tag ~rx ~r0 ~same_init ~b ~resid =
    case tag (fun t -> data t ~rx ~w:5 ~poly:0x05 ~r0 ~same_init ~b ~resid)
  in
  dcase "data/tx/step-equal" ~rx:false ~r0:0x13 ~same_init:None ~b:true ~resid:0x06;
  dcase "data/tx/step-differ" ~rx:false ~r0:0x13 ~same_init:None ~b:false ~resid:0x13;
  dcase "data/tx/init-same-tick-equal" ~rx:false ~r0:0x0B ~same_init:(Some 0x13) ~b:false ~resid:0x03;
  dcase "data/tx/init-same-tick-differ" ~rx:false ~r0:0x13 ~same_init:(Some 0x13) ~b:true ~resid:0x13;
  dcase "data/rx/step-equal" ~rx:true ~r0:0x13 ~same_init:None ~b:false ~resid:0x03;
  dcase "data/rx/init-same-tick-differ" ~rx:true ~r0:0x13 ~same_init:(Some 0x13) ~b:true ~resid:0x13;
  (* a phase without CRC_INIT (W 5, CRC_INIT 0x13, XOROUT 0x0A: CRC_R 0x19 -> 0x12, 0x04, 0x08, 0x10, 0x00) *)
  let pcase tag resid = case tag (fun t -> phase t ~w:5 ~msb:true ~poly:0x05 ~init:0x13 ~xorout:0x0A ~resid ~n:5) in
  pcase "phase/ok1-stays" 0x13;
  pcase "phase/ok0-resid-xorout-step" 0x19;
  pcase "phase/ok0-resid-after-slot1" 0x12;
  pcase "phase/ok0-resid-after-slot2" 0x04;
  (* CLR_PKT alone *)
  case "clr/alone" (fun t ->
    config t ~be_ctl:tx_en ~w:8 ~msb:true ~poly:0x07 ~init:0x5A ~xorout:0 ~resid:0x5A;
    ignore (step ~word:crc_init_w t);
    ignore (step ~tick:true t);
    chk t (reg t "crc_ok" = 1) "CRC_INIT = RESID: CRC_OK 1";
    ignore (step ~word:clr_pkt_w t);
    chk t (reg t "crc_ok" = 0) "CLR_PKT: CRC_OK 0 from the next cycle";
    ignore (step ~tick:true t);
    chk t (reg t "crc_ok" = 0) "a hold tick does not recompute CRC_OK")
;;

let () =
  match Sys.argv with
  | [| _; "verilog"; file |] -> Rtl.output ~output_mode:(To_file file) Verilog (Engine.circuit ~index:0 ())
  | _ ->
    let vname =
      match Sys.argv with
      | [| _ |] -> "good"
      | [| _; v |] -> v
      | _ -> "?"
    in
    let variant = if vname = "good" then Some Engine.Variant.Good else List.assoc_opt vname Engine.Variant.planted in
    (match variant with
     | None ->
       Printf.eprintf
         "usage: %s [good|VARIANT] | %s verilog FILE\n  VARIANT: %s\n"
         Sys.argv.(0)
         Sys.argv.(0)
         (String.concat " " (List.map fst Engine.Variant.planted));
       exit 2
     | Some v ->
       Check.start (Printf.sprintf "crc_ok/%s" vname);
       run v;
       Check.finish ())
;;
