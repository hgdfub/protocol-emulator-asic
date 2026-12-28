(* W4-A2 task 4 (a): read the named registers of the probe design in Cyclesim every cycle.
   Usage: cyc.exe [--bad] [--wrong]
     --bad    simulate variant Bad_acc_reset (acc resets to 0xA4): the self-check must fail
     --wrong  the reference expects acc to reset to 0xA6: the self-check must fail
   Prints:
     LOOKUP lines: lookup_reg_by_name for each candidate name, with the default config and with
       Cyclesim.Config.trace_all; and the internal signal names trace_all keeps;
     one "D k ..." line per cycle (post-edge values, the format sim_main.cpp prints, so the two dumps can be
       compared with diff);
     "CYC SELFCHECK PASS|FAIL (...)" from comparing every register every cycle with an OCaml reference model
       written from the comment in src/probe_names.ml (not from the circuit). Exit 0 only on PASS.
   Stimulus (same in sim_main.cpp): N = 64 cycles; rst_n = 0 in cycles 0, 1, 20, 21, else 1; per cycle
   x <- (x * 1103515245 + 12345) land 0x7FFFFFFF from x = 12345, en = ((x lsr 16) land 3) <> 0,
   d = (x lsr 8) land 0xFF. Cyclesim.reset once before cycle 0 (the asynchronous part of rst_n = 0). *)
open! Base
open Hardcaml
open Lockstep_probe_names

let n_cycles = 64
let has a = Array.exists Stdlib.Sys.argv ~f:(String.equal a)

let () =
  let bad = has "--bad" and wrong = has "--wrong" in
  let variant = if bad then Probe_names.Bad_acc_reset else Probe_names.Good in
  let circuit, _ = Probe_names.circuit ~variant ~flatten:true () in
  let candidates = [ "cnt"; "acc"; "flag"; "sreg"; "u_sub$sreg"; "u_sub.sreg"; "u_sub_sreg" ] in
  let sim0 = Cyclesim.create circuit in
  List.iter candidates ~f:(fun nm ->
    Stdio.printf "LOOKUP default-config lookup_reg_by_name %S -> %s\n" nm
      (if Option.is_some (Cyclesim.lookup_reg_by_name sim0 nm) then "Some" else "None"));
  let sim = Cyclesim.create ~config:Cyclesim.Config.trace_all circuit in
  List.iter candidates ~f:(fun nm ->
    Stdio.printf "LOOKUP trace_all lookup_reg_by_name %S -> %s\n" nm
      (if Option.is_some (Cyclesim.lookup_reg_by_name sim nm) then "Some" else "None"));
  let internal =
    List.concat_map (Cyclesim.traced sim).Cyclesim.Traced.internal_signals ~f:(fun s ->
      s.Cyclesim.Traced.mangled_names)
  in
  Stdio.printf "LOOKUP trace_all internal signal names: %s\n" (String.concat ~sep:" " internal);
  let find nm =
    match Cyclesim.lookup_reg_by_name sim nm with
    | Some r -> r
    | None ->
      Stdio.printf "CYC SELFCHECK FAIL (register %s not found by name)\n" nm;
      Stdlib.exit 1
  in
  let sub_name =
    match List.find [ "u_sub$sreg"; "u_sub.sreg"; "u_sub_sreg"; "sreg" ] ~f:(fun nm ->
            Option.is_some (Cyclesim.lookup_reg_by_name sim nm)) with
    | Some nm -> nm
    | None -> "u_sub$sreg"
  in
  Stdio.printf "LOOKUP submodule register used: %S\n" sub_name;
  let r_cnt = find "cnt" and r_acc = find "acc" and r_flag = find "flag" and r_sreg = find sub_name in
  let rst_n = Cyclesim.in_port sim "rst_n" and en = Cyclesim.in_port sim "en" and d = Cyclesim.in_port sim "d" in
  let o = Cyclesim.out_port sim "o" in
  (* the reference model *)
  let acc_reset = if wrong then 0xA6 else 0xA5 in
  let m_cnt = ref 0 and m_acc = ref acc_reset and m_flag = ref 1 and m_sreg = ref 0x3C in
  let x = ref 12345 in
  let mism = ref 0 and compared = ref 0 in
  Cyclesim.reset sim;
  for k = 0 to n_cycles - 1 do
    x := ((!x * 1103515245) + 12345) land 0x7FFFFFFF;
    let r = if k = 0 || k = 1 || k = 20 || k = 21 then 0 else 1 in
    let e = if (!x lsr 16) land 3 <> 0 then 1 else 0 in
    let dv = (!x lsr 8) land 0xFF in
    rst_n := Bits.of_int ~width:1 r;
    en := Bits.of_int ~width:1 e;
    d := Bits.of_int ~width:8 dv;
    Cyclesim.cycle sim;
    if r = 0
    then (
      m_cnt := 0;
      m_acc := acc_reset;
      m_flag := 1;
      m_sreg := 0x3C)
    else (
      let old_cnt = !m_cnt in
      m_flag := if old_cnt = 3 then 1 else 0;
      if e = 1
      then (
        m_cnt := (old_cnt + 1) land 0xFF;
        m_acc := (!m_acc + dv) land 0xFF;
        m_sreg := !m_sreg lxor dv));
    let got_cnt = Cyclesim.Reg.to_int r_cnt
    and got_acc = Cyclesim.Reg.to_int r_acc
    and got_flag = Cyclesim.Reg.to_int r_flag
    and got_sreg = Cyclesim.Reg.to_int r_sreg in
    Stdio.printf "D %d rst_n=%d en=%d d=%02x cnt=%02x acc=%02x flag=%d sreg=%02x o=%d\n" k r e dv got_cnt
      got_acc got_flag got_sreg (Bits.to_int !o);
    List.iter
      [ "cnt", got_cnt, !m_cnt; "acc", got_acc, !m_acc; "flag", got_flag, !m_flag; "sreg", got_sreg, !m_sreg ]
      ~f:(fun (nm, g, w) ->
        Int.incr compared;
        if g <> w
        then (
          Int.incr mism;
          Stdio.printf "MISMATCH cycle %d %s: read 0x%02x, reference 0x%02x\n" k nm g w))
  done;
  if !mism = 0
  then Stdio.printf "CYC SELFCHECK PASS (%d cycles, %d register reads compared)\n" n_cycles !compared
  else Stdio.printf "CYC SELFCHECK FAIL (%d of %d register reads differ)\n" !mism !compared;
  Stdlib.exit (if !mism = 0 then 0 else 1)
;;
