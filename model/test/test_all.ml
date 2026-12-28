(* Test driver: decoder tests, core and chip tests, then the summary (exit code 1 on any failure). *)
let () =
  T_decode.run ();
  T_core.run ();
  T_more.run ();
  T_more.run_ports ();
  T_more.run_regress ();
  T_more.run_mut_gap ();
  T_more.run_hfreeze ();
  T_engine.run ();
  T_engine.run2 ();
  T_engine.run3 ();
  T_fix.run ();
  T_shadow.run ();
  T_init.run ();
  T_uart.run ();
  T_appl.run ();
  T_d4.run ();
  T_d5.run ();
  T_d6.run ();
  T_d7.run ();
  T_d8.run ();
  T_d9.run ();
  T_d10.run ();
  H.report ()
