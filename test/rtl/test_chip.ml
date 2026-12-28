(* The W4-A skeleton chip (hw/rtl/chip.ml, Cyclesim view with the SRAM stand-ins), written from the
   spec and the skeleton contract in hw/README.md section 4:
   - ports exactly clk, rst_n, ui_in[7:0], uio_in[7:0] / uo_out[7:0], uio_out[7:0], uio_oe[7:0]
     (isa §9.2);
   - four stand-ins, one per macro site: prog_sram_0/1/2 with 256 words, rec_sram with 512 (W4-W5
     build, record depth log2 9);
   - while rst_n = 0 every output is 0 without a clock edge (isa §2.17, P7: uio_oe all 0);
   - the synchronised reset u_reset_sync$rs_sync follows rst_n through two stages: 0 while rst_n = 0
     and in s+1, s+2; 1 from R = s+3 (isa §3.13.2), at power-on and after mid-run pulses;
   - every output is the documented constant 0 in every cycle, before and after the clock edge, for
     random pin inputs and two random power-up fills of the stand-ins; since W4-H (hw/README.md 17.12) MISO
     (uo_out[7]) answers host frames and O7, so with all 8 ui_in bits random (seed 1) uo_out[6:0], uio_out and
     uio_oe are 0 everywhere and uo_out[7] is 0 under rst_n = 0, in the release cycles and in every cycle whose last
     4 applied ui_in had CS_n = 1 and SCK = 0 (P7 MISO clause), and with CS_n = 1, SCK = 0 held (seed 2) every
     output is 0 everywhere;
   - the stand-ins' dout registers have no reset: their power-up values survive rst_n = 0;
   - Chip.create rejects an invalid build parameter record.
   usage: test_chip.exe [good|one_stage]   (one_stage = planted one-stage reset synchroniser, must FAIL) *)
open! Base
open Hardcaml
open Protoemu_rtl
module Sim = Cyclesim.With_interface (Chip.I) (Chip.O)

let get r = Bits.to_int !r

let port_list signals =
  List.sort ~compare:[%compare: string * int]
    (List.map signals ~f:(fun s -> String.concat ~sep:"," (Signal.names s), Signal.width s))
;;

let check_ports cfg =
  let c = Chip.circuit cfg in
  let show l = String.concat ~sep:" " (List.map l ~f:(fun (n, w) -> Printf.sprintf "%s:%d" n w)) in
  let ins = port_list (Circuit.inputs c) in
  let outs = port_list (Circuit.outputs c) in
  Check.check
    ([%equal: (string * int) list] ins [ "clk", 1; "rst_n", 1; "ui_in", 8; "uio_in", 8 ])
    "inputs %s" (show ins);
  Check.check
    ([%equal: (string * int) list] outs [ "uio_oe", 8; "uio_out", 8; "uo_out", 8 ])
    "outputs %s" (show outs);
  Check.check (String.equal (Circuit.name c) "protoemu_chip") "circuit name %s" (Circuit.name c)
;;

let run cfg ~seed ~tag ~spi_random =
  let sim =
    Sim.create ~config:Cyclesim.Config.trace_all (Chip.create cfg (Scope.create ~flatten_design:true ()))
  in
  let i = Cyclesim.inputs sim in
  let o = Cyclesim.outputs sim in
  let ob = Cyclesim.outputs ~clock_edge:Before sim in
  let rng = Random.State.make [| seed; 77 |] in
  (* the four stand-ins *)
  let mems, regs = Powerup.fill sim ~seed in
  Check.check (mems = 4 && regs = 4) "%s: %d stand-in memories and %d dout registers, expected 4 and 4" tag mems regs;
  List.iter
    (Chip.prog_instances @ [ Chip.rec_instance ])
    ~f:(fun inst ->
      let want = if String.equal inst Chip.rec_instance then 512 else 256 in
      match Lookup.find_suffix sim (inst ^ "_standin_mem") with
      | [ s ] ->
        (match Cyclesim.lookup_mem sim s with
         | Some m ->
           Check.check
             (Cyclesim.Memory.memory_size m = want)
             "%s: %s has %d words, expected %d" tag inst (Cyclesim.Memory.memory_size m) want
         | None -> Check.check false "%s: %s stand-in memory cannot be read" tag inst)
      | l -> Check.check false "%s: %d stand-in memories for %s, expected 1" tag (List.length l) inst);
  let douts () =
    List.map (Lookup.find_suffix sim "_standin_dout") ~f:(fun s -> Lookup.read_signal sim s)
  in
  let dout0 = douts () in
  let sync () = Lookup.value sim "rs_sync" in
  (* the last 4 applied ui_in, newest first *)
  let hist = Array.create ~len:4 0 in
  let p7_windows = ref 0 in
  let drive () =
    let ui = Random.State.int rng 256 in
    let ui = if spi_random then ui else (ui land 0x3F) lor 0x40 in
    for k = 3 downto 1 do
      hist.(k) <- hist.(k - 1)
    done;
    hist.(0) <- ui;
    i.Chip.I.ui_in := Bits.of_int ~width:8 ui;
    i.Chip.I.uio_in := Bits.of_int ~width:8 (Random.State.int rng 256)
  in
  (* [miso_free]: uo_out[7] may be 1 unless the last 4 applied ui_in had CS_n = 1 and SCK = 0 (P7) *)
  let outputs_zero ?(miso_free = false) where =
    let p7 = Array.for_all hist ~f:(fun u -> u land 0xC0 = 0x40) in
    if miso_free && p7 then Int.incr p7_windows;
    let uo_mask = if miso_free && not p7 then 0x7F else 0xFF in
    List.iter
      [ "uo_out", o.Chip.O.uo_out, ob.Chip.O.uo_out, uo_mask
      ; "uio_out", o.Chip.O.uio_out, ob.Chip.O.uio_out, 0xFF
      ; "uio_oe", o.Chip.O.uio_oe, ob.Chip.O.uio_oe, 0xFF
      ]
      ~f:(fun (n, after, before, m) ->
        Check.check (get after land m = 0) "%s %s: %s=%02x after the edge, expected 0 (mask %02x)" tag where n (get after) m;
        Check.check (get before land m = 0) "%s %s: %s=%02x before the edge, expected 0 (mask %02x)" tag where n (get before) m)
  in
  let expect_sync where e =
    Check.check
      (Option.equal Int.equal (sync ()) (Some e))
      "%s %s: u_reset_sync$rs_sync=%s, expected %d" tag where
      (Option.value_map (sync ()) ~default:"not found" ~f:Int.to_string)
      e
  in
  let hold n =
    i.Chip.I.rst_n := Bits.gnd;
    for k = 1 to n do
      drive ();
      Cyclesim.reset sim;
      Cyclesim.cycle_after_clock_edge sim;
      List.iter
        [ "uo_out", o.Chip.O.uo_out; "uio_out", o.Chip.O.uio_out; "uio_oe", o.Chip.O.uio_oe ]
        ~f:(fun (n, p) -> Check.check (get p = 0) "%s rst_n low %d: %s=%02x without a clock, expected 0" tag k n (get p));
      expect_sync (Printf.sprintf "rst_n low %d" k) 0
    done;
    i.Chip.I.rst_n := Bits.vdd
  in
  let release where =
    for k = 1 to 2 do
      drive ();
      Cyclesim.cycle sim;
      outputs_zero (Printf.sprintf "%s s+%d" where (k + 1));
      expect_sync (Printf.sprintf "%s cycle s+%d" where (k + 1)) (if k = 2 then 1 else 0)
    done
  in
  let running where n =
    for k = 1 to n do
      drive ();
      Cyclesim.cycle sim;
      outputs_zero ~miso_free:spi_random (Printf.sprintf "%s R+%d" where k);
      expect_sync (Printf.sprintf "%s R+%d" where k) 1
    done
  in
  (* the SRAMs are idle (MEN = 0) and DOUT has no reset: every stand-in dout keeps its power-up value *)
  let show l = String.concat ~sep:" " (List.map l ~f:(Option.value_map ~default:"?" ~f:(Printf.sprintf "%04x"))) in
  let douts_kept where =
    let now = douts () in
    Check.check
      ([%equal: int option list] now dout0)
      "%s %s: stand-in dout registers %s, power-up values %s" tag where (show now) (show dout0)
  in
  hold 3;
  douts_kept "under rst_n = 0";
  release "power-on";
  douts_kept "after the release cycles";
  running "power-on" 1000;
  douts_kept "after 1000 idle cycles";
  List.iter [ 1; 2; 5 ] ~f:(fun n ->
    hold n;
    release (Printf.sprintf "after a %d-cycle reset" n);
    running (Printf.sprintf "after a %d-cycle reset" n) 200);
  douts_kept "at the end";
  if spi_random then Check.covered (tag ^ ": cycles with the P7 window under random SPI pins") !p7_windows
;;

let () =
  let variant, tag =
    match Check.variant_arg ~known:[ "one_stage" ] with
    | None -> Reset_sync.Variant.Good, "good"
    | Some _ -> Reset_sync.Variant.One_stage, "one_stage"
  in
  Check.start ("chip/" ^ tag);
  let cfg = { Chip.Config.sim with reset_sync = variant } in
  check_ports cfg;
  run cfg ~seed:1 ~tag:"seed 1" ~spi_random:true;
  run cfg ~seed:2 ~tag:"seed 2" ~spi_random:false;
  let bad = { cfg with params = { cfg.params with Params.latch_present = false } } in
  Check.check
    (Result.is_error (Result.try_with (fun () -> Chip.circuit bad)))
    "Chip.circuit accepted LATCH_PRESENT 0 with SHD_PRESENT 0b001";
  Check.finish ()
;;
