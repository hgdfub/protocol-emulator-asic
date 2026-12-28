(* W4-G step G1: V1 Cyclesim tests of the chip-boundary blocks (hw/README.md section 16.7), written from the contract
   of section 16 and docs/specs/isa.md at tag s13-w4a: §2.15.1-2.15.4 (configuration maps), §3.11.1-3.11.2 (readback,
   the OE-flip tables), §3.12.3 (edge history), §9.5-9.8 (crossbar, pad equations, open-drain, LISTEN), §9.10 (reset
   values, rejections), A.6.6 and A.8 (write-events OP), §2.17 and §3.13 (cycle counter, reset release); rd RD-35,
   RD-36, RD-40, RD-41, RD-83. Expected values are transcriptions of that text written here (the functions ref_...) or
   literal values; no expected value is computed by an RTL module. Every loop runs a fixed number of cycles.

   usage: test_boundary.exe GROUP [good|VARIANT]
     GROUP   = pads readback vis listen (circuit Crossbar.circuit), chipcfg judge (Chip_cfg), cycle (Cycle_counter),
               evt (Evt.create with Evt.host_pair), chip reset (Chip.circuit Chip.Config.sim)
     VARIANT = a planted defect of the group's module (Crossbar.Variant.planted, Chip_cfg.Variant.planted,
               Cycle_counter.Variant.planted, Evt.Host_variant.planted): must FAIL; groups chip and reset take none *)

open Hardcaml
module R = Protoemu_rtl
module Crossbar = R.Crossbar
module Chip_cfg = R.Chip_cfg
module Cycle_counter = R.Cycle_counter
module Evt = R.Evt
module Params = R.Params
module Chip = R.Chip

let bit v k = (v lsr k) land 1 = 1
let b2i b = if b then 1 else 0
let mask w = if w >= 62 then -1 else (1 lsl w) - 1

(* ------------------------------------------------------------------------------------------------ *)
(* simulation helpers                                                                                *)

type sim =
  { sim : Cyclesim.t_port_list
  ; ins : (string, Bits.t ref) Hashtbl.t
  ; outs : (string * Bits.t ref) list (* values of the current cycle, before its clock edge *)
  ; tag : string
  }

let make ~tag ~good ~inputs circuit =
  let sim = Cyclesim.create ~config:Cyclesim.Config.trace_all circuit in
  let ins = Hashtbl.of_seq (List.to_seq (Cyclesim.in_ports sim)) in
  let miss = List.filter (fun n -> not (Hashtbl.mem ins n)) inputs in
  if miss <> [] then Printf.printf "   note: inputs not read by this circuit: %s\n%!" (String.concat " " miss);
  if good then Check.check (miss = []) "%s: inputs missing from the good circuit: %s" tag (String.concat " " miss);
  { sim; ins; outs = Cyclesim.out_ports ~clock_edge:Before sim; tag }
;;

let set s name w v =
  match Hashtbl.find_opt s.ins name with
  | Some r -> r := Bits.of_int ~width:w (v land mask w)
  | None -> ()
;;

let get s name =
  match List.assoc_opt name s.outs with
  | Some r -> Bits.to_int !r
  | None ->
    Check.check false "%s: no output %s" s.tag name;
    0
;;

(* the combinational values of the current cycle (registers as held in it); then its clock edge *)
let before s =
  Cyclesim.cycle_check s.sim;
  Cyclesim.cycle_before_clock_edge s.sim
;;

let edge s =
  Cyclesim.cycle_at_clock_edge s.sim;
  Cyclesim.cycle_after_clock_edge s.sim
;;

(* an internal signal (register or named wire) by name; None if there is not exactly one *)
let node s name = Lookup.value s.sim name

let node_is s ~what name want =
  match node s name with
  | Some v -> Check.check (v = want) "%s %s: %s = 0x%x, expected 0x%x" s.tag what name v want
  | None -> Check.check false "%s %s: no unique signal %s" s.tag what name
;;

let poke s name v =
  match Lookup.find s.sim name with
  | [ t ] ->
    (match Cyclesim.lookup_reg s.sim t with
     | Some r ->
       Cyclesim.Reg.of_int r (v land mask (Signal.width t.Cyclesim.Traced.signal));
       true
     | None ->
       Check.check false "%s: %s is not a register" s.tag name;
       false)
  | l ->
    Check.check false "%s: %d registers named %s, expected 1" s.tag (List.length l) name;
    false
;;

(* module circuits: R+C reset with rst_sync_n low over Cyclesim.reset and two clock edges, then released *)
let module_reset s =
  set s "rst_sync_n" 1 0;
  Cyclesim.reset s.sim;
  for _ = 1 to 2 do
    before s;
    edge s
  done;
  set s "rst_sync_n" 1 1
;;

let counter () = ref 0
let bump c = incr c

(* ------------------------------------------------------------------------------------------------ *)
(* the crossbar: inputs, the §9.6 transcription, the §3.11.1 transcription                          *)

type xin =
  { m : int (* 13 bits *)
  ; listen_en : bool
  ; uo : int array (* 7 selects, 5 bits *)
  ; uio : int array (* 8 selects, 4 bits *)
  ; vout : int (* 12 bits, 4n+i *)
  ; voe : int
  ; od : int
  ; shadow : int (* 3 bits *)
  ; insel : int array (* 12, index 4n+v *)
  ; attn : bool
  ; trig : bool
  }

let xin0 () =
  { m = 0
  ; listen_en = false
  ; uo = Array.make 7 0
  ; uio = Array.make 8 0
  ; vout = 0
  ; voe = 0
  ; od = 0
  ; shadow = 0
  ; insel = Array.make 12 0
  ; attn = false
  ; trig = false
  }
;;

let pack ~w a = snd (Array.fold_left (fun (k, acc) v -> k + 1, acc lor ((v land mask w) lsl (w * k))) (0, 0) a)

let crossbar_inputs =
  [ "rst_sync_n"; "m"; "listen_en"; "osel_uo"; "osel_uio"; "vout"; "voe"; "od"; "shadow"; "insel"; "attn"; "trig_out" ]
;;

let drive_x s x =
  set s "m" 13 x.m;
  set s "listen_en" 1 (b2i x.listen_en);
  set s "osel_uo" 35 (pack ~w:5 x.uo);
  set s "osel_uio" 32 (pack ~w:4 x.uio);
  set s "vout" 12 x.vout;
  set s "voe" 12 x.voe;
  set s "od" 12 x.od;
  set s "shadow" 3 x.shadow;
  set s "insel" 48 (pack ~w:4 x.insel);
  set s "attn" 1 (b2i x.attn);
  set s "trig_out" 1 (b2i x.trig)
;;

type pads =
  { p_uo : int
  ; p_uio_out : int
  ; p_uio_oe : int
  ; p_sd : int
  }

(* isa §9.8: LISTEN = LISTEN_EN AND V[4] (M[4], RD-40) *)
let ref_listen x = x.listen_en && bit x.m 4

(* isa §9.6 tables; §9.5 rule 1 (codes 15-19 on uo_out: the boundary drives 0); RD-35 (uio 15, uo 20-31: 0) *)
let ref_pads x =
  let listen = ref_listen x in
  let vp s =
    let k = s - 1 in
    bit x.vout k, bit x.voe k, bit x.od k, bit x.shadow (k / 4)
  in
  let uio j =
    let s = x.uio.(j) in
    if s >= 1 && s <= 12
    then (
      let out, oe, od, sh = vp s in
      let eoe = if od then oe && not out else oe in
      let pe = eoe && (not sh) && not listen in
      pe, (if od then false else out), pe && not od)
    else if s = 13
    then not listen, x.attn, not listen
    else if s = 14
    then not listen, x.trig, not listen
    else false, false, false
  in
  let uo k =
    let s = x.uo.(k) in
    if s >= 1 && s <= 12
    then (
      let out, oe, od, sh = vp s in
      (not od) && out && oe && (not sh) && not listen)
    else if s = 13
    then x.attn
    else if s = 14
    then x.trig
    else false
  in
  let fold n f = List.fold_left (fun acc k -> acc lor (b2i (f k) lsl k)) 0 (List.init n Fun.id) in
  { p_uo = fold 7 uo
  ; p_uio_oe = fold 8 (fun j -> let oe, _, _ = uio j in oe)
  ; p_uio_out = fold 8 (fun j -> let _, out, _ = uio j in out)
  ; p_sd = fold 8 (fun j -> let _, _, sd = uio j in sd)
  }
;;

(* isa §3.11.1 readback stages and §3.12.3 VIS_PREV, R+C reset 0 *)
type rb =
  { mutable rbv1 : int
  ; mutable rbv2 : int
  ; mutable rbe1 : int
  ; mutable rbe2 : int
  ; mutable vprev : int
  }

let rb0 () = { rbv1 = 0; rbv2 = 0; rbe1 = 0; rbe2 = 0; vprev = 0 }

let ref_vis st x =
  List.fold_left
    (fun acc j ->
      let b = if bit st.rbe2 j then bit st.rbv2 j else bit x.m (5 + j) in
      acc lor (b2i b lsl (5 + j)))
    (x.m land 0x1F)
    (List.init 8 Fun.id)
;;

(* per core n, vpin v: VIS[INSEL_v], 0 for INSEL 13-15 (RD-35) *)
let ref_core_sel src x =
  List.fold_left
    (fun acc k ->
      let c = x.insel.(k) in
      acc lor (b2i (c <= 12 && bit src c) lsl k))
    0
    (List.init 12 Fun.id)
;;

let ref_step st x ~reset =
  if reset
  then (
    st.rbv1 <- 0;
    st.rbv2 <- 0;
    st.rbe1 <- 0;
    st.rbe2 <- 0;
    st.vprev <- 0)
  else (
    let p = ref_pads x in
    let vis = ref_vis st x in
    st.rbv2 <- st.rbv1;
    st.rbe2 <- st.rbe1;
    st.rbv1 <- p.p_uio_out;
    st.rbe1 <- p.p_sd;
    st.vprev <- vis)
;;

(* one cycle of the crossbar against the transcriptions: every output and the named stages *)
let x_cycle s st x ~what ~reset =
  drive_x s x;
  set s "rst_sync_n" 1 (if reset then 0 else 1);
  before s;
  let p = ref_pads x in
  let vis = ref_vis st x in
  let eq name got want = Check.check (got = want) "%s %s: %s = 0x%x, expected 0x%x" s.tag what name got want in
  eq "uo_out_lo" (get s "uo_out_lo") p.p_uo;
  eq "uio_out" (get s "uio_out") p.p_uio_out;
  eq "uio_oe" (get s "uio_oe") p.p_uio_oe;
  eq "listen" (get s "listen") (b2i (ref_listen x));
  eq "mask" (get s "mask") st.rbe2;
  eq "vis" (get s "vis") (ref_core_sel vis x);
  eq "vis_prev" (get s "vis_prev") (ref_core_sel st.vprev x);
  node_is s ~what "chip_sd" p.p_sd;
  node_is s ~what "chip_vis" vis;
  node_is s ~what "chip_rbv1" st.rbv1;
  node_is s ~what "chip_rbv2" st.rbv2;
  node_is s ~what "chip_rbe1" st.rbe1;
  node_is s ~what "chip_rbe2" st.rbe2;
  node_is s ~what "chip_vis_prev" st.vprev;
  edge s;
  ref_step st x ~reset
;;

let rand_x rng =
  let r n = Random.State.int rng n in
  { m = (r 0x2000 land lnot 0x10) lor (if r 3 = 0 then 0x10 else 0)
  ; listen_en = r 2 = 0
  ; uo = Array.init 7 (fun _ -> if r 8 = 0 then 20 + r 12 else r 20)
  ; uio = Array.init 8 (fun _ -> r 16)
  ; vout = r 4096
  ; voe = r 4096 lor r 4096
  ; od = r 4096 land r 4096
  ; shadow = r 8 land r 8
  ; insel = Array.init 12 (fun _ -> if r 8 = 0 then 13 + r 3 else r 13)
  ; attn = r 2 = 0
  ; trig = r 2 = 0
  }
;;

(* two cycles with rst_sync_n low (the R+C clear, no Cyclesim.reset) and idle inputs, unchecked; afterwards every stage
   and VIS_PREV is 0, the state of [rb0 ()] *)
let x_reset s =
  for _ = 1 to 2 do
    drive_x s (xin0 ());
    set s "rst_sync_n" 1 0;
    before s;
    edge s
  done;
  set s "rst_sync_n" 1 1
;;

let crossbar_sim ~variant ~tag =
  let s =
    make ~tag ~good:(variant = Crossbar.Variant.Good) ~inputs:crossbar_inputs (Crossbar.circuit ~variant ())
  in
  drive_x s (xin0 ());
  module_reset s;
  s
;;

(* literal checks of the combinational pads in the current cycle (no reference function) *)
let x_lit s x ~what ~uo ~uio_out ~uio_oe =
  drive_x s x;
  before s;
  let eq name got want = Check.check (got = want) "%s %s: %s = 0x%x, expected 0x%x" s.tag what name got want in
  (match uo with
   | Some v -> eq "uo_out_lo" (get s "uo_out_lo") v
   | None -> ());
  (match uio_out with
   | Some v -> eq "uio_out" (get s "uio_out") v
   | None -> ());
  (match uio_oe with
   | Some v -> eq "uio_oe" (get s "uio_oe") v
   | None -> ());
  edge s
;;

let group_pads ~variant =
  let s = crossbar_sim ~variant ~tag:"pads" in
  (* directed: every code on every pad, every source 1 (push-pull, DRIVE, LISTEN off) *)
  let ones = { (xin0 ()) with vout = 0xFFF; voe = 0xFFF; attn = true; trig = true } in
  for k = 0 to 6 do
    for c = 0 to 31 do
      let uo = Array.make 7 0 in
      uo.(k) <- c;
      let want = if (c >= 1 && c <= 14) then 1 lsl k else 0 in
      x_lit s { ones with uo } ~what:(Printf.sprintf "uo_out[%d] code %d, sources 1" k c) ~uo:(Some want) ~uio_out:None ~uio_oe:None;
      (* open-drain vpins never reach uo_out (structural backstop, §9.7) *)
      let want_od = if c = 13 || c = 14 then 1 lsl k else 0 in
      x_lit s { ones with uo; od = 0xFFF } ~what:(Printf.sprintf "uo_out[%d] code %d, every vpin open-drain" k c)
        ~uo:(Some want_od) ~uio_out:None ~uio_oe:None;
      x_lit s { ones with uo; vout = 0; voe = 0; attn = false; trig = false }
        ~what:(Printf.sprintf "uo_out[%d] code %d, sources 0" k c) ~uo:(Some 0) ~uio_out:None ~uio_oe:None
    done
  done;
  for j = 0 to 7 do
    for c = 0 to 15 do
      let uio = Array.make 8 0 in
      uio.(j) <- c;
      let in_ c lo hi = c >= lo && c <= hi in
      let w b = if b then 1 lsl j else 0 in
      x_lit s { ones with uio } ~what:(Printf.sprintf "uio[%d] code %d, sources 1" j c)
        ~uo:None ~uio_out:(Some (w (in_ c 1 14))) ~uio_oe:(Some (w (in_ c 1 14)));
      (* open-drain vpins pulling low: OE on, value 0 *)
      x_lit s { ones with uio; od = 0xFFF; vout = 0 } ~what:(Printf.sprintf "uio[%d] code %d, open-drain pulling low" j c)
        ~uo:None ~uio_out:(Some (w (in_ c 13 14))) ~uio_oe:(Some (w (in_ c 1 14)));
      (* open-drain vpins released (out = 1): OE off *)
      x_lit s { ones with uio; od = 0xFFF } ~what:(Printf.sprintf "uio[%d] code %d, open-drain released" j c)
        ~uo:None ~uio_out:(Some (w (in_ c 13 14))) ~uio_oe:(Some (w (in_ c 13 14)));
      (* every core in SHADOW: vpins gated, ATTN/TRIG_OUT still drive *)
      x_lit s { ones with uio; shadow = 7 } ~what:(Printf.sprintf "uio[%d] code %d, every core SHADOW" j c)
        ~uo:None ~uio_out:(Some (w (in_ c 1 14))) ~uio_oe:(Some (w (in_ c 13 14)))
    done
  done;
  (* random vectors against the transcription *)
  let rng = Random.State.make [| 4711 |] in
  let cov_listen_instr = counter ()
  and cov_od_low = counter ()
  and cov_shadow = counter ()
  and cov_uio15 = counter ()
  and cov_trace = counter ()
  and cov_unused = counter () in
  let st = rb0 () in
  for n = 1 to 30000 do
    let x = rand_x rng in
    let listen = ref_listen x in
    Array.iter (fun c -> if listen && (c = 13 || c = 14) then bump cov_listen_instr) x.uo;
    Array.iter
      (fun c ->
        if c >= 1 && c <= 12
        then (
          let k = c - 1 in
          if bit x.od k && bit x.voe k && (not (bit x.vout k)) && (not (bit x.shadow (k / 4))) && not listen
          then bump cov_od_low;
          if bit x.shadow (k / 4) && bit x.voe k && not (bit x.od k) then bump cov_shadow);
        if c = 15 then bump cov_uio15)
      x.uio;
    Array.iter (fun c -> if c >= 15 && c <= 19 then bump cov_trace else if c >= 20 then bump cov_unused) x.uo;
    x_cycle s st x ~what:(Printf.sprintf "random vector %d" n) ~reset:false
  done;
  Check.covered "LISTEN with ATTN/TRIG_OUT on uo_out" !cov_listen_instr;
  Check.covered "open-drain vpin pulling a uio pad low" !cov_od_low;
  Check.covered "SHADOW gating a push-pull vpin on uio" !cov_shadow;
  Check.covered "uio code 15" !cov_uio15;
  Check.covered "uo_out codes 15-19" !cov_trace;
  Check.covered "uo_out codes 20-31" !cov_unused
;;

let group_readback ~variant =
  let s = crossbar_sim ~variant ~tag:"readback" in
  let st = rb0 () in
  let lit_vis ~what ~mask_want ~vis0_want x =
    drive_x s x;
    before s;
    Check.check (get s "mask" land 0x04 = mask_want lsl 2) "%s %s: mask[2] = %d, expected %d" s.tag what
      ((get s "mask" lsr 2) land 1) mask_want;
    Check.check (get s "vis" land 1 = vis0_want) "%s %s: core 0 vis[0] (INSEL 7 = uio[2]) = %d, expected %d" s.tag what
      (get s "vis" land 1) vis0_want;
    edge s
  in
  (* uio[2] selects vpin 3 of core 1 (code 8, bit 7); core 0 vpin 0 reads VIS[7] (uio[2]) *)
  let base = { (xin0 ()) with insel = Array.init 12 (fun k -> if k = 0 then 7 else 0) } in
  base.uio.(2) <- 8;
  (* λ = 3 (§3.11.1): push-pull, OE 1, out 0, the external level 1; out changes to 1 in cycle q *)
  let x0 = { base with voe = 1 lsl 7; vout = 0; m = 1 lsl 7 } in
  for k = 1 to 4 do
    lit_vis ~what:(Printf.sprintf "lambda settle %d" k) ~mask_want:(if k >= 3 then 1 else 0)
      ~vis0_want:(if k >= 3 then 0 else 1) x0
  done;
  let x1 = { x0 with vout = 1 lsl 7 } in
  List.iteri
    (fun d want -> lit_vis ~what:(Printf.sprintf "lambda: out 0 -> 1 in q, cycle q+%d" d) ~mask_want:1 ~vis0_want:want x1)
    [ 0; 0; 1; 1 ];
  (* §3.11.2 OE 1 -> 0, from the push-pull state above (out 1, OE 1, mask 1), external level 0: mask 1, 1, then 0
     from q+2 with VIS = V *)
  let off = { base with voe = 0; vout = 1 lsl 7; m = 0 } in
  List.iteri
    (fun d (mw, vw) -> lit_vis ~what:(Printf.sprintf "OE 1->0 in q, cycle q+%d" d) ~mask_want:mw ~vis0_want:vw off)
    [ 1, 1; 1, 1; 0, 0; 0, 0 ];
  (* §3.11.2 OE 0 -> 1 (value y = 1, external level 0): mask 0, 0, then 1 from q+2 with VIS = y *)
  let on = { off with voe = 1 lsl 7 } in
  List.iteri
    (fun d (mw, vw) -> lit_vis ~what:(Printf.sprintf "OE 0->1 in q, cycle q+%d" d) ~mask_want:mw ~vis0_want:vw on)
    [ 0, 0; 0, 0; 1, 1; 1, 1 ];
  (* then the same vpin open-drain, pulling low, external level 1: the mask falls 2 cycles later and stays 0 (an
     open-drain source is never masked, §9.7), so VIS reads the external level *)
  let odx = { base with od = 1 lsl 7; voe = 1 lsl 7; vout = 0; m = 1 lsl 7 } in
  List.iteri
    (fun d (mw, vw) -> lit_vis ~what:(Printf.sprintf "open-drain pulling low from q, cycle q+%d" d) ~mask_want:mw ~vis0_want:vw odx)
    [ 1, 1; 1, 1; 0, 1; 0, 1; 0, 1; 0, 1 ];
  (* the stage registers were driven outside the reference: restart both from a reset *)
  x_reset s;
  (* random sequences: the state changes every few cycles so that the stages settle and flip; one mid-run R+C reset
     (rst_sync_n low for 2 cycles, no Cyclesim.reset) per seed *)
  List.iter
    (fun seed ->
      let rng = Random.State.make [| seed; 33 |] in
      let x = ref (rand_x rng) in
      for n = 1 to 5000 do
        if Random.State.int rng 4 = 0 then x := rand_x rng
        else x := { !x with m = Random.State.int rng 0x2000 };
        if n = 2502
        then (
          (* the release cycle: every stage and VIS_PREV read 0 (literal) *)
          drive_x s !x;
          set s "rst_sync_n" 1 1;
          before s;
          List.iter
            (fun nm -> node_is s ~what:(Printf.sprintf "seed %d, release cycle after the mid-run reset" seed) nm 0)
            [ "chip_rbv1"; "chip_rbv2"; "chip_rbe1"; "chip_rbe2"; "chip_vis_prev" ];
          Check.check (get s "mask" = 0) "readback seed %d, release cycle: mask = 0x%02x, expected 0" seed (get s "mask");
          edge s;
          ref_step st !x ~reset:false)
        else (
          let reset = n >= 2500 && n < 2502 in
          x_cycle s st !x ~what:(Printf.sprintf "seed %d cycle %d%s" seed n (if reset then " (rst_sync_n low)" else "")) ~reset)
      done)
    [ 1; 2 ]
;;

let group_vis ~variant =
  let s = crossbar_sim ~variant ~tag:"vis" in
  (* no pad drives (selects 0), so VIS = m; INSEL code c of every vpin, every core *)
  let prev = ref 0 in
  List.iter
    (fun m ->
      for c = 0 to 15 do
        let x = { (xin0 ()) with m; insel = Array.make 12 c } in
        drive_x s x;
        before s;
        let want src = if c <= 12 && bit src c then 0xFFF else 0 in
        Check.check (get s "vis" = want m) "vis: m = 0x%04x, INSEL %d: vis = 0x%03x, expected 0x%03x" m c (get s "vis") (want m);
        Check.check (get s "vis_prev" = want !prev) "vis: previous m = 0x%04x, INSEL %d: vis_prev = 0x%03x, expected 0x%03x"
          !prev c (get s "vis_prev") (want !prev);
        edge s;
        prev := m
      done)
    [ 0x1FFF; 0; 0x1555; 0x0AAA; 0x1FFF; 0x1000; 0x0010 ];
  (* random INSEL per vpin and random readback state against the transcriptions *)
  let st = rb0 () in
  x_reset s;
  let rng = Random.State.make [| 99 |] in
  let cov = counter () in
  let x = ref (rand_x rng) in
  for n = 1 to 20000 do
    x := { (if Random.State.int rng 3 = 0 then rand_x rng else !x) with
           insel = Array.init 12 (fun _ -> Random.State.int rng 16); m = Random.State.int rng 0x2000 };
    Array.iter (fun c -> if c >= 13 then bump cov) (!x).insel;
    x_cycle s st !x ~what:(Printf.sprintf "random cycle %d" n) ~reset:false
  done;
  Check.covered "INSEL 13-15" !cov
;;

let group_listen ~variant =
  let s = crossbar_sim ~variant ~tag:"listen" in
  (* uio[0] = core 0 vpin 0 (push-pull, out = oe = 1), uio[1] = ATTN, uio[2] = TRIG_OUT; the same on uo_out[0..2] *)
  let x = { (xin0 ()) with vout = 1; voe = 1; attn = true; trig = true } in
  x.uio.(0) <- 1;
  x.uio.(1) <- 13;
  x.uio.(2) <- 14;
  x.uo.(0) <- 1;
  x.uo.(1) <- 13;
  x.uo.(2) <- 14;
  List.iter
    (fun (en, m4) ->
      let listen = en && m4 in
      let y = { x with listen_en = en; m = (if m4 then 0x10 else 0) } in
      let what = Printf.sprintf "LISTEN_EN %d, M[4] %d" (b2i en) (b2i m4) in
      drive_x s y;
      before s;
      Check.check (get s "listen" = b2i listen) "listen %s: listen = %d, expected %d" what (get s "listen") (b2i listen);
      node_is s ~what "chip_listen" (b2i listen);
      let want_oe = if listen then 0 else 0x7 in
      Check.check (get s "uio_oe" = want_oe) "listen %s: uio_oe = 0x%02x, expected 0x%02x" what (get s "uio_oe") want_oe;
      Check.check (get s "uio_out" = 0x7) "listen %s: uio_out = 0x%02x, expected 0x07 (values are not gated)" what (get s "uio_out");
      let want_uo = if listen then 0x6 else 0x7 in
      Check.check (get s "uo_out_lo" = want_uo) "listen %s: uo_out = 0x%02x, expected 0x%02x" what (get s "uo_out_lo") want_uo;
      edge s)
    [ false, false; false, true; true, false; true, true; false, true; true, true ]
;;

(* ------------------------------------------------------------------------------------------------ *)
(* the chip configuration table                                                                      *)

type ctab =
  { t_uo : int array
  ; t_uio : int array
  ; mutable t_len : bool
  }

let ctab0 () = { t_uo = Array.make 7 0; t_uio = Array.make 8 0; t_len = true }

(* isa §2.15.4: the fields each chip address holds *)
let ref_write t ~a ~data =
  let f lo w = (data lsr lo) land mask w in
  match a with
  | 0 | 1 -> for q = 0 to 2 do t.t_uo.((3 * a) + q) <- f (5 * q) 5 done
  | 2 -> t.t_uo.(6) <- f 0 5
  | 3 | 4 -> for q = 0 to 3 do t.t_uio.((4 * (a - 3)) + q) <- f (4 * q) 4 done
  | 5 -> t.t_len <- bit data 0
  | _ -> ()
;;

let group_chipcfg ~variant =
  let s =
    make ~tag:"chipcfg" ~good:(variant = Chip_cfg.Variant.Good) ~inputs:[ "rst_sync_n"; "wr"; "a"; "data" ]
      (Chip_cfg.circuit ~variant ())
  in
  let t = ctab0 () in
  let cycle ~what ~wr ~a ~data ~reset =
    set s "wr" 1 (b2i wr);
    set s "a" 6 a;
    set s "data" 16 data;
    set s "rst_sync_n" 1 (if reset then 0 else 1);
    before s;
    Check.check (get s "osel_uo" = pack ~w:5 t.t_uo) "chipcfg %s: osel_uo = 0x%09x, expected 0x%09x" what (get s "osel_uo") (pack ~w:5 t.t_uo);
    Check.check (get s "osel_uio" = pack ~w:4 t.t_uio) "chipcfg %s: osel_uio = 0x%08x, expected 0x%08x" what (get s "osel_uio") (pack ~w:4 t.t_uio);
    Check.check (get s "listen_en" = b2i t.t_len) "chipcfg %s: listen_en = %d, expected %d" what (get s "listen_en") (b2i t.t_len);
    node_is s ~what "chip_listen_en_cpl" (b2i (not t.t_len));
    for k = 0 to 6 do node_is s ~what (Printf.sprintf "chip_osel_uo_%d" k) t.t_uo.(k) done;
    for j = 0 to 7 do node_is s ~what (Printf.sprintf "chip_osel_uio_%d" j) t.t_uio.(j) done;
    edge s;
    if reset
    then (
      Array.fill t.t_uo 0 7 0;
      Array.fill t.t_uio 0 8 0;
      t.t_len <- true)
    else if wr
    then ref_write t ~a ~data
  in
  set s "wr" 1 0;
  module_reset s;
  cycle ~what:"after reset" ~wr:false ~a:0 ~data:0 ~reset:false;
  (* literal values, read in the cycle after each write (wr = 0 there, so the reference does not move): OSEL_UO_C
     keeps data[4:0] only; LISTEN_CTL stores bit 0, complemented; 0x06 and wr = 0 store nothing *)
  let lit ~what f =
    set s "wr" 1 0;
    set s "rst_sync_n" 1 1;
    before s;
    f what;
    edge s
  in
  cycle ~what:"write 0x02 0xFFE5" ~wr:true ~a:2 ~data:0xFFE5 ~reset:false;
  lit ~what:"after 0x02 <- 0xFFE5" (fun what ->
    Check.check (get s "osel_uo" = 5 lsl 30) "chipcfg %s: osel_uo = 0x%09x, expected 0x140000000 (uo_out[6] = 5 only)" what (get s "osel_uo"));
  cycle ~what:"write 0x05 0xFFFE" ~wr:true ~a:5 ~data:0xFFFE ~reset:false;
  lit ~what:"after 0x05 <- 0xFFFE" (fun what ->
    Check.check (get s "listen_en" = 0) "chipcfg %s: listen_en = %d, expected 0" what (get s "listen_en");
    node_is s ~what "chip_listen_en_cpl" 1);
  cycle ~what:"write 0x06 0xFFFF" ~wr:true ~a:6 ~data:0xFFFF ~reset:false;
  cycle ~what:"wr = 0 with 0x00 0x7FFF" ~wr:false ~a:0 ~data:0x7FFF ~reset:false;
  lit ~what:"after 0x06 <- 0xFFFF and an idle 0x00" (fun what ->
    Check.check (get s "osel_uo" = 5 lsl 30) "chipcfg %s: osel_uo = 0x%09x, expected 0x140000000" what (get s "osel_uo");
    Check.check (get s "osel_uio" = 0) "chipcfg %s: osel_uio = 0x%08x, expected 0" what (get s "osel_uio"));
  cycle ~what:"write 0x04 0xFEDC" ~wr:true ~a:4 ~data:0xFEDC ~reset:false;
  lit ~what:"after 0x04 <- 0xFEDC" (fun what ->
    Check.check (get s "osel_uio" = 0xFEDC0000) "chipcfg %s: osel_uio = 0x%08x, expected 0xFEDC0000" what (get s "osel_uio"));
  cycle ~what:"write 0x00 0xFFFF" ~wr:true ~a:0 ~data:0xFFFF ~reset:false;
  lit ~what:"after 0x00 <- 0xFFFF" (fun what ->
    Check.check (get s "osel_uo" land 0x7FFF = 0x7FFF) "chipcfg %s: osel_uo[14:0] = 0x%04x, expected 0x7FFF" what (get s "osel_uo" land 0x7FFF));
  (* random writes, one mid-run reset *)
  let rng = Random.State.make [| 5 |] in
  for n = 1 to 4000 do
    let r k = Random.State.int rng k in
    let wr = r 2 = 0 in
    let a = if r 4 = 0 then r 64 else r 6 in
    let data = r 0x10000 in
    let reset = n >= 2000 && n < 2002 in
    cycle ~what:(Printf.sprintf "random cycle %d" n) ~wr ~a ~data ~reset
  done
;;

(* ------------------------------------------------------------------------------------------------ *)
(* the write-config judge (hw/README.md 16.2.2)                                                      *)

(* isa §2.15.3: addresses of the per-core map; 0x18, 0x19 only on a core with a shadow unit *)
let ref_core_used (p : Params.t) n a =
  match a with
  | 0x00 | 0x01 | 0x02 | 0x03 | 0x04 | 0x05 | 0x06 | 0x08 | 0x09 | 0x0A | 0x0B | 0x0C | 0x0D | 0x0E | 0x10 | 0x11
  | 0x12 | 0x13 | 0x14 | 0x15 -> true
  | 0x18 | 0x19 -> bit p.shd_present n
  | _ -> false
;;

let exists n f = List.exists f (List.init n Fun.id)

let ref_reject (p : Params.t) ~unit ~a ~data ~uo ~od =
  let bad_uo c = c >= 20 || (c >= 1 && c <= 12 && bit od (c - 1)) in
  let f lo w = (data lsr lo) land mask w in
  if unit = 3
  then (
    match a with
    | 0 | 1 -> exists 3 (fun q -> bad_uo (f (5 * q) 5))
    | 2 -> bad_uo (f 0 5)
    | 3 | 4 -> exists 4 (fun q -> f (4 * q) 4 = 15)
    | 5 -> false
    | _ -> true)
  else (
    let n = unit in
    (not (ref_core_used p n a))
    || (a = 0x11 && exists 4 (fun v -> f (4 * v) 4 >= 13))
    || (a = 0x12 && exists 4 (fun i -> bit data i && Array.exists (fun c -> c = 1 + (4 * n) + i) uo))
    || (a = 0x13 && bit data 5 && not (bit p.pkt_hw n)))
;;

let group_judge ~variant =
  let builds =
    [ "w4_w5", Params.w4_w5
    ; "pkt_hw 0b001", { Params.w4_w5 with Params.pkt_hw = 0b001 }
    ; "shd 0b111", { Params.w4_w5 with Params.shd_present = 0b111 }
    ; "shd 0b000", { Params.w4_w5 with Params.shd_present = 0b000 }
    ]
  in
  List.iter
    (fun (bname, p) ->
      let s =
        make ~tag:("judge " ^ bname) ~good:(variant = Chip_cfg.Variant.Good)
          ~inputs:[ "unit"; "a"; "data"; "osel_uo"; "vpin_od" ] (Chip_cfg.judge_circuit ~variant p)
      in
      let rej = counter ()
      and acc = counter () in
      let judge ~what ~unit ~a ~data ~uo ~od ~want =
        set s "unit" 2 unit;
        set s "a" 6 a;
        set s "data" 16 data;
        set s "osel_uo" 35 (pack ~w:5 uo);
        set s "vpin_od" 12 od;
        before s;
        let got = get s "reject" in
        Check.check (got = b2i want) "judge %s %s: unit %d a 0x%02x data 0x%04x osel_uo %s od 0x%03x: reject = %d, expected %d"
          bname what unit a data (String.concat "," (Array.to_list (Array.map string_of_int uo))) od got (b2i want);
        if want then bump rej else bump acc;
        edge s
      in
      let z = Array.make 7 0 in
      let ref_j ~unit ~a ~data ~uo ~od = ref_reject p ~unit ~a ~data ~uo ~od in
      (* literal cases *)
      judge ~what:"OSEL_UO_A selects vpin 0, OD[0] = 1 (rejection 1)" ~unit:3 ~a:0 ~data:1 ~uo:z ~od:1 ~want:true;
      judge ~what:"OSEL_UO_A selects vpin 0, OD[0] = 0" ~unit:3 ~a:0 ~data:1 ~uo:z ~od:0 ~want:false;
      judge ~what:"OSEL_UO_C data[9:5] = 31 is reserved" ~unit:3 ~a:2 ~data:(31 lsl 5) ~uo:z ~od:0 ~want:false;
      judge ~what:"OSEL_UO_B field 2 = 20" ~unit:3 ~a:1 ~data:(20 lsl 10) ~uo:z ~od:0 ~want:true;
      judge ~what:"OSEL_UO_B field 2 = 19" ~unit:3 ~a:1 ~data:(19 lsl 10) ~uo:z ~od:0 ~want:false;
      judge ~what:"OSEL_UIO_B field 3 = 15" ~unit:3 ~a:4 ~data:0xF000 ~uo:z ~od:0 ~want:true;
      judge ~what:"OSEL_UIO_B fields 14" ~unit:3 ~a:4 ~data:0xEEEE ~uo:z ~od:0 ~want:false;
      judge ~what:"LISTEN_CTL 0xFFFF" ~unit:3 ~a:5 ~data:0xFFFF ~uo:z ~od:0 ~want:false;
      judge ~what:"chip 0x06" ~unit:3 ~a:6 ~data:0 ~uo:z ~od:0 ~want:true;
      judge ~what:"chip 0x3F" ~unit:3 ~a:0x3F ~data:0 ~uo:z ~od:0 ~want:true;
      judge ~what:"VPIN_IN INSEL 13" ~unit:0 ~a:0x11 ~data:13 ~uo:z ~od:0 ~want:true;
      judge ~what:"VPIN_IN INSEL 14" ~unit:0 ~a:0x11 ~data:(14 lsl 8) ~uo:z ~od:0 ~want:true;
      judge ~what:"VPIN_IN INSEL 12" ~unit:0 ~a:0x11 ~data:0xCCCC ~uo:z ~od:0 ~want:false;
      let uo7 = Array.init 7 (fun k -> if k = 3 then 7 else 0) in
      judge ~what:"VPIN_OD core 1 vpin 2 while uo_out[3] selects it (rejection 2)" ~unit:1 ~a:0x12 ~data:4 ~uo:uo7 ~od:0 ~want:true;
      judge ~what:"VPIN_OD core 1 vpin 2 already OD and selected (RD-36)" ~unit:1 ~a:0x12 ~data:4 ~uo:uo7 ~od:(1 lsl 6) ~want:true;
      judge ~what:"VPIN_OD core 1 vpin 2, nothing selects it" ~unit:1 ~a:0x12 ~data:4 ~uo:z ~od:0 ~want:false;
      judge ~what:"VPIN_OD core 0 vpin 2 while uo_out[3] selects core 1's" ~unit:0 ~a:0x12 ~data:4 ~uo:uo7 ~od:0 ~want:false;
      judge ~what:"VPIN_OD core 1 clears vpin 2 while selected" ~unit:1 ~a:0x12 ~data:0 ~uo:uo7 ~od:(1 lsl 6) ~want:false;
      judge ~what:"core 0x07 unused" ~unit:2 ~a:0x07 ~data:0 ~uo:z ~od:0 ~want:true;
      judge ~what:"core 0x16 unused" ~unit:0 ~a:0x16 ~data:0 ~uo:z ~od:0 ~want:true;
      judge ~what:"core 0x15 CORE_OPT" ~unit:2 ~a:0x15 ~data:0xFFFF ~uo:z ~od:0 ~want:false;
      for n = 0 to 2 do
        judge ~what:"SHADOW_A" ~unit:n ~a:0x18 ~data:0 ~uo:z ~od:0 ~want:(not (bit p.shd_present n));
        judge ~what:"BE_PINS PKT_MODE 1" ~unit:n ~a:0x13 ~data:0x20 ~uo:z ~od:0 ~want:(not (bit p.pkt_hw n));
        judge ~what:"BE_PINS PKT_MODE 0" ~unit:n ~a:0x13 ~data:0x1F ~uo:z ~od:0 ~want:false
      done;
      (* every field code alone at every chip address, two OD patterns *)
      List.iter
        (fun od ->
          for a = 0 to 5 do
            let fields, w = if a <= 2 then ((if a = 2 then 1 else 3), 5) else if a <= 4 then (4, 4) else (1, 1) in
            for q = 0 to fields - 1 do
              for c = 0 to mask w do
                let data = c lsl (w * q) in
                judge ~what:(Printf.sprintf "field %d code %d" q c) ~unit:3 ~a ~data ~uo:z ~od
                  ~want:(ref_j ~unit:3 ~a ~data ~uo:z ~od)
              done
            done
          done)
        [ 0; 0b100100100101 ];
      (* random vectors *)
      let rng = Random.State.make [| 17 |] in
      let used = [| 0x00; 0x01; 0x02; 0x03; 0x04; 0x05; 0x11; 0x12; 0x13; 0x18; 0x19; 0x06 |] in
      for n = 1 to 50000 do
        let r k = Random.State.int rng k in
        let unit = r 4 in
        let a = if r 2 = 0 then used.(r (Array.length used)) else r 64 in
        let data =
          if r 2 = 0
          then r 0x10000
          else (* fields mostly in range *) List.fold_left (fun acc q -> acc lor ((if r 3 = 0 then r 32 else r 13) lsl (5 * q))) 0 [ 0; 1; 2 ] land 0xFFFF
        in
        let uo = Array.init 7 (fun _ -> if r 6 = 0 then r 32 else r 13) in
        let od = r 4096 land r 4096 in
        judge ~what:(Printf.sprintf "random %d" n) ~unit ~a ~data ~uo ~od ~want:(ref_j ~unit ~a ~data ~uo ~od)
      done;
      Check.covered (Printf.sprintf "%s rejected writes" bname) !rej;
      Check.covered (Printf.sprintf "%s accepted writes" bname) !acc)
    builds
;;

(* ------------------------------------------------------------------------------------------------ *)
(* the cycle counter                                                                                 *)

let group_cycle ~variant =
  let s =
    make ~tag:"cycle" ~good:(variant = Cycle_counter.Variant.Good) ~inputs:[ "rst_sync_n" ]
      (Cycle_counter.circuit ~variant ())
  in
  module_reset s;
  let expect ~what want =
    before s;
    Check.check (get s "cycle" = want) "cycle %s: CNT = 0x%08x, expected 0x%08x" what (get s "cycle") want;
    edge s
  in
  for k = 0 to 999 do
    expect ~what:(Printf.sprintf "R+%d" k) k
  done;
  List.iter
    (fun start ->
      if poke s "chip_cycle" start
      then
        for k = 0 to 31 do
          expect ~what:(Printf.sprintf "poked 0x%08x, +%d" start k) ((start + k) land 0xFFFFFFFF)
        done)
    [ 0xFFFFFFF0; 0x7FFFFFF0 ];
  (* a mid-run reset (rst_sync_n low for 2 cycles, no Cyclesim.reset): R+C gives 0 in the release cycle *)
  let v = ref 0 in
  before s;
  v := get s "cycle";
  edge s;
  set s "rst_sync_n" 1 0;
  expect ~what:"first cycle with rst_sync_n low (counter as held)" ((!v + 1) land 0xFFFFFFFF);
  expect ~what:"second cycle with rst_sync_n low" 0;
  set s "rst_sync_n" 1 1;
  for k = 0 to 9 do
    expect ~what:(Printf.sprintf "after the mid-run reset, R+%d" k) k
  done
;;

(* ------------------------------------------------------------------------------------------------ *)
(* chip EVT with the host pair                                                                       *)

let evt_circuit variant =
  let inp n w = Signal.input n w in
  let scope = Scope.create ~flatten_design:true () in
  let set_, clr_ = Evt.host_pair ~variant ~accepted:(inp "accepted" 1) ~data:(inp "data" 16) () in
  let q =
    Evt.create scope ~clock:(inp "clock" 1) ~rst_sync_n:(inp "rst_sync_n" 1) ~sets:[ set_; inp "core_set" 8 ]
      ~clrs:[ clr_; inp "core_clr" 8 ]
  in
  Circuit.create_exn ~name:"evt_test" [ Signal.output "evt" q ]
;;

let group_evt ~variant =
  let s =
    make ~tag:"evt" ~good:(variant = Evt.Host_variant.Good)
      ~inputs:[ "rst_sync_n"; "accepted"; "data"; "core_set"; "core_clr" ] (evt_circuit variant)
  in
  module_reset s;
  let e = ref 0 in
  let cycle ~what ~accepted ~data ~cs ~cc =
    set s "accepted" 1 (b2i accepted);
    set s "data" 16 data;
    set s "core_set" 8 cs;
    set s "core_clr" 8 cc;
    before s;
    Check.check (get s "evt" = !e) "evt %s: EVT = 0x%02x, expected 0x%02x" what (get s "evt") !e;
    edge s;
    (* A.6.6, isa §2.10: EVT <- (EVT AND NOT CLR) OR SET over every writer; the host pair only when accepted *)
    let hs, hc = if accepted then (data land 0xFF, data lsr 8) else (0, 0) in
    e := !e land lnot (hc lor cc) land 0xFF lor hs lor cs
  in
  (* a literal value, read in an idle cycle (no writer active, so EVT holds) *)
  let lit ~what want =
    set s "accepted" 1 0;
    set s "core_set" 8 0;
    set s "core_clr" 8 0;
    before s;
    Check.check (get s "evt" = want) "evt %s: EVT = 0x%02x, expected 0x%02x" what (get s "evt") want;
    edge s;
    e := want
  in
  let nop = cycle ~accepted:false ~data:0 ~cs:0 ~cc:0 in
  cycle ~what:"WEVT 0x0080" ~accepted:true ~data:0x0080 ~cs:0 ~cc:0;
  lit ~what:"after WEVT set 0x80" 0x80;
  cycle ~what:"WEVT 0x0101" ~accepted:true ~data:0x0101 ~cs:0 ~cc:0;
  lit ~what:"after WEVT {clear 0x01, set 0x01}: set beats clear" 0x81;
  cycle ~what:"not accepted 0x00FF" ~accepted:false ~data:0x00FF ~cs:0 ~cc:0;
  lit ~what:"after an OP that was not accepted" 0x81;
  cycle ~what:"core set 0x02 with WEVT clear 0x02" ~accepted:true ~data:0x0200 ~cs:0x02 ~cc:0;
  lit ~what:"after a core set and a host clear of bit 1" 0x83;
  cycle ~what:"WEVT clear 0x80" ~accepted:true ~data:0x8000 ~cs:0 ~cc:0;
  lit ~what:"after WEVT clear 0x80" 0x03;
  nop ~what:"idle";
  let rng = Random.State.make [| 8 |] in
  for n = 1 to 5000 do
    let r k = Random.State.int rng k in
    cycle ~what:(Printf.sprintf "random %d" n) ~accepted:(r 2 = 0) ~data:(r 0x10000) ~cs:(r 256 land r 256) ~cc:(r 256)
  done
;;

(* ------------------------------------------------------------------------------------------------ *)
(* the chip (Chip.Config.sim)                                                                        *)

type chip =
  { c : sim
  ; rng : Random.State.t
  ; mutable ui : int
  ; mutable uio_in : int
  }

(* W4-H (hw/README.md 17.12): ui_in[7:5] are the host SPI pads; MISO answers frames and O7 since host_if exists, so the
   tests that require uo_out = 0 hold CS_n = 1 and SCK = 0 (MOSI and ui_in[4:0] random): [spi_idle v] *)
let spi_idle v = (v land 0x3F) lor 0x40

let chip_sim ~tag =
  let c = make ~tag ~good:true ~inputs:[ "rst_n"; "ui_in"; "uio_in" ] (Chip.circuit Chip.Config.sim) in
  { c; rng = Random.State.make [| 21 |]; ui = 0x40; uio_in = 0 }
;;

let chip_drive t =
  set t.c "ui_in" 8 t.ui;
  set t.c "uio_in" 8 t.uio_in
;;

(* rst_n low for n cycles as test/rtl/test_chip.ml emulates it (Cyclesim.reset without an edge), then the two
   release edges; afterwards the state is the reset-release cycle R *)
let chip_reset t n =
  set t.c "rst_n" 1 0;
  for _ = 1 to n do
    chip_drive t;
    Cyclesim.reset t.c.sim;
    Cyclesim.cycle_after_clock_edge t.c.sim
  done;
  set t.c "rst_n" 1 1;
  for _ = 1 to 2 do
    chip_drive t;
    before t.c;
    edge t.c
  done
;;

let pads_are t ~what ~uo ~uio_out ~uio_oe =
  let eq name got want = Check.check (got = want) "%s %s: %s = 0x%02x, expected 0x%02x" t.c.tag what name got want in
  eq "uo_out" (get t.c "uo_out") uo;
  eq "uio_out" (get t.c "uio_out") uio_out;
  eq "uio_oe" (get t.c "uio_oe") uio_oe
;;

let g1_names =
  List.init 7 (Printf.sprintf "chip_osel_uo_%d")
  @ List.init 8 (Printf.sprintf "chip_osel_uio_%d")
  @ [ "chip_listen_en_cpl"; "chip_cycle"; "chip_vis_prev"; "chip_rbv1"; "chip_rbv2"; "chip_rbe1"; "chip_rbe2"; "chip_evt"
    ; "chip_vis"; "chip_sd"; "chip_listen"
    ]
  @ List.concat_map (fun n -> [ Printf.sprintf "core%d_vis" n; Printf.sprintf "core%d_vis_prev" n ]) [ 0; 1; 2 ]
;;

let prog_names = List.concat_map (fun n -> List.map (Printf.sprintf "prog%d_%s" n) [ "men"; "wen"; "ren"; "addr"; "din" ]) [ 0; 1; 2 ]

let group_chip () =
  let t = chip_sim ~tag:"chip" in
  List.iter
    (fun nm ->
      let k = List.length (Lookup.find t.c.sim nm) in
      Check.check (k = 1) "chip: %d signals named %s, expected exactly 1" k nm)
    (g1_names @ prog_names);
  chip_reset t 3;
  (* no OP reaches the boundary (the host_if stub): every select stays const 0, so every pad is 0. Since W4-G step G2
     (hw/README.md 16.13) the program macros are scrubbed from R on (isa §3.3.3: in R+a MEN = WEN = 1, REN = 0, ADDR =
     a, DIN = 0); until G2 they were idle. Iteration k is cycle R+k-1. *)
  for k = 1 to 200 do
    t.ui <- spi_idle (Random.State.int t.rng 256);
    t.uio_in <- Random.State.int t.rng 256;
    chip_drive t;
    before t.c;
    let what = Printf.sprintf "R+%d (scrub)" (k - 1) in
    pads_are t ~what ~uo:0 ~uio_out:0 ~uio_oe:0;
    List.iter
      (fun n ->
        List.iter
          (fun (f, want) -> node_is t.c ~what (Printf.sprintf "prog%d_%s" n f) want)
          [ "men", 1; "wen", 1; "ren", 0; "addr", k - 1; "din", 0 ])
      [ 0; 1; 2 ];
    edge t.c
  done;
  t.ui <- 0x40;
  t.uio_in <- 0;
  let cyc ~what f =
    chip_drive t;
    before t.c;
    f what;
    edge t.c
  in
  (* W4-H: two cycles for the input synchronisers to show the new pins (pad to V 2 cycles, isa §9.4 P3) *)
  cyc ~what:"pins settle, cycle 1" (fun what -> pads_are t ~what ~uo:0 ~uio_out:0 ~uio_oe:0);
  cyc ~what:"pins settle, cycle 2" (fun what -> pads_are t ~what ~uo:0 ~uio_out:0 ~uio_oe:0);
  let ok = List.for_all Fun.id in
  (* uio[0] = core 0 vpin 0, uo_out[0] = core 0 vpin 1; both latches out = oe = 1 *)
  if ok
       [ poke t.c "chip_osel_uio_0" 1; poke t.c "chip_osel_uo_0" 2; poke t.c "core0_out" 3; poke t.c "core0_oe" 3 ]
  then (
    cyc ~what:"vpins 0, 1 of core 0 selected, cycle t" (fun what ->
      pads_are t ~what ~uo:1 ~uio_out:1 ~uio_oe:1;
      node_is t.c ~what "chip_rbe2" 0);
    cyc ~what:"cycle t+1" (fun what -> node_is t.c ~what "chip_rbe2" 0);
    cyc ~what:"cycle t+2" (fun what ->
      node_is t.c ~what "chip_rbe2" 1;
      node_is t.c ~what "chip_rbv2" 1);
    (* core 0 vpin 0 reads VIS[5] = uio[0]: masked, so the chip's own value 1 although the pin is 0 *)
    if poke t.c "core0_cfg_0x11" 5
    then (
      cyc ~what:"INSEL 5, uio[0] self-driven" (fun what -> node_is t.c ~what "core0_vis" 1);
      ignore (poke t.c "core0_oe" 2 : bool);
      List.iteri
        (fun d want ->
          cyc ~what:(Printf.sprintf "OE of vpin 0 off in q, q+%d" d) (fun what ->
            node_is t.c ~what "core0_vis" want;
            pads_are t ~what ~uo:1 ~uio_out:1 ~uio_oe:0))
        [ 1; 1; 0; 0 ];
      ignore (poke t.c "core0_oe" 3 : bool));
    (* SHADOW gates every vpin of the core; uio_out keeps the value *)
    if poke t.c "core0_mode" 1
    then (
      cyc ~what:"core 0 in SHADOW" (fun what -> pads_are t ~what ~uo:0 ~uio_out:1 ~uio_oe:0);
      ignore (poke t.c "core0_mode" 0 : bool));
    cyc ~what:"core 0 back in DRIVE" (fun what -> pads_are t ~what ~uo:1 ~uio_out:1 ~uio_oe:1);
    (* LISTEN follows ui_in[4] while LISTEN_EN = 1, through the 2-stage input synchroniser since W4-H (isa §9.4 P3:
       pad to V 2 cycles): ui_in[4] = 1 from cycle t, LISTEN from t+2 *)
    t.ui <- 0x50;
    cyc ~what:"ui_in[4] = 1 from t, LISTEN_EN 1, cycle t" (fun what -> pads_are t ~what ~uo:1 ~uio_out:1 ~uio_oe:1);
    cyc ~what:"ui_in[4] = 1 from t, LISTEN_EN 1, cycle t+1" (fun what -> pads_are t ~what ~uo:1 ~uio_out:1 ~uio_oe:1);
    cyc ~what:"ui_in[4] = 1 from t, LISTEN_EN 1, cycle t+2" (fun what -> pads_are t ~what ~uo:0 ~uio_out:1 ~uio_oe:0);
    if poke t.c "chip_listen_en_cpl" 1
    then (
      cyc ~what:"ui_in[4] = 1, LISTEN_EN 0" (fun what -> pads_are t ~what ~uo:1 ~uio_out:1 ~uio_oe:1);
      ignore (poke t.c "chip_listen_en_cpl" 0 : bool));
    (* ui_in[4] = 0 from u: LISTEN (LISTEN_EN 1 again) stays in u and u+1 *)
    t.ui <- 0x40;
    cyc ~what:"ui_in[4] = 0 from u, cycle u" (fun what -> pads_are t ~what ~uo:0 ~uio_out:1 ~uio_oe:0);
    cyc ~what:"ui_in[4] = 0 from u, cycle u+1" (fun what -> pads_are t ~what ~uo:0 ~uio_out:1 ~uio_oe:0);
    (* open-drain vpin 0: released (out 1) -> OE off; pulling low (out 0) -> OE on, value 0 *)
    if poke t.c "core0_cfg_0x12" 1
    then (
      cyc ~what:"vpin 0 open-drain, out 1" (fun what -> pads_are t ~what ~uo:1 ~uio_out:0 ~uio_oe:0);
      ignore (poke t.c "core0_out" 2 : bool);
      cyc ~what:"vpin 0 open-drain, out 0" (fun what -> pads_are t ~what ~uo:1 ~uio_out:0 ~uio_oe:1);
      cyc ~what:"open-drain +1" (fun _ -> ());
      cyc ~what:"open-drain +2: not masked" (fun what -> node_is t.c ~what "chip_rbe2" 0)))
;;

let group_reset () =
  let t = chip_sim ~tag:"reset" in
  chip_reset t 3;
  for _ = 1 to 10 do
    chip_drive t;
    before t.c;
    edge t.c
  done;
  let pokes =
    [ "chip_osel_uo_0", 1; "chip_osel_uio_0", 1; "chip_listen_en_cpl", 1; "chip_rbv1", 0xFF; "chip_rbv2", 0xFF
    ; "chip_rbe1", 0xFF; "chip_rbe2", 0xFF; "chip_vis_prev", 0x1FFF; "chip_cycle", 1234; "core0_out", 1; "core0_oe", 1
    ]
  in
  if List.for_all (fun (nm, v) -> poke t.c nm v) pokes
  then (
    t.ui <- 0x50;
    t.uio_in <- 0;
    chip_drive t;
    before t.c;
    pads_are t ~what:"poked state (setup)" ~uo:1 ~uio_out:1 ~uio_oe:1;
    node_is t.c ~what:"poked state (setup)" "chip_cycle" 1234;
    edge t.c;
    for k = 1 to 3 do
      (* a chip reset of 1..3 cycles, then release; random pins throughout *)
      t.ui <- spi_idle (Random.State.int t.rng 256);
      t.uio_in <- Random.State.int t.rng 256;
      chip_reset t k;
      chip_drive t;
      before t.c;
      let what = Printf.sprintf "R after a %d-cycle reset" k in
      pads_are t ~what ~uo:0 ~uio_out:0 ~uio_oe:0;
      List.iter
        (fun (nm, want) -> node_is t.c ~what nm want)
        [ "chip_osel_uo_0", 0; "chip_osel_uio_0", 0; "chip_listen_en_cpl", 0; "chip_rbv1", 0; "chip_rbv2", 0
        ; "chip_rbe1", 0; "chip_rbe2", 0; "chip_vis_prev", 0; "chip_cycle", 0; "core0_out", 0; "core0_oe", 0
        ; "chip_evt", 0
        ];
      edge t.c;
      for j = 1 to 50 do
        t.ui <- spi_idle (Random.State.int t.rng 256);
        t.uio_in <- Random.State.int t.rng 256;
        chip_drive t;
        before t.c;
        let what = Printf.sprintf "R+%d after a %d-cycle reset" j k in
        pads_are t ~what ~uo:0 ~uio_out:0 ~uio_oe:0;
        node_is t.c ~what "chip_cycle" j;
        edge t.c
      done;
      (* poke again for the next round *)
      ignore (List.for_all (fun (nm, v) -> poke t.c nm v) pokes : bool)
    done)
;;

(* ------------------------------------------------------------------------------------------------ *)

let groups = [ "pads"; "readback"; "vis"; "listen"; "chipcfg"; "judge"; "cycle"; "evt"; "chip"; "reset" ]

let usage () =
  Printf.eprintf
    "usage: %s GROUP [good|VARIANT]\n  GROUP: %s\n  VARIANT: crossbar %s; chip_cfg %s; cycle %s; evt %s\n"
    Sys.argv.(0)
    (String.concat " " groups)
    (String.concat " " (List.map fst Crossbar.Variant.planted))
    (String.concat " " (List.map fst Chip_cfg.Variant.planted))
    (String.concat " " (List.map fst Cycle_counter.Variant.planted))
    (String.concat " " (List.map fst Evt.Host_variant.planted));
  exit 2
;;

let () =
  let group, vname =
    match Sys.argv with
    | [| _; g |] -> g, "good"
    | [| _; g; v |] -> g, v
    | _ -> usage ()
  in
  if not (List.mem group groups) then usage ();
  let pick planted good =
    if vname = "good"
    then good
    else (
      match List.assoc_opt vname planted with
      | Some v -> v
      | None -> usage ())
  in
  Check.start (Printf.sprintf "boundary/%s/%s" group vname);
  (match group with
   | "pads" | "readback" | "vis" | "listen" ->
     let variant = pick Crossbar.Variant.planted Crossbar.Variant.Good in
     (match group with
      | "pads" -> group_pads ~variant
      | "readback" -> group_readback ~variant
      | "vis" -> group_vis ~variant
      | _ -> group_listen ~variant)
   | "chipcfg" | "judge" ->
     let variant = pick Chip_cfg.Variant.planted Chip_cfg.Variant.Good in
     if group = "chipcfg" then group_chipcfg ~variant else group_judge ~variant
   | "cycle" -> group_cycle ~variant:(pick Cycle_counter.Variant.planted Cycle_counter.Variant.Good)
   | "evt" -> group_evt ~variant:(pick Evt.Host_variant.planted Evt.Host_variant.Good)
   | _ ->
     if vname <> "good" then usage ();
     if group = "chip" then group_chip () else group_reset ());
  Check.finish ()
;;
