(* SRAM stand-in (hw/rtl/sram.ml, Cyclesim view) against the M1 contract of design v1 L153 and tape
   L1625-1627, written from the spec (after the P0-3 spike's test_sram.ml): MEN & WEN writes
   mem[addr] <- din; MEN & REN & ~WEN: dout <- mem[addr] at the edge (one-cycle synchronous read);
   MEN & WEN & REN: dout <- din (write-through); REN = 0 or MEN = 0: dout holds; no reset. The model
   tracks "unknown" (power-up X) for unwritten words; the power-up dout (X in Verilog, the filled random
   value in Cyclesim) must be held until the first load like any other dout. Every known value must match,
   both right after the edge and before the next one (no combinational path from addr to dout). Two runs
   from different random power-up fills (test/rtl/powerup.ml); at least one unknown value must differ
   between them, which shows the X representation is live.
   usage: test_sram.exe prog|rec [good|comb_read|ren_no_hold|no_write_through]
   (prog = 256x16 geometry, rec = 512x16; variants other than good are planted defects, must FAIL) *)
open! Base
open Hardcaml
open Protoemu_rtl

type dut =
  { set : men:bool -> wen:bool -> ren:bool -> addr:int -> din:int -> unit
  ; dout : unit -> int
  ; dout_before : unit -> int
  ; cycle : unit -> unit
  ; fill : seed:int -> int * int
  ; words : int
  }

let make_prog variant =
  let module Sim = Cyclesim.With_interface (Sram.Prog.I) (Sram.Prog.O) in
  let sim =
    Sim.create
      ~config:Cyclesim.Config.trace_all
      (Sram.Prog.create (Sram.Impl.Standin variant) ~instance:"t" (Scope.create ~flatten_design:true ()))
  in
  let i = Cyclesim.inputs sim in
  let o = Cyclesim.outputs sim in
  let ob = Cyclesim.outputs ~clock_edge:Before sim in
  { set =
      (fun ~men ~wen ~ren ~addr ~din ->
        i.Sram.Prog.I.men := Bits.of_bool men;
        i.Sram.Prog.I.wen := Bits.of_bool wen;
        i.Sram.Prog.I.ren := Bits.of_bool ren;
        i.Sram.Prog.I.addr := Bits.of_int ~width:Sram.Prog.addr_bits addr;
        i.Sram.Prog.I.din := Bits.of_int ~width:16 din)
  ; dout = (fun () -> Bits.to_int !(o.Sram.Prog.O.dout))
  ; dout_before = (fun () -> Bits.to_int !(ob.Sram.Prog.O.dout))
  ; cycle = (fun () -> Cyclesim.cycle sim)
  ; fill = (fun ~seed -> Powerup.fill sim ~seed)
  ; words = Sram.Prog.words
  }
;;

let make_rec variant =
  let module Sim = Cyclesim.With_interface (Sram.Rec_512.I) (Sram.Rec_512.O) in
  let sim =
    Sim.create
      ~config:Cyclesim.Config.trace_all
      (Sram.Rec_512.create (Sram.Impl.Standin variant) ~instance:"t" (Scope.create ~flatten_design:true ()))
  in
  let i = Cyclesim.inputs sim in
  let o = Cyclesim.outputs sim in
  let ob = Cyclesim.outputs ~clock_edge:Before sim in
  { set =
      (fun ~men ~wen ~ren ~addr ~din ->
        i.Sram.Rec_512.I.men := Bits.of_bool men;
        i.Sram.Rec_512.I.wen := Bits.of_bool wen;
        i.Sram.Rec_512.I.ren := Bits.of_bool ren;
        i.Sram.Rec_512.I.addr := Bits.of_int ~width:Sram.Rec_512.addr_bits addr;
        i.Sram.Rec_512.I.din := Bits.of_int ~width:16 din)
  ; dout = (fun () -> Bits.to_int !(o.Sram.Rec_512.O.dout))
  ; dout_before = (fun () -> Bits.to_int !(ob.Sram.Rec_512.O.dout))
  ; cycle = (fun () -> Cyclesim.cycle sim)
  ; fill = (fun ~seed -> Powerup.fill sim ~seed)
  ; words = Sram.Rec_512.words
  }
;;

type op =
  { men : bool
  ; wen : bool
  ; ren : bool
  ; addr : int
  ; din : int
  }

(* built with a for loop so that the RNG is consumed in a fixed order *)
let ops ~words =
  let rng = Random.State.make [| 3; 10; words |] in
  let a = Array.create ~len:20000 { men = false; wen = false; ren = false; addr = 0; din = 0 } in
  for k = 0 to Array.length a - 1 do
    a.(k)
    <- (if k < 8
        then
          (* the first eight cycles walk all eight MEN/WEN/REN combinations at address 7 *)
          { men = k land 4 <> 0; wen = k land 2 <> 0; ren = k land 1 <> 0; addr = 7; din = 0x1111 * (k + 1) }
        else (
          let men = Random.State.int rng 100 < 80 in
          let addr = if Random.State.bool rng then Random.State.int rng 16 else Random.State.int rng words in
          let wen = Random.State.int rng 100 < 35 in
          let ren = Random.State.int rng 100 < 55 in
          let din = Random.State.int rng 0x10000 in
          { men; wen; ren; addr; din }))
  done;
  a
;;

let run make ~seed =
  let d = make () in
  let mems, regs = d.fill ~seed in
  Check.check (mems = 1 && regs = 1) "seed %d: power-up fill found %d memories and %d dout registers, expected 1 and 1" seed mems regs;
  let mem = Array.create ~len:d.words None in
  (* The power-up dout is X in Verilog, which a hold keeps; in Cyclesim it is the filled random value,
     which a hold must keep likewise until the first load (a stand-in that let it fall back to 0 would
     make Cyclesim tests see a defined 0 where the chip has X). *)
  let dout = ref (Some (d.dout ())) in
  let powerup_hold = ref 0 in
  let loaded = ref false in
  let combos = Array.create ~len:8 0 in
  let known = ref 0 in
  let wt = ref 0 in
  let hold_known = ref 0 in
  let hold_addr_change = ref 0 in
  let unwritten_read = ref 0 in
  let trace = ref [] in
  let last_addr = ref (-1) in
  Array.iteri (ops ~words:d.words) ~f:(fun c op ->
    d.set ~men:op.men ~wen:op.wen ~ren:op.ren ~addr:op.addr ~din:op.din;
    let prev = !dout in
    d.cycle ();
    (* before the edge: dout still showed the previous cycle's value whatever addr was (no
       combinational path from the inputs to dout) *)
    (match prev with
     | Some v ->
       let got = d.dout_before () in
       Check.check (got = v) "seed %d cycle %d before the edge: dout=%04x, contract %04x (addr %d)" seed c got v op.addr
     | None -> ());
    let k = (Bool.to_int op.men * 4) + (Bool.to_int op.wen * 2) + Bool.to_int op.ren in
    combos.(k) <- combos.(k) + 1;
    if not (op.men && op.ren) && not !loaded then Int.incr powerup_hold;
    if op.men && op.ren then loaded := true;
    (if op.men && op.ren
     then
       if op.wen
       then (
         dout := Some op.din;
         Int.incr wt)
       else (
         if Option.is_none mem.(op.addr) then Int.incr unwritten_read;
         dout := mem.(op.addr))
     else if Option.is_some !dout
     then (
       Int.incr hold_known;
       if op.addr <> !last_addr then Int.incr hold_addr_change));
    if op.men && op.wen then mem.(op.addr) <- Some op.din;
    last_addr := op.addr;
    let got = d.dout () in
    (match !dout with
     | Some v ->
       Int.incr known;
       Check.check
         (got = v)
         "seed %d cycle %d: dout=%04x, contract %04x (men=%b wen=%b ren=%b addr=%d)"
         seed c got v op.men op.wen op.ren op.addr
     | None -> ());
    trace := (got, Option.is_some !dout) :: !trace);
  Array.iteri combos ~f:(fun k n ->
    Check.covered (Printf.sprintf "MEN/WEN/REN = %d%d%d" (k lsr 2) ((k lsr 1) land 1) (k land 1)) n);
  Check.covered "known dout compared" !known;
  Check.covered "write-through" !wt;
  Check.covered "hold of a known dout (REN=0 or MEN=0)" !hold_known;
  Check.covered "hold of the power-up dout before the first read" !powerup_hold;
  Check.covered "hold of a known dout with a new address" !hold_addr_change;
  Check.covered "read of a never-written word" !unwritten_read;
  List.rev !trace
;;

let () =
  let geometry, rest =
    match Array.to_list Stdlib.Sys.argv with
    | _ :: g :: rest when String.equal g "prog" || String.equal g "rec" -> g, rest
    | _ ->
      Stdio.eprintf "usage: test_sram.exe prog|rec [good|comb_read|ren_no_hold|no_write_through]\n";
      Stdlib.exit 2
  in
  let variant, tag =
    match rest with
    | [] | [ "good" ] -> Sram.Standin_variant.Good, "good"
    | [ "comb_read" ] -> Sram.Standin_variant.Comb_read, "comb_read"
    | [ "ren_no_hold" ] -> Sram.Standin_variant.Ren_no_hold, "ren_no_hold"
    | [ "no_write_through" ] -> Sram.Standin_variant.No_write_through, "no_write_through"
    | _ ->
      Stdio.eprintf "test_sram.exe: unknown variant\n";
      Stdlib.exit 2
  in
  Check.start (Printf.sprintf "sram/%s/%s" geometry tag);
  let make () = if String.equal geometry "prog" then make_prog variant else make_rec variant in
  let a = run make ~seed:1 in
  let b = run make ~seed:2 in
  let differ = List.count (List.zip_exn a b) ~f:(fun ((va, ka), (vb, _)) -> (not ka) && va <> vb) in
  Check.covered "unknown dout differs between power-up fills" differ;
  Check.finish ()
;;
