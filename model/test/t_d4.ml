(* Delivery 4: the points of the second independent review. (a) the VCD after a host error (isa 1.1, 6.2.3:
   the model "marks its outputs invalid until the next chip reset"); (d) what the INIT k report says in the
   cases the review names (documents the implemented reading of questions.txt Q61 / Q68). *)
open Protoemu_model
open H

let contains = T_engine.contains

let vcd_id txt name =
  let lines = String.split_on_char '\n' txt in
  match List.find_opt (fun l -> contains l (" " ^ name ^ " $end")) lines with
  | Some l -> List.nth (String.split_on_char ' ' l) 3
  | None -> raise (Check ("no VCD variable " ^ name))

let run () =
  test "vcd.outputs_x_after_host_error" (fun () ->
      let s, h = T_engine.run1 ~ops:[ wcfg 3 0x00 1; wcfg 3 0x05 0 ] ~cfg:[ (0x02, 0x1000) ] [ 0xCA11; 0xD207; 0x6500 ] in
      let vcd = Vcd.create () in
      let sample () = let v = !vfun s.M.counter in Vcd.sample vcd ~v (step s) in
      for _ = 1 to 5 do sample () done;
      ignore (step s ~op:(wcfg 0 0x13 0x20));   (* host error: OUTCRC pending, PKT_MODE changed *)
      ok "stopped" (s.M.stopped <> None);
      for _ = 1 to 3 do sample () done;
      let txt = Vcd.contents vcd in
      let id = vcd_id txt "uo_out_0" and idin = vcd_id txt "v_ui_in_0" in
      let lines = String.split_on_char '\n' txt in
      ok "uo_out_0 was 1 before the error" (List.mem ("1" ^ id) lines);
      ok "uo_out_0 is x while the outputs are invalid" (List.mem ("x" ^ id) lines);
      ok "an input keeps its value (no x)" (not (List.mem ("x" ^ idin) lines));
      ignore (M.step s ~rst:true ());
      let o = step s in
      Vcd.sample vcd ~v:0 o;
      let txt = Vcd.contents vcd in
      let lines = String.split_on_char '\n' txt in
      ok "after the chip reset a value again" (List.nth (List.filter (fun l -> l = "0" ^ id || l = "1" ^ id || l = "x" ^ id) lines)
                                                 (List.length (List.filter (fun l -> l = "0" ^ id || l = "1" ^ id || l = "x" ^ id) lines) - 1) = "0" ^ id));
  test "diag.init_k_after_an_init_anchor_reading" (fun () ->
      (* SHADOW: ANCHOR (h+2); INIT (h+3, k = 2) held until the peer edge in h+10 (an INIT anchor); NOP; NOP;
         INIT (h+13): the last phase event before it is the INIT anchor of h+10, which ends the count like an
         NCO restart or a reset (Q68 reading B, ruled 2026-11-15): "no anchor" (it was k = 12 under reading A) *)
      let s, h = T_engine.run1 ~ops:[ mode_shadow 0 ] ~cfg:[ (0x04, 0x0400) ] [ 0x4510; 0xD304; 0x2500; 0x2500; 0xD304; 0x6500 ] in
      vfun := (fun c -> if c >= h + 10 then 1 else 0);
      goto s (h + 16);
      let ks = List.filter (fun w -> contains w "INIT anchor lag") (List.rev_map snd s.M.warnings) in
      ok "two reports" (List.length ks = 2);
      ok "first k = 2" (contains (List.nth ks 0) "k = 2");
      ok "second: no anchor (the INIT anchor ends the count)" (contains (List.nth ks 1) "no anchor"))
