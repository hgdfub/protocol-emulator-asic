(* pasm: the protoemu assembler command line (isa.md §5.10); all logic is in Protoemu_asm.Asm.main. *)
let () = exit (Protoemu_asm.Asm.main Sys.argv)
