(* test_hifdiff.exe: unit tests of the host_if differential bench (W4-I part 2, role 乙, 2026-11-21; contract
   docs/plans/w4-i/diff/README.md section 6). Written before the implementation, against hifdiff.mli and stims.mli.
   One "PASS <name>" / "FAIL <name> <why>" line per test, then "HIFDIFF-TESTS SUMMARY pass=<p> fail=<f>"; exit 1 on
   any failure. Every loop is bounded by a finite stream. *)
open Lockstep_hifdiff
module H = Hifdiff
module T = Hif_ref.Types
module SP = Hif_ref.Spi_pins
module Bits = Hardcaml.Bits

let sp = Printf.sprintf
let npass = ref 0
let nfail = ref 0

let test name f =
  let r = try f () with e -> Error ("exception " ^ Printexc.to_string e) in
  match r with
  | Ok () -> incr npass; Printf.printf "PASS %s\n%!" name
  | Error why -> incr nfail; Printf.printf "FAIL %s %s\n%!" name why

let ( let* ) r f = match r with Ok x -> f x | Error e -> Error e
let req c msg = if c then Ok () else Error msg
let rec all = function [] -> Ok () | r :: t -> ( match r with Ok () -> all t | e -> e)
let show l = "[" ^ String.concat "; " (List.map (fun (f, a, b) -> sp "%s rtl=%s ref=%s" f a b) l) ^ "]"
let contains ~sub s =
  let n = String.length s and k = String.length sub in
  let rec go i = i + k <= n && (String.sub s i k = sub || go (i + 1)) in
  go 0

let idle = H.idle_obs

(* ---------------------------------------------------------------- helpers on streams *)

(* the first frame's CS_n fall moved to 4 cycles before its first rising SCK edge (t_CSS = 4) *)
let break_tcss (s : H.stream) =
  let p = Array.copy s.H.pins in
  let n = Array.length p in
  let rec fall i = if i >= n then None else if p.(i - 1).SP.cs_n && not p.(i).SP.cs_n then Some i else fall (i + 1) in
  match fall 1 with
  | None -> None
  | Some f ->
    let rec rise i = if i >= n then None else if (not p.(i - 1).SP.sck) && p.(i).SP.sck && not p.(i).SP.cs_n then Some i else rise (i + 1) in
    ( match rise (f + 1) with
      | Some r when r - f >= 5 ->
        for i = f to r - 5 do p.(i) <- { (p.(i)) with SP.cs_n = true; sck = false } done;
        Some { s with H.pins = p }
      | _ -> None )

let small ?(n = 60) ?(o7 = []) ?(pin = fun _ -> SP.idle) ?(rst = fun c -> c < 3) ?(env = fun _ -> H.env0) () =
  { H.name = "t"; seed = 0; pins = Array.init n pin; rst = Array.init n rst; env = Array.init n env;
    rec_mem = Array.make 512 0; o7; expect = [] }

let is_ok = function Ok () -> true | Error _ -> false
let err_text = function Ok () -> "Ok" | Error e -> e

(* the cycles of the reference's OPs and local actions on a stream (Contract P stepped directly) *)
let ref_action_cycles (s : H.stream) =
  let chip = Hif_ref.Chip.create { T.default_build with T.init_rtl = true; design_id = H.default_design_id } in
  let ops = ref [] and locs = ref [] in
  Array.iteri
    (fun c (p : SP.pin) ->
       let o =
         Hif_ref.Chip.step chip
           { T.rst_sync = s.H.rst.(c); pad_sck = p.SP.sck; pad_cs_n = p.SP.cs_n; pad_mosi = p.SP.mosi;
             status = H.status_of s.H.env.(c) ~rec_mem:(fun a -> s.H.rec_mem.(a)) }
       in
       if o.T.op <> None then ops := c :: !ops;
       if o.T.local <> None then locs := c :: !locs)
    s.H.pins;
  (List.rev !ops, List.rev !locs)

(* ---------------------------------------------------------------- comparison *)

let () =
  test "compare-equal-and-miso" (fun () ->
      let* () = req (H.compare_obs ~rtl:idle ~ref_:idle = []) "equal observations gave differences" in
      match H.compare_obs ~rtl:{ idle with H.miso = true } ~ref_:idle with
      | [ ("miso", "1", "0") ] -> Ok ()
      | l -> Error (sp "miso 1 vs 0 gave %s" (show l)));

  test "compare-each-field" (fun () ->
      let cases =
        [ ("op", { idle with H.op = Some (1, 0x123, 0xBEEF) }, idle);
          ("op", { idle with H.op = Some (1, 2, 3) }, { idle with H.op = Some (1, 2, 4) });
          ("op", { idle with H.op = Some (1, 2, 3) }, { idle with H.op = Some (5, 2, 3) });
          ("local", { idle with H.locals = [ H.L_arm ] }, idle);
          ("local", { idle with H.locals = [ H.L_mark 1 ] }, { idle with H.locals = [ H.L_mark 2 ] });
          ("local", { idle with H.locals = [ H.L_hifclr 0x81 ] }, { idle with H.locals = [ H.L_hifclr 0x01 ] });
          ("local", { idle with H.locals = [ H.L_reccfg; H.L_arm ] }, { idle with H.locals = [ H.L_reccfg ] });
          ("hif_err", { idle with H.hif_err = 1 }, idle);
          ("hif_crc", { idle with H.hif_crc = 0x7DD3 }, idle);
          ("rec_cfg0", { idle with H.rec_cfg0 = 0x0F15 }, idle);
          ("rec_cfg1", { idle with H.rec_cfg1 = 0x01E3 }, idle);
          ("op_idle", { idle with H.op_idle_bad = true }, idle);
          ("strobe_idle", { idle with H.strobe_idle_bad = true }, idle) ]
      in
      all
        (List.map
           (fun (f, rtl, ref_) ->
              match H.compare_obs ~rtl ~ref_ with
              | [ (g, a, b) ] when g = f && a <> b && a <> "" && b <> "" -> Ok ()
              | l -> Error (sp "field %s: got %s" f (show l)))
           cases));

  test "compare-two-fields-in-order" (fun () ->
      match H.compare_obs ~rtl:{ idle with H.miso = true; hif_crc = 1 } ~ref_:idle with
      | [ ("miso", _, _); ("hif_crc", _, _) ] -> Ok ()
      | l -> Error (show l));

  (* ---------------------------------------------------------------- decodes *)
  test "rtl-decode" (fun () ->
      let ports l n = try List.assoc n l with Not_found -> 0 in
      let base = [ ("crc", 0xFFFF); ("rec_cfg0", 0x0F14) ] in
      let o = H.obs_of_ports (ports base) in
      let* () = req (o = idle) ("idle ports: " ^ H.string_of_obs o) in
      let o = H.obs_of_ports (ports ([ ("op_valid", 1); ("op_type", 3); ("op_addr", 0x100); ("op_data", 0x1234) ] @ base)) in
      let* () = req (o.H.op = Some (3, 0x100, 0x1234) && not o.H.op_idle_bad) ("op: " ^ H.string_of_obs o) in
      let o = H.obs_of_ports (ports ([ ("op_valid", 0); ("op_type", 2) ] @ base)) in
      let* () = req (o.H.op = None && o.H.op_idle_bad) ("op_type without op_valid: " ^ H.string_of_obs o) in
      let o = H.obs_of_ports (ports ([ ("mark", 1); ("mark_tag", 0xABCD) ] @ base)) in
      let* () = req (o.H.locals = [ H.L_mark 0xABCD ] && not o.H.strobe_idle_bad) ("mark: " ^ H.string_of_obs o) in
      let o = H.obs_of_ports (ports ([ ("mark_tag", 5) ] @ base)) in
      let* () = req (o.H.locals = [] && o.H.strobe_idle_bad) ("mark_tag without mark: " ^ H.string_of_obs o) in
      let o = H.obs_of_ports (ports ([ ("hifclr_m", 4) ] @ base)) in
      let* () = req (o.H.locals = [] && o.H.strobe_idle_bad) ("hifclr_m without hifclr: " ^ H.string_of_obs o) in
      let o =
        H.obs_of_ports
          (ports [ ("arm", 1); ("recclose", 1); ("reccfg", 1); ("hifclr", 1); ("hifclr_m", 0x9F); ("miso", 1);
                   ("err", 5); ("crc", 0x1234); ("rec_cfg0", 0x0ABC); ("rec_cfg1", 0x01E3) ])
      in
      req
        (o.H.locals = [ H.L_arm; H.L_recclose; H.L_reccfg; H.L_hifclr 0x9F ] && o.H.miso && o.H.hif_err = 5
         && o.H.hif_crc = 0x1234 && o.H.rec_cfg0 = 0x0ABC && o.H.rec_cfg1 = 0x01E3)
        ("strobes and registers: " ^ H.string_of_obs o));

  test "ref-decode" (fun () ->
      let out =
        { T.op = Some { T.typ = 6; addr = 0x105; data = 0x00FF }; local = Some (T.Reccfg (0x0F15, 0x0003));
          miso = true; hif_err = 2; hif_crc = 0x1234; rec_cfg0 = 0x0F14; rec_cfg1 = 0 }
      in
      let o = H.obs_of_ref out in
      let* () =
        req
          (o.H.op = Some (6, 0x105, 0xFF) && o.H.locals = [ H.L_reccfg ] && o.H.miso && o.H.hif_err = 2
           && o.H.hif_crc = 0x1234 && o.H.rec_cfg0 = 0x0F14 && o.H.rec_cfg1 = 0)
          ("decode: " ^ H.string_of_obs o)
      in
      let* () = req (H.reccfg_payload out = Some (0x0F15, 0x0003)) "reccfg payload" in
      let loc l = (H.obs_of_ref { out with T.local = l; op = None }).H.locals in
      let* () = req (loc (Some (T.Mark 0x55AA)) = [ H.L_mark 0x55AA ]) "mark" in
      let* () = req (loc (Some (T.Hifclr 0x81)) = [ H.L_hifclr 0x81 ]) "hifclr" in
      let* () = req (loc (Some T.Arm) = [ H.L_arm ] && loc (Some T.Recclose) = [ H.L_recclose ]) "arm, recclose" in
      req (loc None = [] && H.reccfg_payload { out with T.local = None } = None) "none");

  (* ---------------------------------------------------------------- macro, inputs, status *)
  test "macro-model" (fun () ->
      let m = H.Macro.create ~seed:7 in
      let d0 = H.Macro.dout m in
      let mem = Array.init 512 (fun i -> ((i * 37) + 11) land 0xFFFF) in
      H.Macro.step m ~req:false ~addr:5 ~mem;
      let* () = req (H.Macro.dout m = d0 && d0 >= 0 && d0 <= 0xFFFF) "power-up value not held without a read" in
      H.Macro.step m ~req:true ~addr:5 ~mem;
      let* () = req (H.Macro.dout m = mem.(5)) (sp "read of 5 gave 0x%04x" (H.Macro.dout m)) in
      H.Macro.step m ~req:false ~addr:9 ~mem;
      let* () = req (H.Macro.dout m = mem.(5)) "not held after a read" in
      H.Macro.step m ~req:true ~addr:511 ~mem;
      req (H.Macro.dout m = mem.(511)) "read of 511");

  test "rtl-input-packing" (fun () ->
      let e =
        { H.env0 with
          H.tx_cnt = [| 1; 2; 8 |]; rx_cnt = [| 3; 0; 5 |]; rx_head = [| 0x1111; 0x2222; 0xABCD |];
          rmap = Array.init 64 (fun i -> if i = 0x3A then H.param_word else if i = 0x3B then H.param2_word else i * 0x101);
          halted = [| true; false; true |]; ran = [| false; true; false |]; ill = [| false; false; true |];
          rec_wcnt = 512; rec_state = 3; busy = true; chain_empty = true }
      in
      let l = H.rtl_inputs e in
      let names =
        [ "busy"; "halted"; "ran"; "ill"; "op_rej"; "attn"; "tx_count"; "rx_count"; "rx_head"; "rmap"; "rec_state";
          "rec_ovf"; "chain_empty"; "rec_wcnt" ]
      in
      let* () = req (List.for_all (fun n -> List.mem_assoc n l) names && List.length l = 14) "port list" in
      let g n = List.assoc n l in
      let f n hi lo = Bits.to_int (Bits.select (g n) hi lo) in
      let* () = req (Bits.width (g "rmap") = 1024 && Bits.width (g "rx_head") = 48 && Bits.width (g "tx_count") = 12) "widths" in
      let* () = all (List.init 64 (fun ra -> req (f "rmap" ((16 * ra) + 15) (16 * ra) = e.H.rmap.(ra)) (sp "rmap word 0x%02x" ra))) in
      let* () = all (List.init 3 (fun n -> req (f "tx_count" ((4 * n) + 3) (4 * n) = e.H.tx_cnt.(n) && f "rx_count" ((4 * n) + 3) (4 * n) = e.H.rx_cnt.(n)) (sp "counts core %d" n))) in
      let* () = all (List.init 3 (fun n -> req (f "rx_head" ((16 * n) + 15) (16 * n) = e.H.rx_head.(n)) (sp "head core %d" n))) in
      req
        (Bits.to_int (g "halted") = 0b101 && Bits.to_int (g "ran") = 0b010 && Bits.to_int (g "ill") = 0b100
         && Bits.to_int (g "rec_wcnt") = 512 && Bits.width (g "rec_wcnt") = 10 && Bits.to_int (g "rec_state") = 3
         && Bits.to_int (g "busy") = 1 && Bits.to_int (g "chain_empty") = 1 && Bits.to_int (g "rec_ovf") = 0)
        "single fields");

  test "status-and-params" (fun () ->
      let* () = req (H.param_word = 0x2988 && H.param2_word = 0x29 && H.default_design_id = 0xA5C31E69) "constants" in
      let* () = req (H.env0.H.rmap.(0x3A) = 0x2988 && H.env0.H.rmap.(0x3B) = 0x29 && Array.length H.env0.H.rmap = 64) "env0 rmap" in
      let e = { H.env0 with H.rmap = Array.init 64 (fun i -> 0x100 + i); rx_cnt = [| 0; 7; 0 |]; rec_wcnt = 9 } in
      let s = H.status_of e ~rec_mem:(fun a -> a * 3) in
      req (s.T.rmap 0x05 = 0x105 && s.T.rmap 0x36 = 0x136 && s.T.rx_cnt.(1) = 7 && s.T.rec_wcnt = 9 && s.T.rec_mem 4 = 12)
        "status fields");

  (* ---------------------------------------------------------------- validity checks *)
  test "check-directed-valid" (fun () ->
      let s = Stims.get "d-a14" 1 in
      let* () = req (Array.length s.H.pins > 1000) "d-a14 too short" in
      req (is_ok (H.check_stream s)) ("d-a14: " ^ err_text (H.check_stream s)));

  test "check-tcss" (fun () ->
      match break_tcss (Stims.get "d-a14" 1) with
      | None -> Error "could not cut t_CSS"
      | Some b -> (
          match H.check_stream b with
          | Ok () -> Error "t_CSS = 4 accepted"
          | Error e -> req (contains ~sub:"t_CSS" e) ("message without t_CSS: " ^ e)));

  test "check-o7-window" (fun () ->
      let win c = c >= 20 && c < 30 in
      let pin c = if win c then { SP.sck = true; cs_n = true; mosi = c land 1 = 1 } else SP.idle in
      let good = small ~pin ~o7:[ (20, 30) ] () in
      let* () = req (is_ok (H.check_stream good)) ("declared window: " ^ err_text (H.check_stream good)) in
      let* () = req (not (is_ok (H.check_stream { good with H.o7 = [] }))) "SCK high with CS_n high outside a window accepted" in
      let near = small ~o7:[ (20, 30) ] ~pin:(fun c -> if c = 17 then { SP.idle with SP.cs_n = false } else pin c) () in
      let* () = req (not (is_ok (H.check_stream near))) "CS_n low 3 cycles before a window accepted" in
      let after = small ~o7:[ (20, 30) ] ~pin:(fun c -> if c = 32 then { SP.idle with SP.cs_n = false } else pin c) () in
      req (not (is_ok (H.check_stream after))) "CS_n low 2 cycles after a window accepted");

  test "check-env-and-reset" (fun () ->
      let st3 = small ~env:(fun c -> { H.env0 with H.rec_state = 3; rec_wcnt = (if c >= 30 then 7 else 5) }) () in
      let st2 = small ~env:(fun c -> { H.env0 with H.rec_state = 2; rec_wcnt = (if c >= 30 then 7 else 5) }) () in
      let frame c = if c >= 20 && c < 40 then { SP.idle with SP.cs_n = false } else SP.idle in
      let back = small ~pin:frame ~env:(fun c -> { H.env0 with H.rec_state = (if c >= 30 then 0 else 2) }) () in
      let fwd = small ~pin:frame ~env:(fun c -> { H.env0 with H.rec_state = (if c >= 30 then 2 else 0) }) () in
      let nine = small ~env:(fun c -> if c = 40 then { H.env0 with H.tx_cnt = [| 0; 9; 0 |] } else H.env0) () in
      let wcnt = small ~env:(fun _ -> { H.env0 with H.rec_wcnt = 513 }) () in
      let lowrel = small ~pin:(fun c -> if c >= 1 && c < 10 then { SP.idle with SP.cs_n = false } else SP.idle) () in
      let norst = small ~rst:(fun c -> c = 1) () in
      let* () = req (is_ok (H.check_stream st2)) ("REC_WCNT change in STATE 2: " ^ err_text (H.check_stream st2)) in
      let* () = req (is_ok (H.check_stream fwd)) ("STATE 0 -> 2 in a frame: " ^ err_text (H.check_stream fwd)) in
      all
        [ req (not (is_ok (H.check_stream st3))) "REC_WCNT change in STATE 3 accepted";
          req (not (is_ok (H.check_stream back))) "STATE 2 -> 0 inside a frame accepted";
          req (not (is_ok (H.check_stream nine))) "TX count 9 accepted";
          req (not (is_ok (H.check_stream wcnt))) "REC_WCNT 513 accepted";
          req (not (is_ok (H.check_stream lowrel))) "reset released with CS_n low accepted";
          req (not (is_ok (H.check_stream norst))) "cycle 0 without rst_sync accepted" ]);

  test "stims-valid-deterministic" (fun () ->
      let* () = req (List.length Stims.directed = 10) (sp "%d directed stimuli" (List.length Stims.directed)) in
      let* members = match List.assoc_opt "all" Stims.sets with Some m -> Ok m | None -> Error "no set all" in
      let* () = req (List.mem_assoc "mutant" Stims.sets && List.length members >= 20) "sets" in
      all
        (List.map
           (fun (name, _) ->
              let s = Stims.get name 1 in
              let s' = Stims.get name 1 in
              let* () = req (Array.length s.H.pins > 500) (name ^ " too short") in
              let* () = req (H.stream_md5 s = H.stream_md5 s') (name ^ " not deterministic") in
              let* () = req (is_ok (H.check_stream s)) (name ^ ": " ^ err_text (H.check_stream s)) in
              match break_tcss s with
              | None -> Error (name ^ ": no frame to cut")
              | Some b -> req (not (is_ok (H.check_stream b))) (name ^ ": cut t_CSS accepted"))
           (List.sort_uniq compare members)));

  test "plant-parse-apply" (fun () ->
      let* () = req (H.parse_plant "miso@12" = Ok { H.field = "miso"; at = H.At_cycle 12 }) "miso@12" in
      let* () = req (H.parse_plant "op@op3" = Ok { H.field = "op"; at = H.At_op 3 }) "op@op3" in
      let* () = req (H.parse_plant "local@local0" = Ok { H.field = "local"; at = H.At_local 0 }) "local@local0" in
      let bad s = match H.parse_plant s with Ok _ -> Error ("accepted " ^ s) | Error _ -> Ok () in
      let* () = all [ bad "foo@1"; bad "miso"; bad "miso@x"; bad "op@op"; bad "" ] in
      let a f o = H.apply_plant f o in
      all
        [ req ((a "miso" idle).H.miso = true) "miso";
          req ((a "hif_crc" idle).H.hif_crc = 0xFFFE) "hif_crc";
          req ((a "hif_err" idle).H.hif_err = 1) "hif_err";
          req ((a "rec_cfg0" idle).H.rec_cfg0 = 0x0F15 && (a "rec_cfg1" idle).H.rec_cfg1 = 1) "rec_cfg";
          req ((a "op" idle).H.op <> None && (a "op" { idle with H.op = Some (1, 2, 3) }).H.op = None) "op";
          req ((a "local" idle).H.locals <> [] && (a "local" { idle with H.locals = [ H.L_mark 1 ] }).H.locals = []) "local" ]);

  test "rdb-rule" (fun () ->
      all
        [ req (H.rdb_ok ~in_rdboot:true ~req:true ~addr:4 ~wcnt:5) "read below REC_WCNT refused";
          req (not (H.rdb_ok ~in_rdboot:true ~req:true ~addr:5 ~wcnt:5)) "read at REC_WCNT allowed";
          req (not (H.rdb_ok ~in_rdboot:false ~req:true ~addr:0 ~wcnt:5)) "read outside RDBOOT allowed";
          req (H.rdb_ok ~in_rdboot:false ~req:false ~addr:7 ~wcnt:0) "no read flagged" ]);

  test "expect-and-cover" (fun () ->
      let c = H.empty_cover () in
      c.H.op_types.(0) <- 2;
      c.H.local_kinds.(0) <- 1;
      let* () = req (is_ok (H.expect_ok [ H.Min_op (0, 2); H.Min_local ("arm", 1) ] c)) "met expectations refused" in
      let* () = req (not (is_ok (H.expect_ok [ H.Min_op (0, 3) ] c))) "Min_op (0, 3) with 2 accepted" in
      let* () = req (not (is_ok (H.expect_ok [ H.Min_local ("mark", 1) ] c))) "Min_local mark accepted" in
      let d = H.add_cover c c in
      req (d.H.op_types.(0) = 4 && d.H.local_kinds.(0) = 2) "add_cover");

  (* W7-HDX (2026-12-12, README section 9): the planted list of hw/rtl/host_if.ml at cd8edb4b, by name, so that a change
     of the list fails here until the test is updated; was 21 up to hw 0931d91 (W6-T1 added op_early and comb_ref,
     W7-R2 rdboot_no_chain_empty; measured: raw/w7x-newpin-20261212090209.txt "FAIL variants-list 24 variants").
     comb_ref is the one member that is not a defect (Variant_policy, hw/README.md 23.6). *)
  test "variants-list" (fun () ->
      let want =
        [ "ack_not_inverted"; "op_registered"; "no_halted_check"; "refbit_on_illegal"; "rdboot_no_past"; "pop_at_3";
          "pop_at_5"; "snapshot_at_byte1"; "xfer_wrap"; "cfg0_early"; "crc_swapped"; "read_torn"; "read_clears";
          "hifclr_crc_ignored"; "busy_at_byte0"; "bitc_not_cleared"; "miso_two_regs"; "mark_no_recheck";
          "err_no_hiferr"; "mark_ref_00"; "o7_no_reset"; "op_early"; "comb_ref"; "rdboot_no_chain_empty" ]
      in
      let srt = List.sort compare in
      let missing = List.filter (fun v -> not (List.mem v H.variants)) want
      and extra = List.filter (fun v -> not (List.mem v want)) H.variants in
      let* () =
        req
          (srt H.variants = srt want)
          (sp "%d variants; missing [%s]; not in the test [%s]" (List.length H.variants) (String.concat " " missing)
             (String.concat " " extra))
      in
      let* () =
        req
          (List.map fst Variant_policy.excluded = [ "comb_ref" ])
          (sp "excluded [%s], want [comb_ref]" (String.concat " " (List.map fst Variant_policy.excluded)))
      in
      let d = Variant_policy.defects H.variants in
      req
        (List.length d = 23 && (not (List.mem "comb_ref" d)) && List.mem "rdboot_no_chain_empty" d
         && List.mem "op_early" d && not (List.mem "good" d))
        (sp "%d defect variants" (List.length d)));

  (* ---------------------------------------------------------------- runs *)
  test "run-ref-self-same" (fun () ->
      let s = Stims.get "d-a14" 1 in
      let r = H.run ~side:H.Ref_side s in
      let ops = Array.fold_left ( + ) 0 r.H.cover.H.op_types in
      req
        (r.H.outcome = H.Same && r.H.compared = Array.length s.H.pins && r.H.cycles = Array.length s.H.pins && ops > 5
         && r.H.expect_ok && r.H.first = None)
        (sp "outcome %s compared %d of %d ops %d" (H.string_of_outcome r.H.outcome) r.H.compared (Array.length s.H.pins) ops));

  test "run-plants-ref-side" (fun () ->
      let s = Stims.get "d-a14" 1 in
      let ops, locs = ref_action_cycles s in
      let one plant want_cycle want_field =
        match H.parse_plant plant with
        | Error e -> Error e
        | Ok p ->
          let r = H.run ~side:H.Ref_side ~plant:p s in
          req
            (r.H.outcome = H.Diff && r.H.first = Some want_cycle && r.H.first_fields = [ want_field ])
            (sp "%s: outcome %s first %s fields %s (want %d %s)" plant (H.string_of_outcome r.H.outcome)
               (match r.H.first with Some c -> string_of_int c | None -> "-")
               (String.concat "," r.H.first_fields) want_cycle want_field)
      in
      let* op2 = match ops with _ :: _ :: c :: _ -> Ok c | _ -> Error "fewer than 3 OPs" in
      let* loc0 = match locs with c :: _ -> Ok c | [] -> Error "no local action" in
      all
        [ one "miso@1500" 1500 "miso"; one "op@op2" op2 "op"; one "local@local0" loc0 "local";
          one "hif_crc@2000" 2000 "hif_crc"; one "rec_cfg1@37" 37 "rec_cfg1" ]);

  (* added 2026-11-21 after run r2, before their implementation: the two checks of README section 2 that are not
     observation fields (rdb_read, reccfg_payload) shown red through plants on --rtl ref *)
  test "run-plant-rdb-read" (fun () ->
      let s = Stims.get "d-a14" 1 in
      let* p = H.parse_plant "rdb_read@1500" in
      let r = H.run ~side:H.Ref_side ~plant:p s in
      req
        (r.H.outcome = H.Diff && r.H.first = Some 1500 && r.H.first_fields = [ "rdb_read" ])
        (sp "rdb_read@1500: outcome %s first %s fields %s" (H.string_of_outcome r.H.outcome)
           (match r.H.first with Some c -> string_of_int c | None -> "-") (String.concat "," r.H.first_fields)));

  test "run-plant-reccfg-payload" (fun () ->
      let s = Stims.get "d-rec" 1 in
      (* the first cycle in which the reference writes REC_CFG (a Reccfg local action) *)
      let chip = Hif_ref.Chip.create { T.default_build with T.init_rtl = true; design_id = H.default_design_id } in
      let first = ref None in
      Array.iteri
        (fun c (p : SP.pin) ->
           if !first = None then begin
             let o =
               Hif_ref.Chip.step chip
                 { T.rst_sync = s.H.rst.(c); pad_sck = p.SP.sck; pad_cs_n = p.SP.cs_n; pad_mosi = p.SP.mosi;
                   status = H.status_of s.H.env.(c) ~rec_mem:(fun a -> s.H.rec_mem.(a)) }
             in
             match o.T.local with Some (T.Reccfg _) -> first := Some c | _ -> ()
           end)
        s.H.pins;
      let* c = match !first with Some c -> Ok c | None -> Error "d-rec has no RECCFG" in
      let* p = H.parse_plant (sp "reccfg_payload@%d" c) in
      let r = H.run ~side:H.Ref_side ~plant:p s in
      req
        (r.H.outcome = H.Diff && r.H.first = Some (c + 1) && r.H.first_fields = [ "reccfg_payload" ])
        (sp "reccfg_payload@%d: outcome %s first %s fields %s (want %d)" c (H.string_of_outcome r.H.outcome)
           (match r.H.first with Some c -> string_of_int c | None -> "-") (String.concat "," r.H.first_fields) (c + 1)));

  test "run-variant-op-registered-red" (fun () ->
      let r = H.run ~side:(H.Rtl "op_registered") (Stims.get "d-a14" 1) in
      req (r.H.outcome = H.Diff && List.mem "op" r.H.first_fields)
        (sp "op_registered: outcome %s fields %s" (H.string_of_outcome r.H.outcome) (String.concat "," r.H.first_fields)));

  test "run-expect-unmet-invalid" (fun () ->
      let s = Stims.get "d-a14" 1 in
      let r = H.run ~side:H.Ref_side { s with H.expect = s.H.expect @ [ H.Min_op (7, 1) ] } in
      req ((match r.H.outcome with H.Invalid _ -> true | _ -> false) && r.H.compared > 0 && not r.H.expect_ok)
        (sp "outcome %s compared %d" (H.string_of_outcome r.H.outcome) r.H.compared));

  test "run-invalid-stream" (fun () ->
      match break_tcss (Stims.get "d-a14" 1) with
      | None -> Error "could not cut"
      | Some b ->
        let r = H.run ~side:H.Ref_side b in
        req ((match r.H.outcome with H.Invalid _ -> true | _ -> false) && r.H.compared = 0)
          (sp "outcome %s compared %d" (H.string_of_outcome r.H.outcome) r.H.compared));

  (* ---------------------------------------------------------------- gap stimuli (README 4.1 and 6; added
     2026-11-21 after role 丁's mutant runs, before the stimuli: red on stub/stims-before-gaps.ml) *)
  test "gap-sets" (fun () ->
      let id = H.default_design_id in
      let comp = id lxor 0xFFFFFFFF in
      let* m = match List.assoc_opt "mutant" Stims.sets with Some m -> Ok m | None -> Error "no set mutant" in
      let* a = match List.assoc_opt "all" Stims.sets with Some m -> Ok m | None -> Error "no set all" in
      let want =
        List.map (fun d -> (d, id)) Stims.directed
        @ [ ("d-rword", id); ("d-reccfg-hi", id); ("d-read", comp); ("d-o7", comp); ("r-1", id); ("r-2", id); ("r-3", id) ]
      in
      let miss = List.filter (fun x -> not (List.mem x m)) want in
      let* () =
        req (miss = [] && List.length Stims.directed = 10)
          (sp "set mutant lacks %s" (String.concat " " (List.map (fun (n, i) -> sp "%s@0x%08X" n i) miss)))
      in
      req (List.mem ("d-rword", id) a && List.mem ("d-reccfg-hi", id) a) "set all lacks d-rword or d-reccfg-hi");

  test "gap-rword-churn" (fun () ->
      let s = Stims.get "d-rword" 1 in
      let n = Array.length s.H.pins in
      let low c = not s.H.pins.(c).SP.cs_n in
      let frames = ref 0 and nbad = ref 0 and first_bad = ref "" and maxper = ref 0 and lastrise = ref (-1) in
      let bad m = incr nbad; if !first_bad = "" then first_bad := m in
      let hi x = (x lsr 8) land 255 and lo x = x land 255 in
      for c = 1 to n - 1 do
        if low c && not (low (c - 1)) then begin incr frames; lastrise := -1 end;
        if low c && low (c - 1) then begin
          let e = s.H.env.(c) and p = s.H.env.(c - 1) in
          for w = 0 to 63 do
            if w <> 0x3A && w <> 0x3B
               && (hi e.H.rmap.(w) <> (hi p.H.rmap.(w) + 1) land 255 || lo e.H.rmap.(w) <> (lo p.H.rmap.(w) + 3) land 255)
            then bad (sp "cycle %d: rmap 0x%02X 0x%04X after 0x%04X" c w e.H.rmap.(w) p.H.rmap.(w))
          done;
          if e.H.rec_ovf = p.H.rec_ovf || e.H.chain_empty = p.H.chain_empty then bad (sp "cycle %d: OVF or CHAIN_EMPTY held" c);
          if e.H.rec_wcnt <> (p.H.rec_wcnt + 1) mod 513 then bad (sp "cycle %d: REC_WCNT %d after %d" c e.H.rec_wcnt p.H.rec_wcnt);
          if e.H.rec_state <> p.H.rec_state || e.H.rec_state = 3 then bad (sp "cycle %d: STATE %d after %d" c e.H.rec_state p.H.rec_state);
          if s.H.pins.(c).SP.sck && not s.H.pins.(c - 1).SP.sck then begin
            if !lastrise >= 0 then maxper := max !maxper (c - !lastrise);
            lastrise := c
          end
        end
      done;
      let* () = req (!frames >= 100) (sp "%d frames (want >= 100)" !frames) in
      let* () = req (!maxper > 0 && !maxper <= 24) (sp "longest SCK period %d (want 1..24)" !maxper) in
      req (!nbad = 0) (sp "%d bad cycles, first: %s" !nbad !first_bad));

  test "gap-reccfg-hi-ref" (fun () ->
      let s = Stims.get "d-reccfg-hi" 1 in
      let chip = Hif_ref.Chip.create { T.default_build with T.init_rtl = true; design_id = H.default_design_id } in
      let nall = ref 0 and nhi = ref 0 in
      Array.iteri
        (fun c (p : SP.pin) ->
           let o =
             Hif_ref.Chip.step chip
               { T.rst_sync = s.H.rst.(c); pad_sck = p.SP.sck; pad_cs_n = p.SP.cs_n; pad_mosi = p.SP.mosi;
                 status = H.status_of s.H.env.(c) ~rec_mem:(fun a -> s.H.rec_mem.(a)) }
           in
           match o.T.local with
           | Some (T.Reccfg (_, r1)) -> incr nall; if r1 land 0x100 <> 0 then incr nhi
           | _ -> ())
        s.H.pins;
      let* () = req (!nhi >= 13 && !nall >= 14) (sp "reference RECCFG writes %d, with r1 bit 8 = 1: %d (want >= 14, >= 13)" !nall !nhi) in
      let r = H.run ~side:H.Ref_side s in
      req (r.H.outcome = H.Same && r.H.expect_ok && r.H.compared = Array.length s.H.pins)
        (sp "--rtl ref: outcome %s expect_ok %b compared %d" (H.string_of_outcome r.H.outcome) r.H.expect_ok r.H.compared));

  (* ---------------------------------------------------------------- S82 window stimulus (README 4.2 and 6; added
     2026-12-11 by W7-R2M before the stimulus and before the reference change: red on the stimulus module before
     it and, with the stimulus, on tools/hif-ref before S82). Design v1 §13 S82 L735; isa A.6.14 L10555-10557: RDBOOT
     accepted only with REC_STAT.STATE = 3 and CHAIN_EMPTY = 1, both taken in the cycle byte 0 completes (A.3.3
     L10200). Classified on the reference side by the status of that cycle; the ACK is MISO byte 1. *)
  test "s82-rdboot-window" (fun () ->
      let* s = try Ok (Stims.get "d-rdboot-ce" 1) with Not_found -> Error "no stimulus d-rdboot-ce" in
      let* () = match H.check_stream s with Ok () -> Ok () | Error e -> Error ("stream invalid: " ^ e) in
      let n = Array.length s.H.pins in
      let chip = Hif_ref.Chip.create { T.default_build with T.init_rtl = true; design_id = H.default_design_id } in
      let win_ref = ref 0 and win_acc = ref 0 and ok_acc = ref 0 and ok_ref = ref 0 and oth_ref = ref 0
      and oth_ref_ce = ref 0 and oth_acc = ref 0 and edge_acc = ref 0 and edge_ref = ref 0 and busy_win = ref 0 in
      let first_bad = ref "" in
      let bad m = if !first_bad = "" then first_bad := m in
      Array.iteri
        (fun c (p : SP.pin) ->
           let e = s.H.env.(c) in
           ignore
             (Hif_ref.Chip.step chip
                { T.rst_sync = s.H.rst.(c); pad_sck = p.SP.sck; pad_cs_n = p.SP.cs_n; pad_mosi = p.SP.mosi;
                  status = H.status_of e ~rec_mem:(fun a -> s.H.rec_mem.(a)) });
           List.iter
             (function
               | Hif_ref.Chip.Byte_done { pos = 0; mosi = 0x03; miso_next; _ } ->
                 let acc = miso_next = 0xFC in
                 if (not acc) && miso_next <> 0x00 then bad (sp "cycle %d: RDBOOT ACK 0x%02X" c miso_next);
                 if e.H.rec_state = 3 && not e.H.chain_empty then begin
                   if acc then (incr win_acc; bad (sp "cycle %d: accepted with STATE 3, CHAIN_EMPTY 0" c)) else incr win_ref;
                   if e.H.busy && not acc then incr busy_win;
                   if c + 1 < n && s.H.env.(c + 1).H.chain_empty && not acc then incr edge_ref
                 end
                 else if e.H.rec_state = 3 then begin
                   if acc then incr ok_acc else (incr ok_ref; bad (sp "cycle %d: refused with STATE 3, CHAIN_EMPTY 1" c));
                   if c > 0 && (not s.H.env.(c - 1).H.chain_empty) && acc then incr edge_acc
                 end
                 else if acc then (incr oth_acc; bad (sp "cycle %d: accepted with STATE %d" c e.H.rec_state))
                 else (incr oth_ref; if e.H.chain_empty then incr oth_ref_ce)
               | _ -> ())
             (Hif_ref.Chip.events chip))
        s.H.pins;
      let counts =
        sp "window refused %d accepted %d; STATE 3 + CHAIN_EMPTY 1 accepted %d refused %d; STATE 0-2 refused %d (CHAIN_EMPTY 1: %d) accepted %d; edges: accepted with CHAIN_EMPTY rising in the byte-0 cycle %d, refused with it rising one cycle later %d; window in BUSY %d"
          !win_ref !win_acc !ok_acc !ok_ref !oth_ref !oth_ref_ce !oth_acc !edge_acc !edge_ref !busy_win
      in
      let* () = req (!first_bad = "") (sp "%s (%s)" !first_bad counts) in
      let* () =
        req (!win_ref >= 15 && !ok_acc >= 8 && !oth_ref >= 6 && !oth_ref_ce >= 3 && !edge_acc >= 1 && !edge_ref >= 1 && !busy_win >= 1)
          (sp "coverage short: %s (want window refused >= 15, accepted >= 8, STATE 0-2 refused >= 6 with >= 3 at CHAIN_EMPTY 1, both edges, BUSY >= 1)" counts)
      in
      let r = H.run ~side:H.Ref_side s in
      req (r.H.outcome = H.Same && r.H.expect_ok && r.H.compared = n)
        (sp "--rtl ref: outcome %s expect_ok %b compared %d" (H.string_of_outcome r.H.outcome) r.H.expect_ok r.H.compared));

  Printf.printf "HIFDIFF-TESTS SUMMARY pass=%d fail=%d\n%!" !npass !nfail;
  exit (if !nfail = 0 then 0 else 1)
