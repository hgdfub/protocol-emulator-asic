(* test/lockstep/h/hgen.ml: the pad stimuli of the top-level observe-and-follow lockstep (W4-H V2, role 乙,
   2026-11-21; contract docs/plans/w4-h-v2/README.md sections 4, 7.5, 9). Realistic host traffic at the pads of the
   whole TT top: SPI frames of isa Appendix A (A.5, A.6) at A.2.2 timing (tools/hif-ref Spi_pins), program writes
   (WPROG), configuration (WCFG), core control (CTRL), events (WEVT), registers (WREG), FIFO transfers (XFER), reads
   (READ), NOP, HIFCLR, illegal and partial frames, frames in the scrub (refused or read-only), free activity on the 13
   V pins, chip resets in the middle of a run. The host is open loop: what the chip does with a frame (accept, refuse,
   reject) is the chip's and the model's business; the run's vacuity guard is each stimulus's expect line.
   Excluded (not built at the pin, or outside W4-H): the bit engine (no OUTB/INB/CTL/OUTCRC words, BE_CTL without
   TX_EN/RX_EN, SHIFT_CTL without AUTOPULL/AUTOPUSH), the shadow unit (no CTRL sub 6 = MODE <- SHADOW, no WCFG 0x18/0x19),
   BE_PINS without DIFF/PKT_MODE (their writes during packet phases are the model's host error), NCO_PER after the
   setup (every used core gets the slow NCO 0xFFFFFF first, as in the D and G sets), the recorder commands (stub).
   Instruction encodings and the random program generator are copied from test/lockstep/d/dv2.ml (role 乙, W4-D V2)
   with the pin conditions of WAIT weighted up (the chip has V <> 0).
   usage (from the root of the tree; OCaml runs only on the build machine):
     hgen.exe gen OUTDIR   writes OUTDIR/<name>.pads for h1-dir, h3-dir, hx-xfer, r1-<seed>, r3-<seed> and
                           OUTDIR/sets.txt (name cores pads md5); per stimulus "HGEN <name> OK pads=<n> frames=<f>
                           bytes=<b> v_toggles=<t>" or "HGEN <name> CHECK-FAIL <why>"; last line "HGEN OK <n>
                           stimuli" (exit 0) or "HGEN CHECK-FAIL <k> of <n>" (exit 1)
     hgen.exe bad          the generator check's red test: pad streams with t_CSS = 4 and with SCK high 1 cycle
                           must fail Spi_pins.check, and Pads.B.frame must refuse such a timing; "HBAD <case>
                           FAILS-AS-WANTED|WRONG", last line "HBAD OK <n>" (exit 0) or "HBAD WRONG <k>" (exit 1) *)
open Modelrun_model
module P = Lockstep_follow.Pads
module SP = Hif_ref.Spi_pins

let sp = Printf.sprintf

(* ------------------------------------------------------------------ words (copied from test/lockstep/d/dv2.ml) *)

let nop = 0x2500
let park = 0x6500
let ldi r n = 0x8000 lor (r lsl 11) lor (n land 0x7FF)
let ldi_x n = ldi 0 n
let ldi_y n = ldi 1 n
let ldi_tr n = ldi 2 n
let jmp ?(inv = false) c t = (if inv then 0x2000 else 0) lor (c lsl 8) lor (t land 0xFF)
let wait ?(inv = false) c m o = 0x4000 lor (if inv then 0x2000 else 0) lor (c lsl 8) lor (m lsl 5) lor o
let assert_ ?(inv = false) c k = 0x40C0 lor (if inv then 0x2000 else 0) lor (c lsl 8) lor (k land 0x3F)
let alu p g n = 0xA000 lor (p lsl 11) lor (g lsl 10) lor (n land 0x3FF)
let djnz t = 0xC000 lor (t land 0xFF)
let pullpush ~push r ss = 0xC600 lor (if push then 0x80 else 0) lor (r lsl 5) lor (match ss with None -> 0 | Some s -> 0x10 lor (s land 0xF))
let evtw m = 0xC700 lor m
let evts m = 0xCC00 lor m
let evtc m = 0xCD00 lor m
let set k m v = 0xC800 lor (k lsl 8) lor (m lsl 4) lor v
let ext g n = 0xCE00 lor (g lsl 4) lor n
let mov d s = 0xCF00 lor (d lsl 3) lor s
let cfgw g a = 0xD000 lor (g lsl 6) lor a

type g = { b : P.B.b; rng : Random.State.t; mutable frames : int; mutable bytes : int; mutable toggles : int; mutable timing : SP.timing }

let rint g n = Random.State.int g.rng n
let chance g p = Random.State.float g.rng 1.0 < p
let pick g l = List.nth l (rint g (List.length l))

let wpick g l =
  let tot = List.fold_left (fun a (w, _) -> a +. w) 0. l in
  let r = Random.State.float g.rng tot in
  let rec go acc = function
    | [ (_, x) ] -> x
    | (w, x) :: tl -> if r < acc +. w then x else go (acc +. w) tl
    | [] -> invalid_arg "wpick"
  in
  go 0. l

type kind = K_ldi | K_alu | K_mov | K_ext | K_set | K_evt | K_evtw | K_jmp | K_djnz | K_wait0 | K_waitp | K_waitt | K_pull | K_push | K_cfgw | K_assert | K_fail | K_nop | K_ill | K_park

let size = function K_djnz | K_waitt -> 3 | K_waitp | K_cfgw -> 2 | _ -> 1

let kinds =
  [ (8., K_ldi); (10., K_alu); (6., K_mov); (3., K_ext); (6., K_set); (4., K_evt); (1., K_evtw); (8., K_jmp); (4., K_djnz); (2., K_wait0); (3., K_waitp);
    (4., K_waitt); (5., K_pull); (5., K_push); (4., K_cfgw); (3., K_assert); (0.7, K_fail); (2., K_nop); (0.8, K_ill); (0.3, K_park) ]

let illegal_words = [ 0xFFFF; 0xC100; 0xC200; 0xC380; 0xC700; 0xCB00; 0xCC00; 0xCD00; 0xD007; 0xD080; 0xE000; 0xF5A5 ]
let fw_addrs = [ 0x00; 0x01; 0x04; 0x05; 0x06; 0x08; 0x09; 0x0A; 0x0B; 0x0C; 0x0D; 0x0E ]

(* per-core host addresses (isa 2.15.3) without NCO_PER (0x02, 0x03: set once in the setup), SHADOW_A/EL (0x18, 0x19)
   and CORE_OPT (0x15, HALT_ON_DIV depends on the divergence latch) *)
let host_addrs = [ 0x00; 0x01; 0x04; 0x05; 0x06; 0x08; 0x09; 0x0A; 0x0B; 0x0C; 0x0D; 0x0E; 0x10; 0x11; 0x12; 0x13; 0x14 ]

(* values without the bit engine (SHIFT_CTL AUTOPULL/AUTOPUSH, BE_CTL TX_EN/RX_EN) and without BE_PINS DIFF/PKT_MODE *)
let cfg_value g ~len a =
  match a with
  | 0x00 -> rint g 0x10000 land lnot 0x0C00
  | 0x01 -> rint g 4
  | 0x06 -> rint g 0x100
  | 0x08 -> rint g 0x20 land 0x1C
  | 0x10 ->
    if chance g 0.4 then 0xFF00
    else
      let ws = rint g len in
      let we = ws + rint g (len - ws) in
      (we lsl 8) lor ws
  | 0x11 -> List.fold_left (fun acc k -> acc lor ((if chance g 0.05 then 13 else rint g 13) lsl (4 * k))) 0 [ 0; 1; 2; 3 ]
  | 0x12 | 0x13 -> rint g 16
  | 0x14 -> rint g 64
  | _ -> rint g 0x10000

let simple_word g ~keep_x =
  match rint g 6 with
  | 0 -> ldi_y (rint g 0x800)
  | 1 -> alu (rint g 4) (if keep_x then 1 else rint g 2) (rint g 0x400)
  | 2 ->
    let m = 1 + rint g 15 in
    set (rint g 3) m (rint g 16 land m)
  | 3 -> evts (1 + rint g 255)
  | 4 -> mov ((if keep_x then 1 else 0) + rint g (if keep_x then 4 else 5)) (rint g 6)
  | _ -> nop

(* WAIT conditions without TICKP (c = 0); the pin conditions 9-16, EDGE (3) and CHG (4) weighted up: V <> 0 on the chip *)
let wait_cond g =
  let c =
    wpick g
      [ (3., 1); (2., 2); (2., 5); (1., 6); (1., 7); (1., 8); (1., 21); (1., 22); (1., 23); (3., 24 + rint g 8); (1.5, 3); (1.5, 4); (4., 9 + rint g 8) ]
  in
  let o = if c = 3 then 2 * rint g 8 else if c = 4 then 1 + rint g 15 else 0 in
  (c, o)

let block_words g starts addr k =
  let tgt () = starts.(rint g (Array.length starts)) in
  let slot () = if chance g 0.3 then jmp 5 (tgt ()) else simple_word g ~keep_x:false in
  let ss () = if chance g 0.25 then Some (rint g 16) else None in
  match k with
  | K_ldi -> [ ldi (rint g 4) (rint g 0x800) ]
  | K_alu -> [ alu (rint g 4) (rint g 2) (rint g 0x400) ]
  | K_mov -> [ mov (rint g 5) (rint g 6) ]
  | K_ext -> [ ext (rint g 2) (rint g 16) ]
  | K_set ->
    let m = 1 + rint g 15 in
    [ set (rint g 3) m (rint g 16 land m) ]
  | K_evt -> [ (if chance g 0.5 then evts else evtc) (1 + rint g 255) ]
  | K_evtw -> [ evtw (1 + rint g 255) ]
  | K_jmp -> [ jmp ~inv:(chance g 0.4) (5 + rint g 27) (tgt ()) ]
  | K_djnz -> [ ldi_x (1 + rint g 5); simple_word g ~keep_x:true; djnz (addr + 1) ]
  | K_wait0 ->
    let c, o = wait_cond g in
    [ wait ~inv:(chance g 0.3) c 0 o ]
  | K_waitp ->
    let c, o = wait_cond g in
    [ wait ~inv:(chance g 0.3) c 2 o; slot () ]
  | K_waitt ->
    let c, o = wait_cond g in
    [ ldi_tr (rint g 13); wait ~inv:(chance g 0.3) c 1 o; slot () ]
  | K_pull -> [ pullpush ~push:false (rint g 4) (ss ()) ]
  | K_push -> [ pullpush ~push:true (rint g 4) (ss ()) ]
  | K_cfgw ->
    let a = pick g fw_addrs and gr = rint g 2 in
    [ ldi gr (cfg_value g ~len:1 a land 0x7FF); cfgw gr a ]
  | K_assert -> [ assert_ ~inv:(chance g 0.3) (5 + rint g 27) (rint g 64) ]
  | K_fail -> [ assert_ ~inv:true 5 (rint g 64) ]
  | K_nop -> [ nop ]
  | K_ill -> [ pick g illegal_words ]
  | K_park -> [ park ]

let allowed_classes = [ "JMP"; "WAIT"; "ASSERT"; "LDI"; "ALU"; "DJNZ"; "PULLPUSH"; "EVTW"; "EVTS"; "EVTC"; "SETV"; "SETD"; "SETX"; "EXT"; "MOV"; "CFGW" ]

(* a W4-D class without the engine, or illegal with D[15] = 1; no c = 0 (TICKP) *)
let check_word w =
  let d = Decode.decode w in
  let cls = Decode.class_name d in
  let ok = if Decode.is_legal w then List.mem cls allowed_classes && not (w land 0x8000 = 0 && (w lsr 8) land 0x1F = 0) else w land 0x8000 <> 0 in
  if not ok then failwith (sp "hgen generator bug: word 0x%04X (%s) is outside the allowed subset" w cls)

let gen_program g =
  let nblk = 8 + rint g 12 in
  let ks = Array.init nblk (fun i -> if i = nblk - 1 then K_jmp else wpick g kinds) in
  let starts = Array.make nblk 0 in
  let a = ref 0 in
  Array.iteri (fun i k -> starts.(i) <- !a; a := !a + (if i = nblk - 1 then 1 else size k)) ks;
  let words =
    List.concat
      (Array.to_list
         (Array.mapi
            (fun i k ->
               let ws = if i = nblk - 1 then [ jmp 5 0 ] else block_words g starts starts.(i) k in
               if List.length ws <> (if i = nblk - 1 then 1 else size k) then failwith "hgen generator bug: block size";
               ws)
            ks))
  in
  List.iter check_word words;
  words

(* the directed program of core n: vpins out, PULL Y (waits for a host push), a pin pattern, PUSH Y (the host pops),
   an event, a WAIT on a pin condition with a TR timeout, a DJNZ loop, an ALU step, a passing ASSERT, JMP back *)
let prog_dir n =
  let w =
    [ set 1 0xF 0xF; (* 0 SETD: vpins 0-3 driven *)
      ldi_x 3; (* 1 *)
      pullpush ~push:false 2 None; (* 2 PULL Y *)
      set 0 0xF ((n + 5) land 0xF); (* 3 SETV *)
      pullpush ~push:true 2 None; (* 4 PUSH Y *)
      evts (1 lsl n); (* 5 *)
      ldi_tr 6; (* 6 *)
      wait (9 + n) 1 0; (* 7 WAIT pin condition, timeout TR *)
      nop; (* 8 slot *)
      djnz 2; (* 9 *)
      set 0 0xF 0x0; (* 10 *)
      alu 0 0 (1 + n); (* 11 *)
      assert_ 5 (n + 1); (* 12 ASSERT ALWAYS: passes *)
      jmp 5 1 (* 13 JMP ALWAYS 1 *) ]
  in
  List.iter check_word w;
  w

(* ------------------------------------------------------------------ the host *)

let words_bytes ws = List.concat_map (fun w -> [ (w lsr 8) land 0xFF; w land 0xFF ]) ws

let send ?(illegal = false) ?(partial = []) g bytes =
  (match bytes with
   | c :: _ when not illegal -> if Hif_ref.Proto.decode c = None then failwith (sp "hgen generator bug: command byte 0x%02X is illegal" c)
   | _ -> ());
  ignore (P.B.frame ~timing:g.timing ~partial g.b bytes);
  g.frames <- g.frames + 1;
  g.bytes <- g.bytes + List.length bytes

let wprog g n pc ws = send g ([ 0x10 + n; pc land 0xFF ] @ words_bytes ws)
let wcfg g u a ws = send g ([ 0x20 + u; a ] @ words_bytes ws)
let ctrl g u sub = if sub = 6 then failwith "hgen generator bug: CTRL sub 6" else send g [ 0x30 + u; sub; 0x00 ]
let wevt g ~set ~clr = send g [ 0x40; set land 0xFF; clr land 0xFF ]
let wreg g u idx v = send g [ 0x50 + u; idx; (v lsr 8) land 0xFF; v land 0xFF ]
let read g ra nw = send g ([ 0x02; ra; 0x00 ] @ List.init (2 * nw) (fun _ -> 0))
let nop_frame g = send g [ 0x01; 0x00 ]

let xfer g ~tt ~rr ~nrx ~ntx =
  let c = 0x80 lor (tt lsl 4) lor (rr lsl 2) in
  let nw = max nrx ntx in
  send g ([ c; (nrx lsl 4) lor ntx ] @ words_bytes (List.init nw (fun _ -> rint g 0x10000)))

(* random A.2.2 timing (Spi_pins.validate) *)
let rand_timing g =
  let d_spi = 8 + rint g 5 in
  let high = 2 + rint g (d_spi - 3) in
  let t_csh = max 4 (high + 1) + rint g 4 in
  { SP.d_spi; high; t_css = 8 + rint g 5; t_csh; t_csw = 8 + rint g 9 }

let mk ~name ~seed ~sources =
  let b = P.B.create ~sources:(sp "hgen %s seed=%d (docs/plans/w4-h-v2/README.md section 9)" name seed :: sources) () in
  { b; rng = Random.State.make [| seed; 0x48474e |]; frames = 0; bytes = 0; toggles = 0; timing = SP.default_timing }

(* V pins: each row, with probability 1/[every], one random bit of the 13 flips *)
let pins_free g ~every =
  P.B.set_pin_hook g.b (fun _ vp -> if rint g every = 0 then (g.toggles <- g.toggles + 1; vp lxor (1 lsl rint g 13)) else vp)

(* chip reset of [low] rows; returns the reset-release row R (the pad rises at the next row, R two rows later) *)
let chip_reset g ~low =
  P.B.reset g.b ~low;
  P.B.rows g.b + 2

let idle_until g row = let k = row - P.B.rows g.b in if k > 0 then P.B.idle g.b k

(* the setup after a chip reset: two frames that begin in the scrub (a WCFG, refused: BUSY at its CS_n fall, and a
   READ, which works while BUSY), then after the scrub the slow NCO of every used core, the output selects, the input
   selects, the programs, SHIFT_CTL, START *)
let setup g ~r ~cores ~progs ~osel =
  P.B.idle g.b 20;
  wcfg g 3 0x00 [ 0x0001 ];
  read g 0x30 1;
  idle_until g (r + 280);
  List.iter (fun n -> wcfg g n 0x02 [ 0xFFFF; 0x00FF ]) cores;
  wcfg g 3 0x00 osel;
  List.iter (fun n -> wcfg g n 0x11 [ cfg_value g ~len:1 0x11 land 0x7777 ]) cores;
  List.iter (fun n -> wprog g n 0 progs.(n)) cores;
  List.iter (fun n -> wcfg g n 0x00 [ cfg_value g ~len:1 0x00 ]) cores;
  List.iter (fun n -> ctrl g n 1) cores

(* output selects (isa 2.15.4): uo_out[0..6], uio[0..7] from the used cores' vpins (1 + 4n + i), ATTN 13, TRIG_OUT 14 *)
let osel_for cores =
  let code k = let n = List.nth cores (k mod List.length cores) in 1 + (4 * n) + (k mod 4) in
  let uo = Array.init 7 (fun k -> if k = 6 then 13 else code k) in
  let uio = Array.init 8 (fun k -> if k = 7 then 14 else code (k + 1)) in
  [ uo.(0) lor (uo.(1) lsl 5) lor (uo.(2) lsl 10); uo.(3) lor (uo.(4) lsl 5) lor (uo.(5) lsl 10); uo.(6);
    uio.(0) lor (uio.(1) lsl 4) lor (uio.(2) lsl 8) lor (uio.(3) lsl 12); uio.(4) lor (uio.(5) lsl 4) lor (uio.(6) lsl 8) lor (uio.(7) lsl 12) ]

(* one directed round over the used cores *)
let round_dir g ~cores ~progs ~k =
  List.iter
    (fun n ->
       xfer g ~tt:n ~rr:n ~nrx:2 ~ntx:2;
       P.B.idle g.b (rint g 120))
    cores;
  if List.length cores = 3 then xfer g ~tt:0 ~rr:1 ~nrx:1 ~ntx:2;
  read g (if k mod 2 = 0 then 0x30 else 0x10 * List.hd cores) 3;
  wevt g ~set:(1 lsl (k mod 8)) ~clr:(1 lsl ((k + 3) mod 8));
  List.iter (fun n -> wreg g n (k mod 2) (rint g 0x800)) cores;
  let n = List.nth cores (k mod List.length cores) in
  ctrl g n 1;
  (* START of a running core is rejected: clear OP_REJ *)
  wreg g 3 0 1;
  if k mod 3 = 2 then begin
    ctrl g n 2;
    wprog g n 13 [ jmp 5 1 ];
    wreg g n 3 0;
    ctrl g n 3;
    ctrl g n 3;
    ctrl g n 1
  end;
  if k mod 4 = 3 then begin ctrl g n 4; ctrl g n 1 end;
  if k mod 5 = 1 then ctrl g 3 1;
  if k mod 5 = 4 then begin nop_frame g; send g [ 0x04; 0x1F ] end;
  if k = 2 then wcfg g 3 0x05 [ 0 ];
  if k = 6 then wcfg g 3 0x05 [ 1 ];
  if k = 4 then send ~illegal:true g [ 0x00; 0x00 ];
  if k = 5 then send ~illegal:true ~partial:[ true; false; true ] g [ 0x20 ];
  P.B.idle g.b (rint g 200)

let directed ~name ~seed ~cores ~rounds ~xfer_heavy =
  let g = mk ~name ~seed ~sources:[ sp "directed: cores %s, %d rounds per reset, a chip reset in the middle" (String.concat "," (List.map string_of_int cores)) rounds ] in
  pins_free g ~every:60;
  let progs = Array.init 3 (fun n -> prog_dir n) in
  let osel = osel_for cores in
  let run_phase () =
    for k = 0 to rounds - 1 do
      if xfer_heavy then begin
        List.iter (fun n -> xfer g ~tt:n ~rr:n ~nrx:4 ~ntx:4; P.B.idle g.b (rint g 80)) cores;
        if k mod 3 = 0 then wreg g 3 0 1
      end
      else round_dir g ~cores ~progs ~k
    done
  in
  let r = chip_reset g ~low:2 in
  setup g ~r ~cores ~progs ~osel;
  run_phase ();
  let r = chip_reset g ~low:3 in
  setup g ~r ~cores ~progs ~osel;
  run_phase ();
  P.B.idle g.b 60;
  g

(* random host traffic. `Feed and `Recover were added after run a2 (README amendment 4): with only the other kinds the
   random programs most likely starved (cause inferred from the program kinds, not inspected: a PULL waits for a word the host pushes, a PUSH for room the host pops, a failing ASSERT or
   an illegal word halts the core until the host restarts it), and the expect line (>= 30 retires of every used core)
   failed on r1-11, r3-31 and r3-32 (core0: 16, 23, 22 retires). A host that keeps its cores busy feeds and drains them
   and restarts a halted core at a chosen PC; the generator now does both, with at most 150 idle rows between frames
   (was 300). *)
let random_frame g ~cores ~progs =
  let n = pick g cores in
  let core_or_none () = if chance g 0.15 then 3 else pick g cores in
  match
    wpick g
      [ (4., `Xfer); (2., `Read); (2., `Wevt); (2., `Wreg); (3., `Ctrl); (2., `Wcfg); (1., `Wprog); (1., `Nop); (0.5, `Hifclr); (0.3, `Illegal);
        (0.3, `Partial); (3., `Feed); (3., `Recover) ]
  with
  | `Feed -> xfer g ~tt:n ~rr:n ~nrx:4 ~ntx:4
  | `Recover ->
    (* STOP (always accepted), PC := a program address (WREG index 3, accepted while halted), START *)
    ctrl g n 2;
    wreg g n 3 (rint g (List.length progs.(n)));
    ctrl g n 1
  | `Xfer ->
    let tt = core_or_none () in
    let rr = if tt = 3 then pick g cores else core_or_none () in
    xfer g ~tt ~rr ~nrx:(rint g 5) ~ntx:(rint g 5)
  | `Read -> read g (rint g 0x40) (1 + rint g 3)
  | `Wevt ->
    let set = rint g 256 and clr = rint g 256 in
    wevt g ~set:(if set lor clr = 0 then 1 else set) ~clr
  | `Wreg -> if chance g 0.15 then wreg g 3 0 (rint g 2) else wreg g n (rint g 5) (if chance g 0.9 then rint g 40 else rint g 0x10000)
  | `Ctrl -> if chance g 0.1 then ctrl g 3 1 else ctrl g n (wpick g [ (4., 1); (1.5, 2); (1., 3); (0.7, 4); (0.5, 5) ])
  | `Wcfg ->
    if chance g 0.2 then wcfg g 3 (rint g 6) [ rint g 0x8000 ]
    else
      let a = pick g host_addrs in
      wcfg g n a [ cfg_value g ~len:(List.length progs.(n)) a ]
  | `Wprog -> wprog g n (rint g (List.length progs.(n))) (List.init (1 + rint g 3) (fun _ -> simple_word g ~keep_x:false))
  | `Nop -> nop_frame g
  | `Hifclr -> send g [ 0x04; 1 + rint g 0x1F ]
  | `Illegal -> send ~illegal:true g [ pick g [ 0x00; 0xFF; 0x09; 0x13; 0x81 ]; rint g 256 ]
  | `Partial -> send ~illegal:true ~partial:(List.init (1 + rint g 7) (fun _ -> chance g 0.5)) g [ pick g [ 0x10; 0x20; 0x30; 0x84 ] ]

let random ~name ~seed ~cores ~target =
  let g = mk ~name ~seed ~sources:[ sp "random: cores %s, target %d rows" (String.concat "," (List.map string_of_int cores)) target ] in
  pins_free g ~every:(20 + (seed mod 5) * 20);
  let progs = Array.init 3 (fun _ -> gen_program g) in
  let osel = osel_for cores in
  let r = chip_reset g ~low:1 in
  setup g ~r ~cores ~progs ~osel;
  let mid = if seed mod 2 = 0 then Some (target * 55 / 100) else None in
  let mid_done = ref false in
  while P.B.rows g.b < target do
    (match mid with
     | Some m when (not !mid_done) && P.B.rows g.b >= m ->
       mid_done := true;
       let r = chip_reset g ~low:(1 + rint g 3) in
       setup g ~r ~cores ~progs ~osel
     | _ ->
       g.timing <- rand_timing g;
       random_frame g ~cores ~progs;
       g.timing <- SP.default_timing;
       P.B.idle g.b (rint g 150))
  done;
  P.B.idle g.b 60;
  g

(* ------------------------------------------------------------------ main *)

let stimuli () =
  [ ("h1-dir", [ 0 ], (fun () -> directed ~name:"h1-dir" ~seed:1 ~cores:[ 0 ] ~rounds:10 ~xfer_heavy:false), { P.retire = [| 50; 0; 0 |]; ops = 60; types = [ 0; 1; 2; 3; 4; 5; 6 ] });
    ("h3-dir", [ 0; 1; 2 ], (fun () -> directed ~name:"h3-dir" ~seed:3 ~cores:[ 0; 1; 2 ] ~rounds:8 ~xfer_heavy:false), { P.retire = [| 50; 50; 50 |]; ops = 150; types = [ 0; 1; 2; 3; 4; 5; 6 ] });
    ("hx-xfer", [ 0; 1 ], (fun () -> directed ~name:"hx-xfer" ~seed:5 ~cores:[ 0; 1 ] ~rounds:12 ~xfer_heavy:true), { P.retire = [| 20; 20; 0 |]; ops = 40; types = [ 0; 1; 2; 3; 4 ] }) ]
  @ List.map (fun s -> let nm = sp "r1-%d" s in (nm, [ 0 ], (fun () -> random ~name:nm ~seed:s ~cores:[ 0 ] ~target:30000), { P.retire = [| 30; 0; 0 |]; ops = 30; types = [ 0; 1; 2 ] })) [ 11; 12 ]
  @ List.map (fun s -> let nm = sp "r3-%d" s in (nm, [ 0; 1; 2 ], (fun () -> random ~name:nm ~seed:s ~cores:[ 0; 1; 2 ] ~target:45000), { P.retire = [| 30; 30; 30 |]; ops = 60; types = [ 0; 1; 2 ] })) [ 31; 32 ]

let gen dir =
  let fails = ref 0 and n = ref 0 in
  let manifest = Buffer.create 1024 in
  List.iter
    (fun (name, cores, mkf, expect) ->
       incr n;
       match mkf () with
       | exception e ->
         incr fails;
         print_endline (sp "HGEN %s CHECK-FAIL generator exception %s" name (Printexc.to_string e))
       | g ->
         let p = P.B.to_pads ~expect g.b in
         let path = Filename.concat dir (name ^ ".pads") in
         P.write path p;
         (* the file reads back to the same pads, and the SPI pads meet A.2.2 *)
         let back = P.read path in
         let a22 = SP.check (P.B.pins g.b) in
         (match a22, back = p with
          | Ok (), true ->
            let md5 = Digest.to_hex (Digest.file path) in
            Buffer.add_string manifest (sp "%s %d %d %s\n" name (List.length cores) (P.length p) md5);
            print_endline (sp "HGEN %s OK pads=%d frames=%d bytes=%d v_toggles=%d md5=%s" name (P.length p) g.frames g.bytes g.toggles md5)
          | Error e, _ ->
            incr fails;
            print_endline (sp "HGEN %s CHECK-FAIL A.2.2: %s" name (if String.length e > 300 then String.sub e 0 300 ^ "..." else e))
          | Ok (), false ->
            incr fails;
            print_endline (sp "HGEN %s CHECK-FAIL the written file does not read back to the same pads" name)))
    (stimuli ());
  let oc = open_out (Filename.concat dir "sets.txt") in
  output_string oc (Buffer.contents manifest);
  close_out oc;
  if !fails = 0 then (print_endline (sp "HGEN OK %d stimuli" !n); exit 0)
  else (print_endline (sp "HGEN CHECK-FAIL %d of %d" !fails !n); exit 1)

(* the generator check's red test *)
let bad () =
  let wrong = ref 0 and n = ref 0 in
  let case name ok =
    incr n;
    if ok then print_endline (sp "HBAD %s FAILS-AS-WANTED" name) else (incr wrong; print_endline (sp "HBAD %s WRONG" name))
  in
  let stream t =
    let w, _ = SP.frame_wave t (SP.bits_of ~bytes:[ 0x30; 0x01 ] ~partial:[]) in
    Array.concat [ Array.make 12 SP.idle; w; Array.make 12 SP.idle ]
  in
  let base = SP.default_timing in
  let is_error = function Ok () -> false | Error _ -> true in
  case "t_css-4" (is_error (SP.check (stream { base with SP.t_css = 4 })));
  case "sck-high-1" (is_error (SP.check (stream { base with SP.high = 1; t_csh = 4 })));
  case "good-stream-passes" (not (is_error (SP.check (stream base))));
  let refused t = match P.B.frame ~timing:t (P.B.create ()) [ 0x01 ] with _ -> false | exception Invalid_argument _ -> true in
  case "frame-refuses-t_css-4" (refused { base with SP.t_css = 4 });
  case "frame-refuses-high-1" (refused { base with SP.high = 1; t_csh = 4 });
  if !wrong = 0 then (print_endline (sp "HBAD OK %d" !n); exit 0) else (print_endline (sp "HBAD WRONG %d" !wrong); exit 1)

let () =
  match Array.to_list Sys.argv with
  | [ _; "gen"; dir ] -> gen dir
  | [ _; "bad" ] -> bad ()
  | _ ->
    print_endline "usage: hgen.exe gen OUTDIR | hgen.exe bad";
    exit 2
