(* Stubs of the blocks around a core that later steps build (hw/README.md section 15.4). Until step D3 this file also
   held [core_unit], which wired one core to its blocks; since step D3 that wiring is Core_units.create (section
   15.10), and Stubs.Boundary instantiates the Engine stub below for the environment inputs of the entry point (section
   15.10.4); the Vis stub is no longer instantiated since W4-G step G1 (the crossbar gives vis, vis_prev; section
   16.6). Since W4-E step E1 the NCO is a real block in the unit (hw/rtl/nco.ml, section 15.11); its stub is removed.

   Each stub has the ports of the real block: [I] what it will receive (from the chip, the boundary's OP
   decode and the core's outputs) and [O] what it gives the core. [create] ignores its inputs and drives every
   output with the documented reset value of that source (isa §2.15.3 for configuration fields, §2.1 and §2.17
   for state). Hardcaml drops the unread inputs. The step that owns a block replaces its [create] and keeps (or
   extends) the ports. Since W4-D step D2 the configuration table, the FIFOs, the timer and the divergence
   outlet are real blocks in their own files (hw/rtl/cfg_table.ml, fifo.ml, timer.ml, divergence.ml; the
   aliases below keep the D1 paths); engine and VIS remain stubs (NCO: W4-E step E1); the shadow unit's ACCEPT hook is a stub since W4-E
   step E2. *)

(* step D2: the real blocks (hw/README.md section 15.9). [open Hardcaml] shadows hw/rtl/fifo.ml with
   Hardcaml.Fifo, so the FIFO block is bound under another name first. *)
module Rtl_fifo = Fifo
open! Base
open Hardcaml
open Signal
module Cfg_table = Cfg_table
module Fifo = Rtl_fifo
module Timer = Timer
module Divergence = Divergence

let tie w v = of_int ~width:w v

(* bit engine and packet mode (W4-F) *)
module Engine = struct
  module I = struct
    type 'a t =
      { clock : 'a
      ; rst_sync_n : 'a
      ; op_reset : 'a
      ; retire : 'a
      ; dout : 'a [@bits 16]
      ; osr : 'a [@bits 16]
      ; osr_cnt : 'a [@bits 5]
      ; isr : 'a [@bits 16]
      ; isr_cnt : 'a [@bits 5]
      ; tick : 'a (* since W4-E step E1: the unit's Nco, the tick event (B1) *)
      ; tick_u : 'a (* the unsuppressed tick (receive mask, isa §6.11) *)
      }
    [@@deriving hardcaml]
  end

  module O = struct
    type 'a t =
      { outb_blk : 'a
      ; inb_blk : 'a
      ; crcok : 'a
      ; stufferr : 'a
      ; pkteop : 'a
      ; bareeop : 'a
      ; pidreg : 'a [@bits 8]
      ; rephase : 'a (* since W4-E step E1: to the unit's Nco *)
      ; engine_owned : 'a
      }
    [@@deriving hardcaml]
  end

  (* reset: AUTOPULL = AUTOPUSH = 0, packet flags 0, PIDREG 0; no re-phase, no engine-owned slot. [rephase] and
     [engine_owned] are rst_sync_n AND 0 built with Signal.Unoptimized (hw/README.md section 15.4, second exception):
     0 in every simulator, from the reset only (no path through a core), so the NCO's re-phase branch and its
     engine_owned gate are not folded out of the generated Verilog. *)
  let create _scope (i : Signal.t I.t) : Signal.t O.t =
    let zero_unfolded () = Signal.Unoptimized.( &: ) i.rst_sync_n gnd in
    { O.outb_blk = gnd
    ; inb_blk = gnd
    ; crcok = gnd
    ; stufferr = gnd
    ; pkteop = gnd
    ; bareeop = gnd
    ; pidreg = tie 8 0
    ; rephase = zero_unfolded ()
    ; engine_owned = zero_unfolded ()
    }
  ;;
end

(* the shadow unit's ACCEPT hook to the NCO (W6; since W4-E step E2, hw/README.md section 15.12.5): instantiated by
   Stubs.Boundary only on a core with FOLLOW. [accept] and [accept_err] are rst_sync_n AND 0 built with
   Signal.Unoptimized (section 15.4, second exception), so a FOLLOW_RTL 1 build keeps the NCO's FOLLOW row. *)
module Shadow = struct
  module I = struct
    type 'a t =
      { clock : 'a
      ; rst_sync_n : 'a
      }
    [@@deriving hardcaml]
  end

  module O = struct
    type 'a t =
      { accept : 'a
      ; accept_err : 'a [@bits 9]
      }
    [@@deriving hardcaml]
  end

  let create _scope (i : Signal.t I.t) : Signal.t O.t =
    let zero_unfolded () = Signal.Unoptimized.( &: ) i.rst_sync_n gnd in
    { O.accept = zero_unfolded (); accept_err = concat_msb (List.init 9 ~f:(fun _ -> zero_unfolded ())) }
  ;;
end

(* VIS and VIS_PREV of the core's vpins through INSEL (W4-G: synchronisers, readback, crossbar). Not instantiated since
   W4-G step G1 (hw/rtl/crossbar.ml; hw/README.md section 16.6); kept as the record of the W4-D environment. *)
module Vis = struct
  module I = struct
    type 'a t =
      { clock : 'a
      ; rst_sync_n : 'a
      ; ext : 'a [@bits 13]
      }
    [@@deriving hardcaml]
  end

  module O = struct
    type 'a t =
      { vis : 'a [@bits 4]
      ; vis_prev : 'a [@bits 4]
      }
    [@@deriving hardcaml]
  end

  (* reset: the synchronisers are 0 and INSEL selects code 0. Unlike the other stubs, the outputs are not
     constants: each bit is (XOR of the inputs) AND 0 built with Signal.Unoptimized, the pattern of
     Stubs.tie0 (hw/README.md section 4), so 0 in every simulator. A constant VIS lets Hardcaml fold the
     EDGE and CHG logic of Next_addr away, which leaves bits of the WAIT operand unread in the generated
     Verilog (lint UNUSEDSIGNAL, run runA-20261119205049; hw/README.md section 15.7). The inputs are chip
     pins and the reset, never core outputs, so this adds no combinational path through a core. *)
  let create _scope (i : Signal.t I.t) : Signal.t O.t =
    let sink = reduce ~f:( ^: ) (bits_lsb (concat_msb [ i.rst_sync_n; i.ext ])) in
    let zeros () = concat_msb (List.init 4 ~f:(fun _ -> Signal.Unoptimized.( &: ) sink gnd)) in
    { O.vis = zeros (); vis_prev = zeros () }
  ;;
end
