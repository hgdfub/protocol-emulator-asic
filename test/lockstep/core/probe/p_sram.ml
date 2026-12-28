(* Sram.Prog as hw/README.md 3.4 states it: create impl ~instance scope i; inputs clock men wen ren addr din, output dout *)
module Sram = Protoemu_rtl.Sram

let f scope ~clock ~men ~wen ~ren ~addr ~din : Hardcaml.Signal.t =
  let o =
    Sram.Prog.create (Sram.Impl.Standin Sram.Standin_variant.Good) ~instance:"prog_sram_0" scope
      { Sram.Prog.I.clock; men; wen; ren; addr; din }
  in
  o.Sram.Prog.O.dout
