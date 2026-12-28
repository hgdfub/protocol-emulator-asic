(* W11-DITTO-D1 probe (one-off): the internal signals of the Cyclesim of the replay boundary
   (Protoemu_rtl.Boundary.circuit, SRAM stand-in, Config.trace_all, as tools/ditto/rtl/rreplay.ml builds it).
   Lines:
     SIG kind width names      every traced internal signal: kind reg | mem[N] | node | plain (plain: none of
                               Cyclesim.lookup_mem, lookup_reg, lookup_node gives a handle)
     IN / OUT name width       the ports
     COUNT ...                 how many of each kind
     WIRE ...                  the question of PLAN.md section 5: is a named wire (not a register) readable? The wire
                               chip_scrub_active (hw/rtl/scrub.ml: "a wire, no flip-flop" = address < 256; the port
                               busy is that wire) is read through Cyclesim.lookup_node in each of 300 cycles after
                               reset and compared with the port; it must be 1 in exactly 256 of them.
     NODES ...                 every node at most 62 bits wide read once without an exception
     PROBE RESULT PASS|FAIL
   exit 0 iff PASS. *)
open Hardcaml

let sp = Printf.sprintf

let ends_with ~suffix s =
  let n = String.length s and k = String.length suffix in
  n >= k && String.sub s (n - k) k = suffix

let () =
  let circuit =
    Protoemu_rtl.Boundary.circuit ~storage:(Protoemu_rtl.Sram.Impl.Standin Protoemu_rtl.Sram.Standin_variant.Good) ()
  in
  let sim = Cyclesim.create ~config:Cyclesim.Config.trace_all circuit in
  let internals = (Cyclesim.traced sim).Cyclesim.Traced.internal_signals in
  let n_reg = ref 0 and n_mem = ref 0 and n_node = ref 0 and n_plain = ref 0 in
  let nodes = ref [] in
  List.iter
    (fun (s : Cyclesim.Traced.internal_signal) ->
       let w = Signal.width s.Cyclesim.Traced.signal in
       let names = s.Cyclesim.Traced.mangled_names in
       let kind =
         match Cyclesim.lookup_mem sim s with
         | Some m -> incr n_mem; sp "mem[%d]" (Cyclesim.Memory.memory_size m)
         | None -> (
             match Cyclesim.lookup_reg sim s with
             | Some _ -> incr n_reg; "reg"
             | None -> (
                 match Cyclesim.lookup_node sim s with
                 | Some n -> incr n_node; nodes := (names, n, w) :: !nodes; "node"
                 | None -> incr n_plain; "plain"))
       in
       Printf.printf "SIG %s %d %s\n" kind w (String.concat "," names))
    internals;
  List.iter (fun (n, r) -> Printf.printf "IN %s %d\n" n (Bits.width !r)) (Cyclesim.in_ports sim);
  List.iter (fun (n, r) -> Printf.printf "OUT %s %d\n" n (Bits.width !r)) (Cyclesim.out_ports sim);
  Printf.printf "COUNT internal=%d reg=%d mem=%d node=%d plain=%d\n" (List.length internals) !n_reg !n_mem !n_node !n_plain;
  let nodes = List.rev !nodes in
  let set name v =
    let r = Cyclesim.in_port sim name in
    r := Bits.of_int ~width:(Bits.width !r) v
  in
  let fails = ref 0 in
  let wire = "chip_scrub_active" in
  (match List.filter (fun (ns, _, _) -> List.exists (fun n -> n = wire || ends_with ~suffix:("$" ^ wire) n) ns) nodes with
   | [ (_, node, w) ] ->
     Cyclesim.reset sim;
     let step rst =
       set "rst_sync_n" (if rst then 0 else 1);
       set "ext" 0; set "op_valid" 0; set "op_type" 0; set "op_addr" 0; set "op_data" 0;
       Cyclesim.cycle_check sim;
       Cyclesim.cycle_before_clock_edge sim
     and fin () = Cyclesim.cycle_at_clock_edge sim; Cyclesim.cycle_after_clock_edge sim in
     for _ = 1 to 2 do step true; fin () done;
     let equal = ref 0 and ones = ref 0 and first0 = ref (-1) in
     for c = 0 to 299 do
       step false;
       let v = Cyclesim.Node.to_int node in
       let p = Bits.to_int !(Cyclesim.out_port ~clock_edge:Side.Before sim "busy") in
       if v = p then incr equal;
       if v = 1 then incr ones else if !first0 < 0 then first0 := c;
       fin ()
     done;
     let ok = !equal = 300 && !ones = 256 && !first0 = 256 in
     if not ok then incr fails;
     Printf.printf "WIRE %s width=%d cycles=300 equal_to_port_busy=%d ones=%d first_zero_cycle=%d %s\n" wire w !equal !ones
       !first0 (if ok then "ok" else "WRONG")
   | l ->
     incr fails;
     Printf.printf "WIRE %s: %d nodes of that name WRONG\n" wire (List.length l));
  let read = ref 0 and wide = ref 0 and exn = ref 0 in
  List.iter
    (fun (_, n, w) ->
       if w > 62 then incr wide
       else match Cyclesim.Node.to_int n with _ -> incr read | exception _ -> incr exn)
    nodes;
  if !exn > 0 then incr fails;
  Printf.printf "NODES read=%d wider_than_62=%d exceptions=%d\n" !read !wide !exn;
  Printf.printf "PROBE RESULT %s\n" (if !fails = 0 then "PASS" else "FAIL");
  exit (if !fails = 0 then 0 else 1)
