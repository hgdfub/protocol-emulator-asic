(* Unit tests of the lockstep harness (W4-C; tools/lockstep/README.md sections H.2-H.8, MAPPING.md). Written
   before the implementation, from the contract. One line "OK <name>" or "WRONG <name>: <detail>" per test (an
   exception inside a test is WRONG), then "UNIT SUMMARY ok=N wrong=M"; exit 0 iff M = 0, else 1.
   usage (from the root of a tree holding tools/lockstep and tools/modelrun/test/fixtures):
     test_lockstep.exe [SCRATCH_DIR]            (default: the system temp dir) *)
open Modelrun_model
module M = Model
module L = Lockstep
module St = L.Stim
module B = L.Conv.Builder

let ok_n = ref 0
let wrong_n = ref 0
let sp = Printf.sprintf

(* LOCKSTEP_UNIT_ONLY=name,name,...: run only these tests (the mutant runners of docs/plans/w4-c-scope; W4-C scope step) *)
let only = match Sys.getenv_opt "LOCKSTEP_UNIT_ONLY" with Some s when s <> "" -> Some (String.split_on_char ',' s) | _ -> None

let test name f =
  if (match only with Some l -> not (List.mem name l) | None -> false) then ()
  else
  match f () with
  | Ok () -> incr ok_n; print_endline ("OK " ^ name)
  | Error d -> incr wrong_n; print_endline (sp "WRONG %s: %s" name d)
  | exception e -> incr wrong_n; print_endline (sp "WRONG %s: exception %s" name (Printexc.to_string e))

let ( &&& ) a b = match a with Ok () -> b () | e -> e
let req c fmt = Printf.ksprintf (fun m -> if c then Ok () else Error m) fmt
let all l = List.fold_left (fun acc x -> acc &&& fun () -> x) (Ok ()) l
let contains s sub =
  let n = String.length s and k = String.length sub in
  let rec go i = i + k <= n && (String.sub s i k = sub || go (i + 1)) in
  go 0

let scratch = if Array.length Sys.argv > 1 then Sys.argv.(1) else Filename.get_temp_dir_name ()
let fixtures = "tools/modelrun/test/fixtures"
let fx f = Filename.concat fixtures f
let read_file p = In_channel.with_open_bin p In_channel.input_all
let write_file p s = Out_channel.with_open_bin p (fun oc -> Out_channel.output_string oc s)

(* ------------------------------------------------------------------ the stimulus format *)

let w4w5 = { M.fifo_depth = 8; init_rtl = true; follow_rtl = false; shd_present = 1; latch_present = true; pkt_hw = 7; rec_depth_log2 = 9 }

let header ?(build = "fifo_depth=8 pkt_hw=0b111 latch_present=1 shd_present=0b001 init_rtl=1 follow_rtl=0 rec_depth_log2=9") n =
  sp "lockstep stimulus 1\n# a comment\nsource unit test\nperiod 20\nbuild %s\nrows %d\n" build n

(* L 1 1 then 0 rows *)
let good_rows = [ "0 L 0000 -"; "1 1 0000 -"; "2 1 0000 -"; "3 0 0000 -"; "4 0 0000 -"; "5 0 1FFF 1.305.0001"; "6 0 0010 -" ]
let text ?build rows = header ?build (List.length rows) ^ String.concat "\n" rows ^ "\n"

let stim_tests () =
  test "stim.w4w5_build" (fun () ->
      req (St.w4w5_build = w4w5) "w4w5_build is not the 定3 build"
      &&& fun () ->
      let s = M.create ~build:St.w4w5_build () in
      req (M.param s = 0x2988 && M.param2 s = 0x29) "PARAM 0x%X PARAM2 0x%X, want 0x2988 0x29" (M.param s) (M.param2 s));
  test "stim.build_to_string" (fun () ->
      let s = St.build_to_string w4w5 in
      req (s = "fifo_depth=8 pkt_hw=0b111 latch_present=1 shd_present=0b001 init_rtl=1 follow_rtl=0 rec_depth_log2=9") "%S" s);
  test "stim.parse_good" (fun () ->
      let t = St.of_string (text good_rows) in
      all
        [ req (Array.length t.St.rows = 7) "rows %d" (Array.length t.St.rows);
          req (t.St.period = 20) "period";
          req (t.St.build = w4w5) "build";
          req (t.St.sources = [ "unit test" ]) "sources";
          req (t.St.rows.(0).St.rst = St.Low && t.St.rows.(1).St.rst = St.Sync && t.St.rows.(3).St.rst = St.Run) "R column";
          req (t.St.rows.(5).St.v = 0x1FFF) "V";
          req (t.St.rows.(5).St.op = Some { M.typ = 1; addr = 0x305; data = 1 }) "OP";
          req (t.St.rows.(4).St.op = None) "no OP" ]);
  test "stim.roundtrip" (fun () ->
      let t = St.of_string (text good_rows) in
      let t2 = St.of_string (St.to_string t) in
      req (t = t2) "to_string/of_string differ"
      &&& fun () ->
      let s = St.to_string t in
      req (contains s "\n5 0 1FFF 1.305.0001\n" && String.sub s 0 20 = "lockstep stimulus 1\n") "text form: %S" s);
  test "stim.build_any_order" (fun () ->
      let t = St.of_string (text ~build:"rec_depth_log2=9 follow_rtl=0 init_rtl=1 shd_present=1 latch_present=1 pkt_hw=7 fifo_depth=8" good_rows) in
      req (t.St.build = w4w5) "build in another order");
  test "stim.edit_build" (fun () ->
      let b = St.edit_build w4w5 "fifo_depth=6,follow_rtl=1" in
      req (b = { w4w5 with M.fifo_depth = 6; follow_rtl = true }) "edit_build");
  test "stim.truncated_block_at_end" (fun () ->
      let t = St.of_string (text [ "0 L 0000 -"; "1 1 0000 -"; "2 1 0000 -"; "3 0 0000 -"; "4 0 0000 -"; "5 0 0000 -"; "6 L 0000 -"; "7 1 0000 -" ]) in
      req (Array.length t.St.rows = 8) "rows");
  test "stim.first_of_block" (fun () ->
      let rows = [ "0 L 0000 -"; "1 L 0000 -"; "2 1 0000 -"; "3 1 0000 -"; "4 0 0000 -"; "5 0 0000 -"; "6 0 0003 -"; "7 L 0000 -"; "8 1 0000 -"; "9 1 0000 -"; "10 0 0000 -" ] in
      let t = St.of_string (text rows) in
      let firsts = List.filter (St.first_of_block t) (List.init 11 Fun.id) in
      req (firsts = [ 0; 7 ]) "firsts %s" (String.concat "," (List.map string_of_int firsts)));
  (* every bad text must raise Bad naming the line *)
  let bad name txt line =
    test ("stim.reject." ^ name) (fun () ->
        match St.of_string txt with
        | _ -> Error "accepted"
        | exception St.Bad m -> req (contains m (sp "line %d" line)) "message %S does not name line %d" m line)
  in
  let r = good_rows in
  let set k s l = List.mapi (fun i x -> if i = k then s else x) l in
  bad "header" ("lockstep stimulus 2\n" ^ String.concat "\n" (List.tl (String.split_on_char '\n' (text r)))) 1;
  bad "period" (String.concat "\n" (List.map (fun l -> if l = "period 20" then "period 30" else l) (String.split_on_char '\n' (text r)))) 4;
  bad "build_missing_key" (text ~build:"fifo_depth=8 pkt_hw=7 latch_present=1 shd_present=1 init_rtl=1 follow_rtl=0" r) 5;
  bad "build_dup_key" (text ~build:"fifo_depth=8 fifo_depth=8 pkt_hw=7 latch_present=1 shd_present=1 init_rtl=1 follow_rtl=0 rec_depth_log2=9" r) 5;
  bad "build_bad_value" (text ~build:"fifo_depth=7 pkt_hw=7 latch_present=1 shd_present=1 init_rtl=1 follow_rtl=0 rec_depth_log2=9" r) 5;
  bad "build_latch0_shd1" (text ~build:"fifo_depth=8 pkt_hw=7 latch_present=0 shd_present=1 init_rtl=1 follow_rtl=0 rec_depth_log2=9" r) 5;
  bad "rows_count" (header 8 ^ String.concat "\n" r ^ "\n") 6;
  bad "k_order" (text (set 4 "5 0 0000 -" r)) 11;
  bad "r_value" (text (set 4 "4 X 0000 -" r)) 11;
  bad "v_digits" (text (set 4 "4 0 00000 -" r)) 11;
  bad "v_range" (text (set 4 "4 0 2000 -" r)) 11;
  bad "op_type" (text (set 4 "4 0 0000 8.000.0000" r)) 11;
  bad "op_addr" (text (set 4 "4 0 0000 1.400.0000" r)) 11;
  bad "op_digits" (text (set 4 "4 0 0000 1.05.0001" r)) 11;
  bad "s2_row0_run" (text (set 0 "0 0 0000 -" r)) 7;
  bad "s3_one_sync" (text (set 2 "2 0 0000 -" r)) 9;
  bad "s3_sync_after_run" (text (r @ [ "7 1 0000 -" ])) 14;
  bad "s3_low_after_sync" (text (set 2 "2 L 0000 -" r)) 9;
  bad "s3_three_sync" (text (set 3 "3 1 0000 -" r)) 10;
  bad "s4_v_in_reset" (text (set 1 "1 1 0001 -" r)) 8;
  bad "s4_v_in_R" (text (set 3 "3 0 0001 -" r)) 10;
  bad "s4_v_in_R1" (text (set 4 "4 0 0100 -" r)) 11;
  bad "s5_op_in_reset" (text (set 2 "2 1 0000 1.305.0001" r)) 9

(* ------------------------------------------------------------------ the fixed export list *)

let fresh build = let s = M.create ~build () in ignore (M.step s ~rst:true ()); s

let names_tests () =
  test "names.counts" (fun () ->
      req (List.length L.Names.chip = 40 && List.length L.Names.core_local = 102 && List.length L.Names.fixed = 346)
        "chip %d core %d fixed %d" (List.length L.Names.chip) (List.length L.Names.core_local) (List.length L.Names.fixed));
  List.iter
    (fun (tag, build) ->
       test ("names.model_export_is_fixed." ^ tag) (fun () ->
           let s = fresh build in
           let ex = M.export s in
           let names = List.filter (fun n -> not (L.Names.fifo_entry n)) (List.map fst ex) in
           req (names = L.Names.fixed) "the model's export names differ from the fixed list"
           &&& fun () -> req (L.Names.check_export ex = []) "check_export: %s" (String.concat "; " (L.Names.check_export ex))))
    [ ("w4w5", w4w5); ("default", M.default_build); ("shd0_latch0", { w4w5 with M.shd_present = 0; latch_present = false }) ];
  test "names.fifo_entries" (fun () ->
      let s = fresh w4w5 in
      for _ = 1 to 256 do ignore (M.step s ()) done;
      List.iter (fun w -> ignore (M.step s ~op:{ M.typ = 3; addr = 0x000; data = w } ())) [ 0x1111; 0x2222 ];
      let ex = M.export s in
      req (List.mem_assoc "core0.TXF.1" ex && L.Names.fifo_entry "core0.TXF.1" && not (L.Names.fifo_entry "core0.TXF.COUNT")) "entries"
      &&& fun () -> req (L.Names.check_export ex = []) "check_export: %s" (String.concat "; " (L.Names.check_export ex)));
  let base = M.export (fresh w4w5) in
  let probs name ex sub = test ("names.problem." ^ name) (fun () ->
      let p = L.Names.check_export ex in
      req (List.exists (fun x -> contains x sub) p) "problems [%s] do not mention %S" (String.concat "; " p) sub) in
  probs "missing" (List.remove_assoc "core1.SHD.0.K" base) "core1.SHD.0.K";
  probs "extra" (base @ [ ("core0.BOGUS", M.V 0) ]) "core0.BOGUS";
  probs "duplicate" (base @ [ ("EVT", M.V 0) ]) "EVT";
  probs "entry_beyond_count" (base @ [ ("core0.TXF.0", M.V 1) ]) "core0.TXF.0";
  let with_count = List.map (fun (n, f) -> if n = "core0.TXF.COUNT" then (n, M.V 2) else (n, f)) base in
  probs "entry_missing" (with_count @ [ ("core0.TXF.0", M.V 1) ]) "core0.TXF.1"

(* ------------------------------------------------------------------ the mapping *)

let mapping_tests () =
  test "mapping.matches_MAPPING.md" (fun () ->
      let md = read_file "tools/lockstep/MAPPING.md" in
      let lines = String.split_on_char '\n' md in
      let rec after_begin = function [] -> [] | l :: r -> if l = "<!-- mapping-table begin -->" then r else after_begin r in
      let body = after_begin lines in
      let rec until_end = function [] -> [] | l :: r -> if l = "<!-- mapping-table end -->" then [] else l :: until_end r in
      let table = List.filter (fun l -> l <> "```" && l <> "" && l.[0] <> '#') (until_end body) in
      let mine = List.filter (fun l -> l <> "" && l.[0] <> '#') (String.split_on_char '\n' (L.Mapping.to_string L.Mapping.default)) in
      let norm l = String.concat " " (List.filter (( <> ) "") (String.split_on_char ' ' l)) in
      let a = List.map norm table and b = List.map norm mine in
      if a = b then Ok ()
      else
        let rec first i = function
          | x :: xs, y :: ys -> if x = y then first (i + 1) (xs, ys) else sp "row %d: MAPPING.md %S, built-in %S" i x y
          | x :: _, [] -> sp "row %d: MAPPING.md %S, built-in ends" i x
          | [], y :: _ -> sp "row %d: MAPPING.md ends, built-in %S" i y
          | [], [] -> "?"
        in
        Error (first 0 (a, b)));
  (* 2026-11-21, W4-D V2 core bench round 2 (MAPPING.md introduction; hw/README.md 15.11.1; written before the code
     change): W4-E E1 built ACC in the ACC form, register core<n>_acc (25 bits, two's complement) *)
  test "mapping.acc_rows_signed" (fun () ->
      all
        (List.map
           (fun n ->
              let item = sp "core%d.ACC" n in
              match L.Mapping.find L.Mapping.default item with
              | Some (L.Mapping.Signed x) when x = sp "core%d_acc" n -> Ok ()
              | Some s -> Error (sp "%s is %s, want signed core%d_acc" item (L.Mapping.src_to_string s) n)
              | None -> Error (sp "%s has no row" item))
           [ 0; 1; 2 ]));
  test "mapping.roundtrip" (fun () ->
      req (L.Mapping.of_string (L.Mapping.to_string L.Mapping.default) = L.Mapping.default) "text form does not read back");
  test "mapping.every_item_once" (fun () ->
      let items = L.Mapping.pre_items @ L.Mapping.post_items in
      let rows = List.map fst L.Mapping.default.L.Mapping.rows in
      all
        [ req (List.length L.Mapping.pre_items = 3 + 3 + 15 + 21) "pre items %d" (List.length L.Mapping.pre_items);
          req (List.length L.Mapping.post_items = 346 + 6) "post items %d" (List.length L.Mapping.post_items);
          req (List.sort compare rows = List.sort compare items) "rows are not exactly the items" ]);
  (* W6-C1 (W定2, ruling W6-15): 59 -> 47, the 12 core0.SHD rows are node rows (MAPPING.md 4 item 1); measured in J1,
     docs/plans/w6-c1/raw/j1-20261201064614.txt NEW-T "47 const0 rows, want 59" *)
  test "mapping.const0_rows_are_the_closed_list" (fun () ->
      let c0 = List.filter (fun (_, s) -> s = L.Mapping.Const0) L.Mapping.default.L.Mapping.rows in
      all
        [ (* 47 -> 44 after W6-C4 (core0.LEARN.* bound to core0_learn_*; J0 NEW-T, docs/plans/w6-c4/bm-runs.txt) *)
          req (List.length c0 = 44) "%d const0 rows, want 44" (List.length c0);
          req (List.for_all (fun (n, _) -> L.Mapping.const0_allowed w4w5 n) c0) "a const0 row outside the closed list" ]);
  test "mapping.const0_allowed" (fun () ->
      let a = L.Mapping.const0_allowed in
      let nolatch = { w4w5 with M.shd_present = 0; latch_present = false } in
      let noinit = { w4w5 with M.init_rtl = false } in
      all
        (* list 1 after W6-C1 (W定2): SHD only on a core without a shadow unit (core0 has one: SHD_PRESENT 0b001);
           LEARN of every core until W6-B2; measured in J1 NEW-T "list 1" *)
        [ req ((not (a w4w5 "core0.SHD.2.A")) && a w4w5 "core1.SHD.2.A" && a nolatch "core0.SHD.2.A" && (not (a w4w5 "core0.LEARN.REQ"))
               && a w4w5 "core2.LEARN.REQ") "list 1";
          (* W6-C4: core0.LEARN is no longer on list 1 (core0 has a shadow unit; J0 NEW-T) *)
          req (a w4w5 "core1.INIT_HOLD.TR0" && not (a w4w5 "core0.INIT_HOLD") && a noinit "core0.INIT_HOLD.P") "list 2";
          req ((not (a w4w5 "LATCH.KIND")) && a nolatch "LATCH.KIND" && a nolatch "DIVCNT" && a nolatch "TP1") "list 3";
          req (a w4w5 "core2.CFG.0x19" && (not (a w4w5 "core0.CFG.0x18")) && a nolatch "core0.CFG.0x18") "list 4";
          req ((not (a w4w5 "core0.X")) && not (a nolatch "core1.CFG.0x15")) "others" ]);
  let bad name txt = test ("mapping.reject." ^ name) (fun () ->
      match L.Mapping.of_string txt with _ -> Error "accepted" | exception Failure m -> req (contains m "line") "message %S" m) in
  bad "kind" "core0.X wire core0_x\n";
  bad "cpl_no_init" "LISTEN_EN cpl chip_listen_en_cpl\n";
  bad "internal_short_reason" "internal foo too short\n";
  test "mapping.swap_drop" (fun () ->
      let m = L.Mapping.swap L.Mapping.default "core0.X" "core0.Y" in
      let m2 = L.Mapping.drop L.Mapping.default "core0.T" in
      all
        [ req (L.Mapping.find m "core0.X" = Some (L.Mapping.Node "core0_y")) "swap";
          req (L.Mapping.find m2 "core0.T" = None) "drop" ])

(* ------------------------------------------------------------------ rule helpers *)

let compare_tests () =
  test "compare.sext" (fun () ->
      all
        [ req (L.Compare.sext ~width:9 0x1FF = -1) "9-bit 0x1FF";
          req (L.Compare.sext ~width:9 0xFF = 255) "9-bit 0xFF";
          req (L.Compare.sext ~width:25 0x1000000 = -16777216) "25-bit 0x1000000" ]);
  let ex per_lo per_hi acc = [ ("core1.CFG.0x02", M.V per_lo); ("core1.CFG.0x03", M.V per_hi); ("core1.ACC", M.V acc) ] in
  test "compare.expected_r" (fun () ->
      all
        [ req (L.Compare.nco_per (ex 0x0180 0 0) ~core:1 = Some 0x180) "per";
          req (L.Compare.expected_r (ex 0x0180 0 0x40) ~core:1 = Some 0x140) "R = 0x180 - 0x40";
          req (L.Compare.expected_r (ex 0x0080 0 (-5)) ~core:1 = Some 0x105) "clamped p = 0x100, ACC -5";
          req (L.Compare.expected_r (ex 0x3456 0xFF12 0) ~core:1 = Some 0x123456) "NCO_PER_H [7:0] only" ]);
  test "compare.model_logical" (fun () ->
      all
        [ req (L.Compare.model_logical "LATCH.ERR" 0x1FF = -1) "LATCH.ERR";
          req (L.Compare.model_logical "core0.ACC" (-5) = -5) "ACC";
          req (L.Compare.model_logical "core0.X" 0xFFFF = 0xFFFF) "X" ]);
  let base = M.export (fresh w4w5) in
  let set l kvs = List.map (fun (n, f) -> match List.assoc_opt n kvs with Some v -> (n, M.V v) | None -> (n, f)) l in
  test "compare.d3" (fun () ->
      let d l = L.Compare.d3_violation l <> None in
      all
        [ req (not (d base)) "reset state";
          req (not (d (set base [ ("core0.MODE", 1); ("core0.CFG.0x18", 0x10) ]))) "SHADOW with LEARN only";
          (* W6-C1 (W定2, README H.5 rule 14): SHADOW with CHECK is compared; with LEARN too it stays INVALID until
             W6-B2. Measured in J1 NEW-T "SHADOW and CHECK" *)
          req (not (d (set base [ ("core0.MODE", 1); ("core0.CFG.0x18", 0x01) ]))) "SHADOW and CHECK";
          (* W6-C4 (W定2 after W6-B2): SHADOW with LEARN and CHECK is compared too (J0 NEW-T) *)
          req (not (d (set base [ ("core0.MODE", 1); ("core0.CFG.0x18", 0x11) ]))) "SHADOW, LEARN and CHECK";
          req (not (d (set base [ ("core0.MODE", 0); ("core0.CFG.0x18", 0x0F) ]))) "DRIVE and CHECK";
          req (d (set base [ ("core2.SHD.3.A", 1) ])) "SHD not 0";
          req (d (set base [ ("core1.LEARN.REQ", 1) ])) "LEARN not 0" ]);
  test "compare.x" (fun () ->
      let x l n f = List.map (fun (m, g) -> if m = n then (m, f) else (m, g)) l in
      let p l w = L.Compare.x_problems l ~window:w in
      let base = set base [ ("core0.DOUT", 5); ("core1.DOUT", 5); ("core2.DOUT", 5) ] in
      all
        [ req (p base [| false; false; false |] = []) "all values";
          req (p (x base "core0.X" M.X) [| true; true; true |] <> []) "X in core0.X";
          req (p (x base "EVT" M.NM) [| true; true; true |] <> []) "NM in EVT";
          req (p (x base "core1.DOUT" M.X) [| false; true; false |] = []) "DOUT X in its window";
          req (p (x base "core1.DOUT" M.X) [| true; false; true |] <> []) "DOUT X outside its window" ])

(* ------------------------------------------------------------------ converters *)

let conv_tests () =
  test "conv.modelrun.drive20" (fun () ->
      let t = L.Conv.of_modelrun (fx "drive20.txt") in
      let r = t.St.rows in
      all
        [ req (Array.length r = 3 + 280) "rows %d" (Array.length r);
          req (r.(0).St.rst = St.Low && r.(1).St.rst = St.Sync && r.(2).St.rst = St.Sync && r.(3).St.rst = St.Run) "prefix L 1 1";
          req (r.(3).St.v = 0 && r.(4).St.v = 0) "V(0) = V(1) = 0";
          req (r.(3 + 256).St.op = Some { M.typ = 0; addr = 0; data = 0xCA11 }) "WPROG in row 259";
          req (r.(3 + 262).St.op = Some { M.typ = 2; addr = 1; data = 0 }) "START in row 265";
          req (t.St.build = w4w5 && t.St.period = 20) "build and period";
          req (List.exists (fun s -> contains s "drive20.txt") t.St.sources) "source line" ]);
  test "conv.modelrun.low" (fun () ->
      let t = L.Conv.of_modelrun ~low:3 (fx "drive20.txt") in
      req (Array.length t.St.rows = 5 + 280 && t.St.rows.(2).St.rst = St.Low && t.St.rows.(3).St.rst = St.Sync) "3 L rows");
  test "conv.modelrun.hosterr_converts" (fun () ->
      let t = L.Conv.of_modelrun (fx "hosterr.txt") in
      req (Array.length t.St.rows = 3 + 300) "rows %d" (Array.length t.St.rows));
  List.iter
    (fun f ->
       test ("conv.modelrun.v_equals_modelrun." ^ f) (fun () ->
           let t = L.Conv.of_modelrun ~build:M.default_build (fx f) in
           let v = L.Conv.modelrun_v (fx f) in
           let n = Array.length v in
           let bad = ref [] in
           for c = 2 to n - 1 do if t.St.rows.(c + 3).St.v <> v.(c) then bad := c :: !bad done;
           req (Array.length t.St.rows = n + 3 && !bad = []) "V differs in cycles %s" (String.concat "," (List.map string_of_int (List.rev !bad)))))
    [ "drive20.txt"; "drive25.txt"; "pulse20.txt"; "pulse25.txt"; "turnaround.txt"; "turnaround_mid.txt"; "opcycles.txt"; "export.txt"; "reject.txt" ];
  test "conv.modelrun.od_script" (fun () ->
      let t = L.Conv.of_modelrun "tools/ditto/scenarios/pin_open_drain.txt" in
      req (Array.length t.St.rows > 3) "converted");
  test "conv.ditto" (fun () ->
      let sc = Modelrun.parse_file (fx "drive20.txt") in
      let tr = Ditto.Drive.record ~gap:1 sc in
      let p = Filename.concat scratch "w4c-unit-drive20.trace" in
      Ditto.Trace.write p tr;
      let t = L.Conv.of_ditto p in
      let t2 = L.Conv.of_modelrun (fx "drive20.txt") in
      req (Array.map (fun r -> (r.St.rst, r.St.v, r.St.op)) t.St.rows = Array.map (fun r -> (r.St.rst, r.St.v, r.St.op)) t2.St.rows)
        "rows differ from the modelrun conversion"
      &&& fun () ->
      (* one Q changed: the Q check must refuse it, and --no-check-q accept it *)
      let rows = Array.copy tr.Ditto.Trace.rows in
      rows.(270) <- { (rows.(270)) with Ditto.Trace.q = rows.(270).Ditto.Trace.q lxor 1 };
      let p2 = Filename.concat scratch "w4c-unit-badq.trace" in
      Ditto.Trace.write p2 { tr with Ditto.Trace.rows };
      let refused = match L.Conv.of_ditto p2 with _ -> false | exception _ -> true in
      let accepted = match L.Conv.of_ditto ~check_q:false p2 with _ -> true | exception _ -> false in
      req (refused && accepted) "Q check: refused %b, accepted without check %b" refused accepted
      &&& fun () ->
      let rows = Array.copy tr.Ditto.Trace.rows in
      rows.(1) <- { (rows.(1)) with Ditto.Trace.v = 1 };
      let p3 = Filename.concat scratch "w4c-unit-v1.trace" in
      Ditto.Trace.write p3 { tr with Ditto.Trace.rows };
      req (match L.Conv.of_ditto ~check_q:false p3 with _ -> false | exception _ -> true) "V(1) <> 0 accepted");
  test "conv.builder" (fun () ->
      let b = B.create () in
      let c0 = B.counter b in
      B.reset b;
      let c1 = B.counter b in
      B.goto b 256;
      let c2 = B.counter b in
      B.cycle ~op:(B.wcfg 3 5 0) b;
      B.idle b 10;
      B.reset ~low:2 b;
      B.idle b 5;
      let t = B.to_stim b in
      all
        [ req (c0 = None && c1 = Some 0 && c2 = Some 256) "counter";
          req (Array.length t.St.rows = 3 + 256 + 1 + 10 + 4 + 5) "rows %d" (Array.length t.St.rows);
          req (St.first_of_block t 0 && St.first_of_block t 270 && t.St.rows.(271).St.rst = St.Low && t.St.rows.(272).St.rst = St.Sync)
            "mid-run block at row 270";
          req (t.St.rows.(259).St.op = Some { M.typ = 1; addr = 0x305; data = 0 }) "OP row" ]);
  test "conv.builder.ops" (fun () ->
      let po kind args = Modelrun.parse_op 1 kind args in
      all
        [ req (B.wprog 1 5 0xABCD = po "wprog" [ "1"; "5"; "0xABCD" ]) "wprog";
          req (B.wcfg 3 5 0 = po "wcfg" [ "3"; "5"; "0" ]) "wcfg";
          req (B.ctrl 0 6 = po "mode_shadow" [ "0" ]) "ctrl";
          req (B.push 1 0x12 = po "push" [ "1"; "0x12" ]) "push";
          req (B.pop 2 = po "pop" [ "2" ]) "pop";
          req (B.wevt ~set:5 ~clr:1 = po "wevt" [ "5"; "1" ]) "wevt";
          req (B.wreg 0 0 0x1234 = po "wreg" [ "0"; "0"; "0x1234" ]) "wreg";
          req (B.clear_latch = po "clear_latch" []) "clear_latch" ])

(* ------------------------------------------------------------------ in-process runs on the model-as-RTL side *)

let quiet = ref []

(* the default mapping with the ACC rows in the remaining-phase form acc_as_r core<n>_nco_r (README H.5 5), the
   default until 2026-11-21 (MAPPING.md introduction) *)
let acc_r_mapping =
  let d = L.Mapping.default in
  { d with
    L.Mapping.rows =
      List.map
        (fun (item, src) ->
           match String.split_on_char '.' item with
           | [ c; "ACC" ] when String.length c = 5 && String.sub c 0 4 = "core" -> (item, L.Mapping.Acc_as_r (c ^ "_nco_r"))
           | _ -> (item, src))
        d.L.Mapping.rows }

let run_model ?(faults = []) ?(hooks = []) ?(mapping = L.Mapping.default) (t : St.t) =
  let m' = L.Fault.apply_mapping faults mapping in
  let rtl = L.Model_rtl.create ~seed:1 ~build:(L.Fault.rtl_build faults t.St.build) ~mapping () in
  let rtl = L.Fault.wrap faults ~mapping:m' rtl in
  quiet := [];
  L.Run.run
    { L.Run.rtl; mapping = m'; faults; stop_at_first = false; context = 4; hooks; label = "unit"; out = (fun l -> quiet := l :: !quiet) }
    t

let scenario () =
  let b = B.create () in
  B.reset b; B.goto b 256;
  List.iteri (fun i w -> B.cycle ~op:(B.wprog 1 i w) b) [ 0x2500; 0x0500 ];
  B.cycle ~op:(B.wcfg 1 0x02 0x0180) b;
  B.cycle ~op:(B.push 0 0x1111) b;
  B.cycle ~op:(B.push 0 0x2222) b;
  B.cycle ~op:(B.ctrl 1 1) b;
  B.idle b 50;
  B.reset b;
  B.idle b 300;
  B.to_stim b

let run_tests () =
  let tl = lazy (scenario ()) in
  test "run.baseline_model_as_rtl" (fun () ->
      let t = Lazy.force tl in let s = run_model t in
      all
        [ req (s.L.Run.verdict = L.Cover.Pass && s.L.Run.exit_code = 0) "verdict %s: %s" (L.Cover.verdict_to_string s.L.Run.verdict) s.L.Run.result;
          req (s.L.Run.compared = Array.length t.St.rows) "compared %d of %d" s.L.Run.compared (Array.length t.St.rows);
          req (s.L.Run.dout > 0 && s.L.Run.per_min > 300) "dout %d per_min %d" s.L.Run.dout s.L.Run.per_min;
          req (String.length s.L.Run.result > 20 && String.sub s.L.Run.result 0 20 = "RESULT 0 mismatches ") "result %S" s.L.Run.result ]);
  test "run.hook_every_row" (fun () ->
      let h, get = L.Cover.recorder () in
      let t = Lazy.force tl in let s = run_model ~hooks:[ h ] (Lazy.force tl) in
      let rows, v = get () in
      req (rows = List.init (Array.length t.St.rows) Fun.id && v = Some s.L.Run.verdict) "rows seen %d, verdict %s" (List.length rows)
        (match v with Some v -> L.Cover.verdict_to_string v | None -> "none"));
  test "run.zero_compared_invalid" (fun () ->
      let s = run_model ~faults:[ L.Fault.Model_invalid { L.Fault.lo = 0; hi = None } ] (Lazy.force tl) in
      req (s.L.Run.compared = 0 && s.L.Run.exit_code = 3 && (match s.L.Run.verdict with L.Cover.Invalid _ -> true | _ -> false)) "%s" s.L.Run.result);
  (* the remaining-phase form (README H.5 5): since 2026-11-21 the default ACC rows are signed core<n>_acc (MAPPING.md
     introduction), so this test names the acc_as_r rows in its own mapping (acc_r_mapping); its fault and its
     expectation are unchanged *)
  test "run.fault_r_off_by_256" (fun () ->
      let s = run_model ~mapping:acc_r_mapping ~faults:[ L.Fault.of_string "add:core1_nco_r:256@300-" ] (Lazy.force tl) in
      req (s.L.Run.exit_code = 1 && (match s.L.Run.first_mismatch with Some (_, items) -> List.mem "core1.ACC" items | None -> false)) "%s" s.L.Run.result);
  test "run.acc_r_mapping_green" (fun () ->
      let s = run_model ~mapping:acc_r_mapping (Lazy.force tl) in
      req (s.L.Run.exit_code = 0) "%s" s.L.Run.result);
  (* the default (signed) ACC rows: a read 256 off is red at core1.ACC (2026-11-21) *)
  test "run.fault_acc_signed_off_by_256" (fun () ->
      let s = run_model ~faults:[ L.Fault.of_string "add:core1_acc:256@300-" ] (Lazy.force tl) in
      req (s.L.Run.exit_code = 1 && (match s.L.Run.first_mismatch with Some (_, items) -> List.mem "core1.ACC" items | None -> false)) "%s" s.L.Run.result);
  test "run.fault_fifo_tail" (fun () ->
      let s = run_model ~faults:[ L.Fault.of_string "fifo-tail:0:TXF" ] (Lazy.force tl) in
      req (s.L.Run.exit_code = 1 && (match s.L.Run.first_mismatch with Some (_, items) -> List.mem "core0.TXF.0" items | None -> false)) "%s" s.L.Run.result);
  test "run.selfcheck_model_pass" (fun () ->
      let rtl = L.Model_rtl.create ~build:w4w5 ~mapping:L.Mapping.default () in
      let p = L.Run.selfcheck ~rtl ~mapping:L.Mapping.default ~build:w4w5 in
      req (p = []) "problems: %s" (String.concat "; " p));
  let sc name faults mapping sub = test ("run.selfcheck." ^ name) (fun () ->
      let rtl = L.Model_rtl.create ~build:w4w5 ~mapping:L.Mapping.default () in
      let mapping = L.Fault.apply_mapping faults mapping in
      let rtl = L.Fault.wrap faults ~mapping rtl in
      let p = L.Run.selfcheck ~rtl ~mapping ~build:w4w5 in
      req (List.exists (fun x -> contains x sub) p) "problems [%s] do not contain %S" (String.concat "; " p) sub) in
  sc "drop" [ L.Fault.Map_drop "core0.T" ] L.Mapping.default "item-unmapped core0.T";
  sc "drop_register" [ L.Fault.Map_drop "core0.T" ] L.Mapping.default "register-unmapped core0_t";
  sc "extra_reg" [ L.Fault.Extra_reg "core0_bogus" ] L.Mapping.default "register-unmapped core0_bogus";
  let m = L.Mapping.default in
  sc "const0" [] { m with L.Mapping.rows = List.map (fun (n, s) -> if n = "core0.X" then (n, L.Mapping.Const0) else (n, s)) m.L.Mapping.rows }
    "const0-not-allowed core0.X";
  sc "unknown_item" [] { m with L.Mapping.rows = m.L.Mapping.rows @ [ ("core0.BOGUS", L.Mapping.Node "core0_x") ] } "item-unknown core0.BOGUS";
  sc "internal_unknown" [] { m with L.Mapping.internal = m.L.Mapping.internal @ [ ("no_such_reg", "a reason that is long enough") ] }
    "internal-unknown no_such_reg";
  sc "node_unresolved" [] { m with L.Mapping.rows = List.map (fun (n, s) -> if n = "core0.Y" then (n, L.Mapping.Node "core0_yy") else (n, s)) m.L.Mapping.rows }
    "node-unresolved core0.Y"

(* ------------------------------------------------------------------ the Cyclesim side on a probe circuit *)

let probe_circuit () =
  let open Hardcaml in
  let open Signal in
  let clock = input "clock" 1 and rst_sync_n = input "rst_sync_n" 1 and ext = input "ext" 13 in
  let op_valid = input "op_valid" 1 and op_type = input "op_type" 3 and op_addr = input "op_addr" 10 and op_data = input "op_data" 16 in
  let spec = Protoemu_rtl.Rst.spec ~clock ~rst_sync_n () in
  let d = wire 32 in
  let q = reg spec d -- "chip_cycle" in
  d <== (q +:. 1);
  let opv = mux2 op_valid (sel_bottom op_data 8 ^: sel_bottom op_addr 8 ^: concat_msb [ zero 5; op_type ]) (zero 8) in
  Circuit.create_exn ~name:"probe"
    [ output "uo_out_lo" (sel_bottom q 7); output "uio_out" opv; output "uio_oe" (sel_bottom ext 8) ]

let cyclesim_tests () =
  let rows = [ St.Low; St.Sync; St.Sync; St.Run; St.Run; St.Run; St.Run; St.Run; St.Run; St.Low; St.Low; St.Sync; St.Sync; St.Run; St.Run ] in
  let drive emul =
    let rtl = Lockstep_cyclesim.Cs_side.of_circuit ~async_reset_emulation:emul ~mapping:L.Mapping.default (probe_circuit ()) in
    List.mapi
      (fun k rst ->
         let first = rst <> St.Run && (k = 0 || List.nth rows (k - 1) = St.Run) in
         let op = if k = 5 then Some { M.typ = 1; addr = 0x05A; data = 0x0F00 } else None in
         rtl.L.Rtl.apply ~row:k ~rst ~first ~m:(if k = 6 then 0x00A5 else 0) ~op;
         let pre = rtl.L.Rtl.read_pre "uo_out_lo" and pre_op = rtl.L.Rtl.read_pre "uio_out" and pre_m = rtl.L.Rtl.read_pre "uio_oe" in
         rtl.L.Rtl.edge ();
         let post = rtl.L.Rtl.read_post "chip_cycle" in
         (pre, pre_op, pre_m, post))
      rows, rtl
  in
  test "cyclesim.probe_rows" (fun () ->
      let got, rtl = drive true in
      let pre = List.map (fun (a, _, _, _) -> a) got and post = List.map (fun (_, _, _, d) -> d) got in
      let o = List.map (fun x -> Some x) in
      all
        [ req (pre = o [ 0; 0; 0; 0; 1; 2; 3; 4; 5; 0; 0; 0; 0; 0; 1 ]) "pre-edge counter %s"
            (String.concat "," (List.map (function Some x -> string_of_int x | None -> "-") pre));
          req (post = o [ 0; 0; 0; 1; 2; 3; 4; 5; 6; 0; 0; 0; 0; 1; 2 ]) "post-edge counter %s"
            (String.concat "," (List.map (function Some x -> string_of_int x | None -> "-") post));
          req ((let _, b, _, _ = List.nth got 5 in b) = Some (0x00 lxor 0x5A lxor 1)) "OP applied before the edge";
          req ((let _, b, _, _ = List.nth got 4 in b) = Some 0) "no OP";
          req ((let _, _, c, _ = List.nth got 6 in c) = Some 0xA5) "M applied before the edge";
          req (List.mem "chip_cycle" rtl.L.Rtl.registers && rtl.L.Rtl.resolves "chip_cycle" && not (rtl.L.Rtl.resolves "nothing")) "registers" ]);
  test "cyclesim.probe_without_reset_emulation_is_stale" (fun () ->
      let got, _ = drive false in
      let a, _, _, _ = List.nth got 9 in
      req (a = Some 6) "first row of the mid-run block reads %s before the edge without Cyclesim.reset, expected the stale 6"
        (match a with Some x -> string_of_int x | None -> "-"));
  test "cyclesim.boundary_builds" (fun () ->
      let rtl = Lockstep_cyclesim.Cs_side.boundary ~mapping:L.Mapping.default () in
      let has s = List.exists (fun r -> contains r s) rtl.L.Rtl.registers in
      req (has "prog_sram_0_standin_dout" && has "prog_sram_2_standin_mem" && List.mem "ext" rtl.L.Rtl.input_ports) "registers [%s] ports [%s]"
        (String.concat " " rtl.L.Rtl.registers) (String.concat " " rtl.L.Rtl.input_ports))

(* ------------------------------------------------------------------ W4-C fix (2026-11-19, role 乙's successor)
   Written before the fix, from the calibration (docs/plans/w4-c-bad/calibration/README.md sections 5, 6.1, 8, 7 G6)
   and the main session's rulings of 2026-11-19 18:4xZ (docs/plans/2026-11-19-w4-progress.md). New fault kinds are
   named through Fault.of_string, so that this file compiles against the harness before the fix (red run). *)

let fx_spec = L.Fault.of_string
let has_prefix p l = String.length l >= String.length p && String.sub l 0 (String.length p) = p
let out_lines () = List.rev !quiet
let any_line p = List.exists (has_prefix p) (out_lines ())

(* the model stepped through a stimulus as Run.run steps it (~rst:(R <> 0), V, OP); per row the export before the
   step (state c) and the outputs of the row *)
let model_pass (t : St.t) =
  let s = M.create ~build:t.St.build () in
  Array.map
    (fun (r : St.row) ->
       let before = M.export s in
       let o = M.step s ~rst:(r.St.rst <> St.Run) ~v:r.St.v ?op:r.St.op () in
       (before, o))
    t.St.rows

(* per reset block, the first row after it in which the model's mons.(core).refetch is true *)
let first_refetches (t : St.t) core =
  let p = model_pass t in
  let acc = ref [] and armed = ref false in
  Array.iteri
    (fun k (r : St.row) ->
       if r.St.rst <> St.Run then armed := true
       else if !armed && (snd p.(k)).M.mons.(core).M.refetch then begin acc := k :: !acc; armed := false end)
    t.St.rows;
  List.rev !acc

let load b core pc0 words = List.iteri (fun i w -> B.cycle ~op:(B.wprog core (pc0 + i) w) b) words

(* core0 runs SETX vp0=1; PARK, started at counter 270 (as gen_stims dout) *)
let dout_stim () =
  let b = B.create ~sources:[ "unit fix dout" ] () in
  B.reset b; B.goto b 256;
  load b 0 0 [ 0xCA11; 0x6500 ];
  B.goto b 270;
  B.cycle ~op:(B.ctrl 0 1) b;
  B.idle b 40;
  B.to_stim b

(* the same twice, separated by a mid-run chip reset (rst_n low 2 rows): core0 refetches once after each reset *)
let two_starts_stim () =
  let b = B.create ~sources:[ "unit fix two starts" ] () in
  let seg () =
    B.goto b 256;
    load b 0 0 [ 0xCA11; 0x6500 ];
    B.cycle ~op:(B.ctrl 0 1) b;
    B.idle b 30
  in
  B.reset b; seg ();
  B.reset ~low:2 b; seg ();
  B.to_stim b

(* M <> V: core0 drives uio[0] push-pull high (OSEL_UIO.0 = core0 vp0, SETX vp0=1) while V has bit 5 (uio_in[0])
   set in every row from cycle 2 on; then a chip reset (RBE2 resets: M = V again) and 20 rows *)
let mv_stim () =
  let b = B.create ~sources:[ "unit fix M <> V" ] () in
  let c ?op () = B.cycle ~v:0x0020 ?op b in
  let after_reset () = B.cycle b; B.cycle b; while B.counter b <> Some 256 do c () done in
  B.reset b; after_reset ();
  c ~op:(B.wprog 0 0 0xCA11) ();
  c ~op:(B.wprog 0 1 0x6500) ();
  c ~op:(B.wcfg 3 0x03 0x0001) ();
  c ~op:(B.wcfg 3 0x05 0) ();
  c ~op:(B.ctrl 0 1) ();
  for _ = 1 to 40 do c () done;
  B.reset b; B.cycle b; B.cycle b;
  for _ = 1 to 20 do c () done;
  B.to_stim b

(* M of every row computed here, independently of Run.run: V AND NOT (RBE2 << 5), RBE2 from the model's export of
   the state before the row (isa 3.11.1: mask = rbe2) *)
let export_int ex name = match List.assoc_opt name ex with Some (M.V x) -> x | _ -> failwith (name ^ " is not a value")
let expected_m (t : St.t) =
  Array.mapi (fun k (before, _) -> t.St.rows.(k).St.v land lnot (export_int before "RBE2" lsl 5) land 0x1FFF) (model_pass t)
let mv_rows (t : St.t) = let e = expected_m t in List.filter (fun k -> e.(k) <> t.St.rows.(k).St.v) (List.init (Array.length e) Fun.id)

(* an RTL side wrapper that records the M each row receives *)
let recording (rtl : L.Rtl.t) =
  let got = Hashtbl.create 1024 in
  ({ rtl with L.Rtl.apply = (fun ~row ~rst ~first ~m ~op -> Hashtbl.replace got row m; rtl.L.Rtl.apply ~row ~rst ~first ~m ~op) }, got)

(* planted masking faults, put between the harness and the recorder: the RTL side receives V unmasked, or V masked
   with RBE1 (one stage early; also what a harness that read RBE2 after the step would compute) *)
let planted kind (t : St.t) (rtl : L.Rtl.t) =
  let p = model_pass t in
  { rtl with
    L.Rtl.apply =
      (fun ~row ~rst ~first ~m ~op ->
         ignore m;
         let v = t.St.rows.(row).St.v in
         let m' = match kind with `Unmasked -> v | `Rbe1 -> v land lnot (export_int (fst p.(row)) "RBE1" lsl 5) land 0x1FFF in
         rtl.L.Rtl.apply ~row ~rst ~first ~m:m' ~op) }

let run_rtl ?(faults = []) (rtl : L.Rtl.t) (t : St.t) =
  quiet := [];
  L.Run.run
    { L.Run.rtl; mapping = L.Mapping.default; faults; stop_at_first = false; context = 4; hooks = []; label = "unit"; out = (fun l -> quiet := l :: !quiet) }
    t

(* rows whose recorded M differs from the expected M *)
let m_diffs (t : St.t) got =
  let e = expected_m t in
  List.filter (fun k -> Hashtbl.find_opt got k <> Some e.(k)) (List.init (Array.length e) Fun.id)

let ints l = String.concat "," (List.map string_of_int l)
let first_items (s : L.Run.summary) = match s.L.Run.first_mismatch with Some (k, items) -> sp "row %d: %s" k (String.concat " " items) | None -> "none"

let fix_tests () =
  let dout_t = lazy (dout_stim ()) and two_t = lazy (two_starts_stim ()) and sc_t = lazy (scenario ()) and mv_t = lazy (mv_stim ()) in
  (* 1. X5/X7: the export after a core's first refetch row is DOUT of the next cycle (u08 0 rule 1), outside the
     window (isa L244-246) *)
  test "fix.x5.x_after_refetch_row_is_harness_error" (fun () ->
      let t = Lazy.force dout_t in
      match first_refetches t 0 with
      | r0 :: _ ->
        let s = run_model ~faults:[ fx_spec (sp "model-x:core0.DOUT@%d" r0) ] t in
        req (s.L.Run.exit_code = 2 && contains s.L.Run.result (sp "row %d: X in core0.DOUT outside its window (rule 2)" r0)) "refetch row %d: %s" r0 s.L.Run.result
      | [] -> Error "core0 never refetches in the stimulus");
  test "fix.x5.x_in_refetch_cycle_is_in_window" (fun () ->
      let t = Lazy.force dout_t in
      match first_refetches t 0 with
      | r0 :: _ ->
        let s = run_model ~faults:[ fx_spec (sp "model-x:core0.DOUT@%d" (r0 - 1)) ] t in
        req (s.L.Run.exit_code = 0) "X in the export after row %d (DOUT during the refetch cycle %d): %s" (r0 - 1) r0 s.L.Run.result
      | [] -> Error "core0 never refetches in the stimulus");
  test "fix.x5.value_after_refetch_row_compared" (fun () ->
      let t = Lazy.force dout_t in
      match first_refetches t 0 with
      | r0 :: _ ->
        let s = run_model ~faults:[ fx_spec (sp "flip:prog_sram_0_standin_dout:0@%d" r0) ] t in
        req (s.L.Run.exit_code = 1 && (match s.L.Run.first_mismatch with Some (k, items) -> k = r0 && List.mem "core0.DOUT" items | None -> false))
          "row %d: %s (first %s)" r0 s.L.Run.result (first_items s)
      | [] -> Error "core0 never refetches in the stimulus");
  test "fix.x5.other_core_window_still_open" (fun () ->
      let t = Lazy.force dout_t in
      match first_refetches t 0 with
      | r0 :: _ ->
        let s = run_model ~faults:[ fx_spec (sp "model-x:core1.DOUT@%d-" r0) ] t in
        req (s.L.Run.exit_code = 0) "core1 never fetched, its window is open: %s" s.L.Run.result
      | [] -> Error "core0 never refetches in the stimulus");
  test "fix.x5.good_run_dout_compares" (fun () ->
      let t = Lazy.force dout_t in
      match first_refetches t 0 with
      | r0 :: _ ->
        let s = run_model t in
        (* core0's DOUT is compared in the export after every row from r0 on; cores 1, 2 never fetch *)
        req (s.L.Run.exit_code = 0 && s.L.Run.dout = Array.length t.St.rows - r0) "dout %d, want %d (rows %d, refetch %d): %s" s.L.Run.dout
          (Array.length t.St.rows - r0) (Array.length t.St.rows) r0 s.L.Run.result
      | [] -> Error "core0 never refetches in the stimulus");
  test "fix.x7.x_after_refetch_row_after_midrun_reset" (fun () ->
      let t = Lazy.force two_t in
      match first_refetches t 0 with
      | [ r0; r1 ] ->
        let s0 = run_model ~faults:[ fx_spec (sp "model-x:core0.DOUT@%d" r0) ] t in
        let s1 = run_model ~faults:[ fx_spec (sp "model-x:core0.DOUT@%d" r1) ] t in
        req (s0.L.Run.exit_code = 2 && contains s0.L.Run.result (sp "row %d: X in core0.DOUT outside its window" r0)) "first segment, row %d: %s" r0 s0.L.Run.result
        &&& fun () ->
        req (s1.L.Run.exit_code = 2 && contains s1.L.Run.result (sp "row %d: X in core0.DOUT outside its window" r1)) "after the mid-run reset, row %d: %s" r1 s1.L.Run.result
      | l -> Error (sp "core0 refetch rows [%s], want two" (ints l)));
  test "fix.x7.window_reopens_at_midrun_reset" (fun () ->
      let t = Lazy.force two_t in
      match first_refetches t 0 with
      | [ _; r1 ] ->
        let s = run_model ~faults:[ fx_spec (sp "model-x:core0.DOUT@%d" (r1 - 1)) ] t in
        req (s.L.Run.exit_code = 0) "X in the export after row %d (the window reopened at the reset): %s" (r1 - 1) s.L.Run.result
      | l -> Error (sp "core0 refetch rows [%s], want two" (ints l)));
  (* 2. model-side faults that add, rename or duplicate an export name (rule 9 at run level) *)
  test "fix.fault.new_specs_roundtrip" (fun () ->
      all
        (List.map
           (fun s -> match fx_spec s with f -> req (L.Fault.to_string f = s) "%S prints as %S" s (L.Fault.to_string f) | exception Failure m -> Error m)
           [ "model-add:core0.SPARE:0"; "model-add:core0.SPARE:-3@5-"; "model-rename:core0.TX_PH:core0.TXPH"; "model-rename:core0.X:core0.Y@7";
             "model-dup:core0.X@400"; "model-dup:core0.X:21845@400-410" ]));
  test "fix.fault.new_specs_rejected" (fun () ->
      all
        (List.map
           (fun s -> req (match fx_spec s with _ -> false | exception Failure _ -> true) "%S accepted" s)
           [ "model-add:core0.SPARE"; "model-add::0"; "model-add:core0.SPARE:x"; "model-rename:core0.X"; "model-rename:core0.X:";
             "model-rename::core0.Y"; "model-dup:"; "model-dup:core0.X:y"; "model-dup:core0.X:1:2" ]));
  test "fix.fault.model_export_add_rename_dup" (fun () ->
      let base = M.export (fresh w4w5) in
      let f s = L.Fault.model_export [ fx_spec s ] ~row:3 base in
      let a = f "model-add:core0.SPARE:7" and r = f "model-rename:core0.TX_PH:core0.TXPH" and d = f "model-dup:core0.X:21845"
      and d0 = f "model-dup:core0.X" and off = f "model-dup:core0.X@4" in
      let xs l = List.filter (fun (n, _) -> n = "core0.X") l in
      all
        [ req (List.length a = List.length base + 1 && List.nth a (List.length base) = ("core0.SPARE", M.V 7)) "add";
          req (List.map fst r = List.map (fun n -> if n = "core0.TX_PH" then "core0.TXPH" else n) (List.map fst base)
               && List.assoc_opt "core0.TXPH" r = List.assoc_opt "core0.TX_PH" base) "rename (in place, same value)";
          req (List.length d = List.length base + 1 && xs d = [ ("core0.X", List.assoc "core0.X" base); ("core0.X", M.V 21845) ]) "dup with a value";
          req (xs d0 = [ ("core0.X", List.assoc "core0.X" base); ("core0.X", List.assoc "core0.X" base) ]) "dup";
          req (off = base) "a row the fault does not cover" ]);
  let rule9 name spec want =
    test ("fix.rule9." ^ name) (fun () ->
        let s = run_model ~faults:[ fx_spec spec ] (Lazy.force sc_t) in
        req (s.L.Run.exit_code = 2 && contains s.L.Run.result want) "%s: %s" spec s.L.Run.result)
  in
  rule9 "n6_rename" "model-rename:core0.TX_PH:core0.TXPH" "row 0: export list (rule 9): extra name core0.TXPH in the model's export (+1 more)";
  rule9 "n7_add" "model-add:core0.SPARE:0" "row 0: export list (rule 9): extra name core0.SPARE in the model's export";
  rule9 "n9_dup_value" "model-dup:core0.X:21845@300" "row 300: export list (rule 9): duplicate name core0.X in the model's export";
  rule9 "n9_dup" "model-dup:core0.X@300" "row 300: export list (rule 9): duplicate name core0.X in the model's export";
  rule9 "rename_onto_existing" "model-rename:core0.X:core0.Y@300" "row 300: export list (rule 9): duplicate name core0.Y in the model's export (+1 more)";
  rule9 "add_fifo_entry_beyond_count" "model-add:core0.TXF.7:1@300" "row 300: export list (rule 9): entry core0.TXF.7 beyond core0.TXF.COUNT = 2";
  rule9 "add_beyond_stimulus" "model-add:core0.SPARE:0@100000" "would never fire";
  rule9 "rename_beyond_stimulus" "model-rename:core0.X:core0.Q@100000" "would never fire";
  rule9 "dup_beyond_stimulus" "model-dup:core0.X@100000" "would never fire";
  test "fix.rule9.rename_component_both_names" (fun () ->
      let ex = L.Fault.model_export [ fx_spec "model-rename:core0.TX_PH:core0.TXPH" ] ~row:0 (M.export (fresh w4w5)) in
      let p = L.Names.check_export ex in
      req (List.exists (fun x -> contains x "extra name core0.TXPH") p && List.exists (fun x -> contains x "missing name core0.TX_PH") p)
        "problems [%s]" (String.concat "; " p));
  (* 3. M <> V: the RBE2 masking path *)
  test "fix.mv.stimulus_has_masked_rows" (fun () ->
      let t = Lazy.force mv_t in
      let rows = mv_rows t in
      req (List.length rows >= 30 && List.for_all (fun k -> t.St.rows.(k).St.v land 0x20 <> 0) rows) "%d rows with M <> V: [%s]" (List.length rows) (ints rows));
  test "fix.mv.good_adapter_green_and_receives_m" (fun () ->
      let t = Lazy.force mv_t in
      let rtl, got = recording (L.Model_rtl.create ~seed:1 ~build:t.St.build ~mapping:L.Mapping.default ()) in
      let s = run_rtl rtl t in
      let bad = m_diffs t got in
      let differ = List.filter (fun k -> Hashtbl.find_opt got k <> Some t.St.rows.(k).St.v) (List.init (Array.length t.St.rows) Fun.id) in
      all
        [ req (s.L.Run.exit_code = 0) "%s" s.L.Run.result;
          req (bad = []) "the RTL side received another M than V AND NOT (RBE2 << 5) in rows [%s]" (ints bad);
          req (List.length differ >= 30) "only %d rows received M <> V" (List.length differ) ]);
  List.iter
    (fun f ->
       test ("fix.mv.baseline." ^ Filename.remove_extension f) (fun () ->
           let t = L.Conv.of_modelrun (Filename.concat "tools/ditto/scenarios" f) in
           let rtl, got = recording (L.Model_rtl.create ~seed:1 ~build:t.St.build ~mapping:L.Mapping.default ()) in
           let s = run_rtl rtl t in
           let n = List.length (mv_rows t) in
           all
             [ req (n > 0) "no row with M <> V";
               req (s.L.Run.exit_code = 0) "%s" s.L.Run.result;
               req (m_diffs t got = []) "the RTL side received another M in rows [%s]" (ints (m_diffs t got)) ]))
    [ "pin_setx.txt"; "pin_readback.txt" ];
  test "fix.mv.planted_unmasked_caught" (fun () ->
      let t = Lazy.force mv_t in
      let rtl, got = recording (L.Model_rtl.create ~seed:1 ~build:t.St.build ~mapping:L.Mapping.default ()) in
      let s = run_rtl (planted `Unmasked t rtl) t in
      (* the M check sees it in exactly the masked rows; the verdict stays green because the adapter's model ignores
         the bits under its mask (isa 3.11.1: VIS = mask ? rbv2 : V), which is why the M check exists *)
      all
        [ req (m_diffs t got = mv_rows t && mv_rows t <> []) "M check: differing rows [%s], masked rows [%s]" (ints (m_diffs t got)) (ints (mv_rows t));
          req (s.L.Run.exit_code = 0) "verdict with V unmasked: %s" s.L.Run.result ]);
  test "fix.mv.planted_rbe1_red" (fun () ->
      let t = Lazy.force mv_t in
      let rtl, got = recording (L.Model_rtl.create ~seed:1 ~build:t.St.build ~mapping:L.Mapping.default ()) in
      let s = run_rtl (planted `Rbe1 t rtl) t in
      match m_diffs t got with
      | [] -> Error "the planted RBE1 mask changed no row"
      | k :: _ ->
        req (s.L.Run.exit_code = 1 && (match s.L.Run.first_mismatch with Some (r, items) -> r = k && List.mem "VIS_PREV" items | None -> false))
          "first M difference at row %d; %s (first %s)" k s.L.Run.result (first_items s));
  (* 4. the row that ends a run with INVALID or ERROR: its differences are not a FIRST-MISMATCH block *)
  test "fix.stoprow.invalid" (fun () ->
      (* the INVALID row: core1.LEARN.VALID since W6-C4 (core0.LEARN.VALID is compared; J0 NEW-T) *)
      let s = run_model ~faults:[ fx_spec "model-set:core1.LEARN.VALID:1@0" ] (Lazy.force sc_t) in
      all
        [ req (s.L.Run.exit_code = 3) "%s" s.L.Run.result;
          req (not (any_line "FIRST-MISMATCH" || any_line "  MISMATCH ")) "a FIRST-MISMATCH block was printed";
          req (any_line "STOP-ROW row=0 cycle=rst verdict=INVALID items=") "no STOP-ROW line";
          req (any_line "  DIFF row=0 cycle=rst item=core1.LEARN.VALID model=0x1 rtl=0x0 ") "no DIFF line for core1.LEARN.VALID";
          req (s.L.Run.mismatch_cycles = 0 && s.L.Run.first_mismatch = None) "mismatch_cycles %d, first %s" s.L.Run.mismatch_cycles (first_items s);
          req (any_line "COUNTS compared_cycles=0 model_only_cycles=0 " && any_line "COUNTS " && List.exists (fun l -> has_prefix "COUNTS " l && contains l " mismatch_cycles=0") (out_lines ()))
            "COUNTS line" ]);
  test "fix.stoprow.error" (fun () ->
      let s = run_model ~faults:[ fx_spec "model-x:core0.X@300"; fx_spec "flip:core0_y:0@300" ] (Lazy.force sc_t) in
      all
        [ req (s.L.Run.exit_code = 2 && contains s.L.Run.result "row 300: X in core0.X") "%s" s.L.Run.result;
          req (not (any_line "FIRST-MISMATCH")) "a FIRST-MISMATCH block was printed";
          req (any_line "STOP-ROW row=300 " && List.exists (fun l -> has_prefix "STOP-ROW row=300 " l && contains l "verdict=ERROR") (out_lines ())) "no STOP-ROW line";
          req (List.exists (fun l -> has_prefix "  DIFF row=300 " l && contains l "item=core0.Y ") (out_lines ())) "no DIFF line for core0.Y";
          req (s.L.Run.mismatch_cycles = 0) "mismatch_cycles %d" s.L.Run.mismatch_cycles ]);
  test "fix.stoprow.earlier_mismatch_kept" (fun () ->
      (* core1.LEARN.VALID since W6-C4 (J0 NEW-T) *)
      let s = run_model ~faults:[ fx_spec "flip:core0_y:0@290"; fx_spec "model-set:core1.LEARN.VALID:1@300" ] (Lazy.force sc_t) in
      all
        [ req (s.L.Run.exit_code = 3) "%s" s.L.Run.result;
          req (any_line "FIRST-MISMATCH row=290 ") "the real mismatch at row 290 is not reported";
          req (any_line "STOP-ROW row=300 ") "no STOP-ROW line";
          req (s.L.Run.mismatch_cycles = 1 && s.L.Run.first_mismatch = Some (290, [ "core0.Y" ])) "mismatch_cycles %d, first %s" s.L.Run.mismatch_cycles (first_items s) ]);
  (* 5. G6 (ruling 3): after a host error the rows up to the next chip reset are MODEL-ONLY; the comparison resumes
     with that reset. model-invalid stands for the host error (README H.6). The scenario's mid-run reset block
     starts at row [b]. *)
  let block t = List.find (fun k -> k > 3 && St.first_of_block t k) (List.init (Array.length t.St.rows) Fun.id) in
  test "fix.g6.model_only_until_next_reset" (fun () ->
      let t = Lazy.force sc_t in
      let b = block t in
      let s = run_model ~faults:[ fx_spec "model-invalid@300"; fx_spec "flip:core0_y:0@305" ] t in
      req (s.L.Run.exit_code = 4 && s.L.Run.model_only = b - 300 && s.L.Run.compared = Array.length t.St.rows - (b - 300) && contains s.L.Run.result "(row 300)")
        "block at %d: model_only %d compared %d of %d: %s" b s.L.Run.model_only s.L.Run.compared (Array.length t.St.rows) s.L.Run.result);
  test "fix.g6.comparison_resumes_after_next_reset" (fun () ->
      let t = Lazy.force sc_t in
      let b = block t in
      let s = run_model ~faults:[ fx_spec "model-invalid@300"; fx_spec (sp "flip:core0_y:0@%d" (b + 50)) ] t in
      req (s.L.Run.exit_code = 1 && s.L.Run.first_mismatch = Some (b + 50, [ "core0.Y" ]) && s.L.Run.model_only = b - 300)
        "%s (first %s, model_only %d)" s.L.Run.result (first_items s) s.L.Run.model_only);
  test "fix.g6.reset_block_compared" (fun () ->
      let t = Lazy.force sc_t in
      let b = block t in
      let s = run_model ~faults:[ fx_spec "model-invalid@300"; fx_spec (sp "flip:chip_cycle:0@%d" b) ] t in
      req (s.L.Run.exit_code = 1 && s.L.Run.first_mismatch = Some (b, [ "CYCLE" ])) "%s (first %s)" s.L.Run.result (first_items s))

(* ------------------------------------------------------------------ W4-C scope step (2026-11-19, role 乙)
   Written before the code, from the contract of commit bea2e2c: README H.10 (the named scope --scope D), H.6/H.7 (the
   never-fired rule, main-session ruling 13), H.5 6 and MAPPING.md section 3 (the register-array FIFO form, the
   internal rows core<n>_stalling; ruling 15). The item lists below are copied from README H.10, not from the code. *)

let ld_core_local =
  [ "ACC"; "TICKP"; "INIT_HOLD"; "INIT_HOLD.O"; "INIT_HOLD.P"; "INIT_HOLD.V"; "INIT_HOLD.TR0"; "TXHOLD.VALID"; "TXHOLD.VALUE";
    "TXHOLD.IDLE"; "TXHOLD.F"; "REQ.CRC_INIT"; "REQ.BE_RESET"; "REQ.PKT_TX_START"; "REQ.PKT_TX_END"; "REQ.OUTCRC"; "CRC_OK";
    "STUFF_ERR"; "PKT_EOP"; "BARE_EOP"; "NRZI_ST"; "STUFF_CNT"; "CRC_R"; "TX_PH"; "SLOT_CNT"; "CRC_P"; "END_P"; "RXBIT"; "TXCLS";
    "SYNC_Z"; "PIDREG"; "RX_BITS"; "HB"; "CRC_BB"; "STF_PEND"; "STF_STK"; "ACC_L"; "SE0_CNT"; "EOPQ"; "RX_PH"; "LAST_JK"; "MODE" ]

let ld =
  [ "pad.uo_out"; "pad.uio_out"; "pad.uio_oe" ]
  @ [ "CYCLE"; "VIS_PREV"; "RBV1"; "RBV2"; "RBE1"; "RBE2"; "LATCH.KIND"; "LATCH.CYCLE"; "LATCH.CORE"; "LATCH.PC"; "LATCH.VPIN";
      "LATCH.EXPECTED"; "LATCH.OBSERVED"; "LATCH.ERR"; "LATCH.CODE"; "DIVCNT"; "TP0"; "TP1"; "OP_REJ"; "LISTEN_EN"; "SCRUB.ACTIVE";
      "SCRUB.ADDR"; "PARAM"; "PARAM2" ]
  @ List.init 7 (sp "OSEL_UO.%d") @ List.init 8 (sp "OSEL_UIO.%d")
  @ List.concat_map (fun n -> List.map (sp "core%d.%s" n) ld_core_local) [ 0; 1; 2 ]

let sd_core_local =
  [ "PC"; "RUN"; "STEP"; "RAN"; "DOUT"; "X"; "Y"; "ISR"; "ISR_CNT"; "BITC"; "OSR"; "OSR_CNT"; "T"; "PS"; "TR"; "TOUT"; "OUT"; "OE";
    "UNDERRUN"; "OVERRUN"; "ILL"; "TXF.COUNT"; "RXF.COUNT"; "TXF"; "RXF" ]
  @ List.map (sp "CFG.0x%02X") ([ 0; 1; 2; 3; 4; 5; 6 ] @ [ 8; 9; 10; 11; 12; 13; 14 ] @ [ 16; 17; 18; 19; 20; 21 ] @ [ 24; 25 ])
  @ List.concat_map (fun v -> List.map (sp "SHD.%d.%s" v) [ "K"; "Y"; "A" ]) [ 0; 1; 2; 3 ]
  @ [ "LEARN.LVL"; "LEARN.VALID"; "LEARN.REQ" ]

let sd =
  List.concat_map
    (fun n ->
       sp "pc.%d" n
       :: List.map (sp "mon.%d.%s" n) [ "refetch"; "issue"; "stall"; "retire"; "trap"; "hold"; "halted" ]
       @ List.map (sp "port.%d.%s" n) [ "MEN"; "WEN"; "REN"; "ADDR"; "DIN" ])
    [ 0; 1; 2 ]
  @ [ "EVT" ]
  @ List.concat_map (fun n -> List.map (sp "core%d.%s" n) sd_core_local) [ 0; 1; 2 ]

let items_all = L.Mapping.pre_items @ L.Mapping.post_items
let in_order l = List.filter (fun i -> List.mem i l) items_all
let first_diff a b =
  let rec go i = function
    | x :: xs, y :: ys -> if x = y then go (i + 1) (xs, ys) else sp "at %d: %s vs %s" i x y
    | x :: _, [] -> sp "at %d: %s vs end" i x
    | [], y :: _ -> sp "at %d: end vs %s" i y
    | [], [] -> "equal"
  in
  go 0 (a, b)
let lines_with p = List.filter (has_prefix p) (out_lines ())
let line_with p = match lines_with p with l :: _ -> l | [] -> "<none>"
let last_line () = match List.rev (out_lines ()) with l :: _ -> l | [] -> "<none>"

(* a run on the model-as-RTL side, by default a scope run; [wrap] wraps the side under the faults *)
let run_sc ?(scope = Some L.Scope.d) ?(faults = []) ?(hooks = []) ?(mapping = L.Mapping.default) ?(stop = false) ?(wrap = Fun.id) (t : St.t) =
  let m' = L.Fault.apply_mapping faults mapping in
  let rtl = L.Model_rtl.create ~seed:1 ~build:(L.Fault.rtl_build faults t.St.build) ~mapping () in
  let rtl = L.Fault.wrap faults ~mapping:m' (wrap rtl) in
  quiet := [];
  L.Run.run ?scope
    { L.Run.rtl; mapping = m'; faults; stop_at_first = stop; context = 4; hooks; label = "unit"; out = (fun l -> quiet := l :: !quiet) }
    t

let fs = List.map fx_spec
let fields_text (s : L.Run.summary) = if s.L.Run.per_min = s.L.Run.per_max then string_of_int s.L.Run.per_min else sp "%d..%d" s.L.Run.per_min s.L.Run.per_max
let set_row m item src = { m with L.Mapping.rows = List.map (fun (i, s) -> if i = item then (i, src) else (i, s)) m.L.Mapping.rows }
let drop_rows m items = { m with L.Mapping.rows = List.filter (fun (i, _) -> not (List.mem i items)) m.L.Mapping.rows }
let probs_text p = String.concat "; " p
let has_problem p sub = List.exists (fun x -> contains x sub) p

(* core0 runs PULL (0xC620, stalls while its TX FIFO is empty; test/lockstep/d/dv2.ml run-step-stalling); JMP 0, then
   the host pushes twice; core1 runs NOP; JMP 0 *)
let stall_stim () =
  let b = B.create ~sources:[ "unit scope stalling" ] () in
  B.reset b; B.goto b 256;
  load b 0 0 [ 0xC620; 0x0500 ];
  load b 1 0 [ 0x2500; 0x0500 ];
  B.cycle ~op:(B.ctrl 0 1) b;
  B.cycle ~op:(B.ctrl 1 1) b;
  B.idle b 20;
  B.cycle ~op:(B.push 0 0x1234) b;
  B.idle b 10;
  B.cycle ~op:(B.push 0 0x5678) b;
  B.idle b 20;
  B.to_stim b

let scope_tests () =
  let sc_t = lazy (scenario ()) in
  let n_sc = lazy (Array.length (Lazy.force sc_t).St.rows) in
  (* ---- the lists *)
  test "scope.test_lists_partition" (fun () ->
      let sort = List.sort compare in
      req (List.length ld = 168 && List.length sd = 226 && sort (ld @ sd) = sort items_all)
        "README lists: %d left out, %d compared, %d items" (List.length ld) (List.length sd) (List.length items_all));
  test "scope.closed_lists" (fun () ->
      let d = L.Scope.d in
      all
        [ req (d.L.Scope.name = "D") "name %S" d.L.Scope.name;
          req (d.L.Scope.left_out = in_order ld) "left_out (in item order) differs %s" (first_diff d.L.Scope.left_out (in_order ld));
          req (List.for_all (L.Scope.compared d) sd) "not compared: %s" (String.concat " " (List.filter (fun i -> not (L.Scope.compared d i)) sd));
          req (not (List.exists (L.Scope.compared d) ld)) "compared: %s" (String.concat " " (List.filter (L.Scope.compared d) ld));
          req (L.Scope.all = [ d ]) "Scope.all has %d scopes" (List.length L.Scope.all) ]);
  test "scope.of_string" (fun () ->
      let bad v =
        match L.Scope.of_string v with
        | _ -> Error (sp "%S accepted" v)
        | exception Failure m -> req (m = sp "--scope must be D (got %s)" v) "message %S" m
      in
      req (L.Scope.of_string "D" = L.Scope.d) "D" &&& fun () -> all [ bad "E"; bad "d"; bad ""; bad "D "; bad "full"; bad "DD" ]);
  (* ---- a passing scope run and its lines *)
  test "scope.pass_on_model" (fun () ->
      let t = Lazy.force sc_t and n = Lazy.force n_sc in
      let full = run_sc ~scope:None t in
      let s = run_sc t in
      let want =
        sp "RESULT scope=D 0 mismatches in the compared subset (%d cycles, %s fields per cycle, %d DOUT compares; 168 items left out; not a full V2 result)"
          n (fields_text s) s.L.Run.dout
      in
      all
        [ req (full.L.Run.exit_code = 0 && full.L.Run.scope = None) "full run: %s" full.L.Run.result;
          req (s.L.Run.exit_code = 5) "exit %d: %s" s.L.Run.exit_code s.L.Run.result;
          req (s.L.Run.result = want) "result %S, want %S" s.L.Run.result want;
          req (last_line () = s.L.Run.result) "last line %S" (last_line ());
          req (s.L.Run.scope = Some "D") "summary scope";
          req (s.L.Run.compared = n && s.L.Run.mismatch_cycles = 0 && s.L.Run.model_only = 0) "compared %d of %d" s.L.Run.compared n;
          req (s.L.Run.dout = full.L.Run.dout && s.L.Run.dout > 0) "DOUT compares %d, full run %d" s.L.Run.dout full.L.Run.dout;
          req (full.L.Run.items_total - s.L.Run.items_total = 168 * n) "items: full %d, scope %d, difference %d, want 168 x %d" full.L.Run.items_total
            s.L.Run.items_total (full.L.Run.items_total - s.L.Run.items_total) n;
          req (s.L.Run.per_max < full.L.Run.per_min) "fields per cycle: scope max %d, full min %d" s.L.Run.per_max full.L.Run.per_min ]);
  test "scope.lockstep_line" (fun () ->
      let _ = run_sc (Lazy.force sc_t) in
      let l = line_with "LOCKSTEP unit " in
      let want = " scope=D left_out=168 left_out_names=" ^ String.concat "," (in_order ld) in
      req (String.ends_with ~suffix:want l && has_prefix (sp "LOCKSTEP unit build=%s rows=%d faults=none scope=D " (St.build_to_string w4w5) (Lazy.force n_sc)) l)
        "LOCKSTEP line %S" l);
  test "scope.counts_line" (fun () ->
      let s = run_sc (Lazy.force sc_t) in
      let n = Lazy.force n_sc in
      let want =
        sp "COUNTS compared_cycles=%d model_only_cycles=0 items_total=%d items_per_cycle_min=%d items_per_cycle_max=%d dout_compares=%d mismatch_cycles=0 scope=D left_out_items=168 left_out_compares=%d"
          n s.L.Run.items_total s.L.Run.per_min s.L.Run.per_max s.L.Run.dout (168 * n)
      in
      req (lines_with "COUNTS " = [ want ]) "COUNTS lines [%s], want %S" (String.concat " | " (lines_with "COUNTS ")) want);
  test "scope.full_run_unchanged" (fun () ->
      let s = run_sc ~scope:None (Lazy.force sc_t) in
      let lines = out_lines () in
      all
        [ req (s.L.Run.exit_code = 0 && has_prefix "RESULT 0 mismatches (" s.L.Run.result) "%s" s.L.Run.result;
          req (not (List.exists (fun l -> contains l "scope=") lines)) "a line mentions scope=: %s" (match List.find_opt (fun l -> contains l "scope=") lines with Some l -> l | None -> "");
          req (s.L.Run.scope = None) "summary scope" ]);
  test "scope.left_out_nodes_not_read" (fun () ->
      let reads = Hashtbl.create 512 in
      let wrap (r : L.Rtl.t) =
        let note n = Hashtbl.replace reads n () in
        { r with
          L.Rtl.read_pre = (fun n -> note n; r.L.Rtl.read_pre n);
          read_post = (fun n -> note n; r.L.Rtl.read_post n);
          read_mem = (fun n a -> note n; r.L.Rtl.read_mem n a) }
      in
      let lo_nodes = List.concat_map (fun i -> match L.Mapping.find L.Mapping.default i with Some s -> L.Mapping.nodes s | None -> []) ld in
      let s = run_sc ~wrap (Lazy.force sc_t) in
      let read_scope = List.filter (Hashtbl.mem reads) lo_nodes in
      Hashtbl.reset reads;
      let _ = run_sc ~scope:None ~wrap (Lazy.force sc_t) in
      let read_full = List.filter (Hashtbl.mem reads) [ "chip_cycle"; "uo_out_lo"; "core1_acc"; "core2_mode"; "chip_osel_uio_7" ] in
      all
        [ req (s.L.Run.exit_code = 5) "%s" s.L.Run.result;
          req (List.length lo_nodes >= 150) "only %d RTL nodes for the left-out items" (List.length lo_nodes);
          req (read_scope = []) "the scope run read the RTL nodes of left-out items: %s" (String.concat " " read_scope);
          req (List.length read_full = 5) "control: the full run read only %s" (String.concat " " read_full) ]);
  (* ---- faults: on left-out items unseen, on compared items seen *)
  List.iter
    (fun (name, spec, item) ->
       test ("scope.left_out_fault_unseen." ^ name) (fun () ->
           let s = run_sc ~faults:(fs [ spec ]) (Lazy.force sc_t) in
           let full = run_sc ~scope:None ~faults:(fs [ spec ]) (Lazy.force sc_t) in
           all
             [ req (s.L.Run.exit_code = 5) "%s: %s" spec s.L.Run.result;
               req (full.L.Run.exit_code = 1 && (match full.L.Run.first_mismatch with Some (_, items) -> List.mem item items | None -> false))
                 "control (full run) %s: %s (first %s)" spec full.L.Run.result (first_items full) ]))
    [ ("cycle", "flip:chip_cycle:0@300", "CYCLE"); ("pad", "flip:uio_out:0@270", "pad.uio_out"); ("acc", "add:core1_acc:256@300-", "core1.ACC");
      ("txhold", "flip:core0_txhold_value:0@300", "core0.TXHOLD.VALUE"); ("scrub", "set:chip_scrub_addr:0@280", "SCRUB.ADDR");
      ("mode", "flip:core2_mode:0@300", "core2.MODE"); ("osel", "flip:chip_osel_uio_7:1@400", "OSEL_UIO.7"); ("pad_uo", "flip:uo_out_lo:2@330", "pad.uo_out") ];
  List.iter
    (fun (name, spec, item) ->
       test ("scope.compared_fault_seen." ^ name) (fun () ->
           let s = run_sc ~faults:(fs [ spec ]) (Lazy.force sc_t) in
           all
             [ req (s.L.Run.exit_code = 1 && has_prefix "RESULT scope=D MISMATCH (first at row 300, cycle " s.L.Run.result) "%s: %s" spec s.L.Run.result;
               req (match s.L.Run.first_mismatch with Some (300, items) -> List.mem item items | _ -> false) "first %s, want %s at row 300" (first_items s) item;
               req (List.length (lines_with "FIRST-MISMATCH row=300 ") = 1) "no FIRST-MISMATCH block at row 300" ]))
    [ ("y", "flip:core0_y:0@300", "core0.Y"); ("evt", "flip:chip_evt:0@300", "EVT"); ("issue", "flip:core0_issue:0@300", "mon.0.issue");
      ("cfg", "flip:core1_cfg_0x02:0@300", "core1.CFG.0x02"); ("fifo_rd", "add:core0_txf_rd:1@300", "core0.TXF.0");
      ("dout", "flip:prog_sram_1_standin_dout:0@300", "core1.DOUT"); ("pc", "flip:core1_pc:0@300", "pc.1"); ("ren", "flip:prog2_ren:0@300", "port.2.REN") ];
  (* ---- model-side checks keep the whole export *)
  let sc_result name faults code want =
    test ("scope.model_checks_kept." ^ name) (fun () ->
        let s = run_sc ~faults:(fs faults) (Lazy.force sc_t) in
        req (s.L.Run.exit_code = code && has_prefix want s.L.Run.result) "%s: exit %d %S, want exit %d %S" (String.concat " " faults) s.L.Run.exit_code
          s.L.Run.result code want)
  in
  sc_result "x_left_out" [ "model-x:CYCLE@300" ] 2 "RESULT scope=D ERROR: row 300: X in CYCLE";
  sc_result "x_left_out_core" [ "model-x:core0.TX_PH@300" ] 2 "RESULT scope=D ERROR: row 300: X in core0.TX_PH";
  sc_result "rule9_left_out" [ "model-drop:core1.TXHOLD.F@300" ] 2 "RESULT scope=D ERROR: row 300: export list (rule 9): missing name core1.TXHOLD.F";
  (* CFG.0x18 = 1 -> 0x11 after W6-C1 (W定2: SHADOW with CHECK alone is compared, J1 NEW-T exit 1 MISMATCH at row 300);
     with LEARN = 1 the scope run still reads core0.MODE from the model's export (INVALID until W6-B2) *)
  (* W6-C4 (W定2 after W6-B2): SHADOW with LEARN and CHECK is compared, so the two set items are a mismatch in the
     compared subset (J0 NEW-T: exit 1 "RESULT scope=D MISMATCH (first at row 300, cycle 297; ..."); d3_shd keeps the
     rule-14 check of the scope run *)
  sc_result "d3_reads_mode" [ "model-set:core0.MODE:1@300"; "model-set:core0.CFG.0x18:0x11@300" ] 1 "RESULT scope=D MISMATCH (first at row 300, cycle 297;";
  sc_result "d3_shd" [ "model-set:core2.SHD.1.A:5@300" ] 3 "RESULT scope=D INVALID: row 300: 定3: core2.SHD.1.A";
  sc_result "model_only" [ "model-invalid@300" ] 4 "RESULT scope=D MODEL-ONLY from cycle ";
  sc_result "zero_compared" [ "model-invalid" ] 3 "RESULT scope=D INVALID: 0 compared rows (rule 12)";
  sc_result "selfcheck_failed" [ "map-drop:core0.T" ] 2 "RESULT scope=D ERROR: self-check failed";
  sc_result "beyond_stimulus" [ "v-flip:0@100000" ] 2 "RESULT scope=D ERROR: fault v-flip:0@100000: row 100000 is beyond the stimulus";
  sc_result "never_fired" [ "model-dup:core0.TXF.6@300" ] 2
    "RESULT scope=D ERROR: row 300: fault model-dup:core0.TXF.6@300 never fired: core0.TXF.6 is not in the export list (rule 9) the fault sees in any of its rows 300-300";
  sc_result "left_out_item_fires" [ "model-set:CYCLE:5@300" ] 5 "RESULT scope=D 0 mismatches in the compared subset (";
  test "scope.model_only_line" (fun () ->
      let s = run_sc ~faults:(fs [ "model-invalid@300" ]) (Lazy.force sc_t) in
      req (contains s.L.Run.result "(row 300): " && s.L.Run.model_only > 0) "%s" s.L.Run.result);
  test "scope.hooks_refused" (fun () ->
      let h, get = L.Cover.recorder () in
      let s = run_sc ~hooks:[ h ] (Lazy.force sc_t) in
      let rows, v = get () in
      all
        [ req (s.L.Run.exit_code = 2 && s.L.Run.result = "RESULT scope=D ERROR: coverage hooks are not run in a scope run (H.10)") "%s" s.L.Run.result;
          req (rows = [] && v = None) "the hook ran: %d rows, verdict %s" (List.length rows)
            (match v with Some v -> L.Cover.verdict_to_string v | None -> "none") ]);
  test "scope.never_full_result_text" (fun () ->
      let full_texts = [ "RESULT 0 mismatches"; "RESULT MISMATCH"; "RESULT ERROR"; "RESULT INVALID"; "RESULT MODEL-ONLY" ] in
      let bad = ref [] in
      List.iter
        (fun faults ->
           let s = run_sc ~faults:(fs faults) (Lazy.force sc_t) in
           if s.L.Run.exit_code = 0 || List.exists (fun l -> List.exists (fun p -> has_prefix p l) full_texts) (out_lines ()) then
             bad := sp "[%s] exit %d %s" (String.concat " " faults) s.L.Run.exit_code s.L.Run.result :: !bad)
        [ []; [ "flip:core0_y:0@300" ]; [ "model-x:core0.X@300" ]; [ "model-invalid" ]; [ "model-invalid@300" ]; [ "map-drop:core0.T" ] ];
      req (!bad = []) "%s" (String.concat "; " !bad));
  (* ---- the self-check of a scope run *)
  test "scope.selfcheck.left_out_rows_optional" (fun () ->
      let m = drop_rows L.Mapping.default ld in
      let rtl = L.Model_rtl.create ~build:w4w5 ~mapping:m () in
      let p = L.Run.selfcheck_scope (Some L.Scope.d) ~rtl ~mapping:m ~build:w4w5 in
      let full = L.Run.selfcheck ~rtl ~mapping:m ~build:w4w5 in
      let unm = List.filter (has_prefix "item-unmapped ") full in
      (* W7-R4M (ruling W7-141 (A)), corrected expectation, measured in docs/plans/w7-r4m/raw/j2-20261213202228.txt: the
         full self-check also reports the 3 derive rows mon.<n>.hold, whose term core<n>.INIT_HOLD (in L_D) has no row *)
      let dt = List.filter (fun x -> not (has_prefix "item-unmapped " x)) full in
      let dt_want =
        List.sort compare
          (List.map (fun n -> Printf.sprintf "derive-term mon.%d.hold: term core%d.INIT_HOLD has no mapping row" n n) [ 0; 1; 2 ])
      in
      all
        [ req (p = []) "scope problems: %s" (probs_text p);
          req (List.length unm = 168 && List.sort compare dt = dt_want) "full self-check: %d problems, %d item-unmapped, others: %s"
            (List.length full) (List.length unm) (probs_text dt);
          req (L.Run.selfcheck_scope None ~rtl ~mapping:m ~build:w4w5 = full) "selfcheck_scope None differs from selfcheck" ]);
  test "scope.selfcheck.run_without_left_out_rows" (fun () ->
      let m = drop_rows L.Mapping.default ld in
      let s = run_sc ~mapping:m (Lazy.force sc_t) in
      let full = run_sc ~scope:None ~mapping:m (Lazy.force sc_t) in
      all
        [ req (s.L.Run.exit_code = 5 && s.L.Run.selfcheck = []) "%s (self-check %s)" s.L.Run.result (probs_text s.L.Run.selfcheck);
          req (full.L.Run.exit_code = 2) "control (full run): %s" full.L.Run.result ]);
  test "scope.selfcheck.left_out_nodes_not_resolved" (fun () ->
      let m = set_row (set_row L.Mapping.default "CYCLE" (L.Mapping.Node "chip_cycle_nope")) "pad.uio_oe" (L.Mapping.Node "uio_oe_nope") in
      let rtl = L.Model_rtl.create ~build:w4w5 ~mapping:L.Mapping.default () in
      let p = L.Run.selfcheck_scope (Some L.Scope.d) ~rtl ~mapping:m ~build:w4w5 in
      let full = L.Run.selfcheck ~rtl ~mapping:m ~build:w4w5 in
      all
        [ req (not (has_problem p "node-unresolved CYCLE" || has_problem p "node-unresolved pad.uio_oe")) "scope problems: %s" (probs_text p);
          req (has_problem p "register-unmapped chip_cycle") "(d) unchanged: no register-unmapped chip_cycle in %s" (probs_text p);
          req (has_problem full "node-unresolved CYCLE" && has_problem full "node-unresolved pad.uio_oe") "control: %s" (probs_text full) ]);
  test "scope.selfcheck.compared_rows_required" (fun () ->
      let m = L.Mapping.default in
      let m = drop_rows m [ "core0.T" ] in
      let m = set_row m "core0.Y" (L.Mapping.Node "core0_yy") in
      let m = set_row m "core1.TXF" (L.Mapping.Fifo ("core1_txq_<k>", "core1_txf_rd")) in
      let m = { m with L.Mapping.rows = m.L.Mapping.rows @ [ ("CYCLE", L.Mapping.Node "chip_cycle"); ("core0.BOGUS", L.Mapping.Node "core0_x") ] } in
      let rtl = L.Model_rtl.create ~build:w4w5 ~mapping:L.Mapping.default () in
      let p = L.Run.selfcheck_scope (Some L.Scope.d) ~rtl ~mapping:m ~build:w4w5 in
      all
        (List.map
           (fun sub -> req (has_problem p sub) "no %S in %s" sub (probs_text p))
           [ "item-unmapped core0.T"; "node-unresolved core0.Y"; "node-unresolved core1.TXF"; "item-duplicate CYCLE"; "item-unknown core0.BOGUS" ]));
  (* ---- never fired (README H.6, ruling 13) *)
  let nf name ?(stop = false) faults code want =
    test ("nf." ^ name) (fun () ->
        let s = run_sc ~scope:None ~stop ~faults:(fs faults) (Lazy.force sc_t) in
        req (s.L.Run.exit_code = code && (s.L.Run.result = want || (String.length want > 0 && want.[String.length want - 1] = '*'
                                                                      && has_prefix (String.sub want 0 (String.length want - 1)) s.L.Run.result)))
          "%s: exit %d %S, want exit %d %S" (String.concat " " faults) s.L.Run.exit_code s.L.Run.result code want)
  in
  let nfw spec item lo h = sp "RESULT ERROR: row %d: fault %s never fired: %s is not in the export list (rule 9) the fault sees in any of its rows %d-%d" h spec item lo h in
  let last = 617 in
  test "nf.scenario_rows" (fun () -> req (Lazy.force n_sc = last + 1) "the scenario has %d rows, these tests assume %d" (Lazy.force n_sc) (last + 1));
  nf "dup_absent_fifo_entry" [ "model-dup:core0.TXF.6@300" ] 2 (nfw "model-dup:core0.TXF.6@300" "core0.TXF.6" 300 300);
  nf "x_absent" [ "model-x:core0.BOGUS@300-310" ] 2 (nfw "model-x:core0.BOGUS@300-310" "core0.BOGUS" 300 310);
  nf "set_absent" [ "model-set:core0.TXF.5:7@290-" ] 2 (nfw "model-set:core0.TXF.5:7@290-" "core0.TXF.5" 290 last);
  nf "drop_absent_every_row" [ "model-drop:core9.X" ] 2 (nfw "model-drop:core9.X" "core9.X" 0 last);
  nf "rename_absent" [ "model-rename:core0.NOPE:core0.NOPE2@300" ] 2 (nfw "model-rename:core0.NOPE:core0.NOPE2@300" "core0.NOPE" 300 300);
  nf "dup_value_absent" [ "model-dup:core2.RXF.0:5@400-410" ] 2 (nfw "model-dup:core2.RXF.0:5@400-410" "core2.RXF.0" 400 410);
  nf "range_end_clipped" [ "model-x:core0.BOGUS@600-100000" ] 2 (nfw "model-x:core0.BOGUS@600-100000" "core0.BOGUS" 600 last);
  (* the entries core0.TXF.0/1 exist from the second push (row 263) to the mid-run reset (row 315) *)
  nf "fired_somewhere_in_range" [ "model-set:core0.TXF.1:8738" ] 0 "RESULT 0 mismatches (*";
  (* the rows whose export (after the row) holds core0.TXF.0 (= 0x1111): one contiguous run, computed from the model *)
  let txf0 =
    lazy
      (let t = Lazy.force sc_t in
       let s = M.create ~build:t.St.build () in
       let ex = Array.map (fun (r : St.row) -> ignore (M.step s ~rst:(r.St.rst <> St.Run) ~v:r.St.v ?op:r.St.op ()); M.export s) t.St.rows in
       List.filter (fun k -> List.mem_assoc "core0.TXF.0" ex.(k)) (List.init (Array.length ex) Fun.id))
  in
  let edge_case name pick =
    test ("nf." ^ name) (fun () ->
        match Lazy.force txf0 with
        | [] -> Error "core0.TXF.0 is in no row of the scenario"
        | rows ->
          let first = List.hd rows and last = List.nth rows (List.length rows - 1) in
          let spec = pick first last in
          let s = run_sc ~scope:None ~faults:(fs [ spec ]) (Lazy.force sc_t) in
          req (last - first + 1 = List.length rows && s.L.Run.exit_code = 0) "core0.TXF.0 in rows %d-%d (%d rows); %s: %s" first last (List.length rows) spec s.L.Run.result)
  in
  edge_case "fired_in_first_row_only" (fun _ last -> sp "model-set:core0.TXF.0:4369@%d-%d" last (last + 50));
  edge_case "fired_in_last_row_only" (fun first _ -> sp "model-set:core0.TXF.0:4369@%d-%d" (first - 50) first);
  nf "fired_in_model_only_rows" [ "model-invalid@270-"; "model-dup:core0.TXF.1:5@280-290" ] 4 "RESULT MODEL-ONLY from cycle *";
  nf "present_item_unchanged_value" [ "model-x:core1.DOUT@500" ] 0 "RESULT 0 mismatches (*";
  nf "add_exempt" [ "model-add:core0.SPARE:0@300" ] 2 "RESULT ERROR: row 300: export list (rule 9): extra name core0.SPARE*";
  nf "other_error_in_row_wins" [ "model-x:core0.X@300"; "model-dup:core0.TXF.6@300" ] 2 "RESULT ERROR: row 300: X in core0.X*";
  nf "earlier_error_wins" [ "model-x:core0.X@299"; "model-dup:core0.TXF.6@300" ] 2 "RESULT ERROR: row 299: X in core0.X*";
  (* core1.LEARN.VALID since W6-C4 (core0.LEARN.VALID is compared; J0 NEW-T) *)
  nf "invalid_in_row_wins" [ "model-set:core1.LEARN.VALID:1@300"; "model-x:core0.BOGUS@300" ] 3 "RESULT INVALID: row 300: *";
  nf "first_named_plus_more" [ "model-x:core0.BOGUS@300"; "model-drop:core1.NOPE@300" ] 2 (nfw "model-x:core0.BOGUS@300" "core0.BOGUS" 300 300 ^ " (+1 more)");
  nf "earliest_row_first" [ "model-x:core0.BOGUS@305"; "model-drop:core1.NOPE@300" ] 2 (nfw "model-drop:core1.NOPE@300" "core1.NOPE" 300 300);
  nf "run_stopped_earlier" ~stop:true [ "flip:core0_y:0@290"; "model-x:core0.BOGUS@300" ] 1 "RESULT MISMATCH (first at row 290*";
  nf "mismatch_before_kept" [ "flip:core0_y:0@290"; "model-x:core0.BOGUS@300" ] 2 (nfw "model-x:core0.BOGUS@300" "core0.BOGUS" 300 300);
  (* the export a fault receives is the model's after the faults listed before it (README H.6); in MODEL-ONLY rows the
     added name is not a rule 9 error. Added after the red run (shown red by the mutants nf-raw-export, nf-final-export). *)
  nf "sees_earlier_faults" [ "model-invalid@280-"; "model-add:core0.SPARE:1@290"; "model-set:core0.SPARE:2@290" ] 4 "RESULT MODEL-ONLY from cycle *";
  nf "order_matters" [ "model-invalid@280-"; "model-set:core0.SPARE:2@290"; "model-add:core0.SPARE:1@290" ] 2 (nfw "model-set:core0.SPARE:2@290" "core0.SPARE" 290 290);
  test "nf.stop_row_block" (fun () ->
      let s = run_sc ~scope:None ~faults:(fs [ "model-dup:core0.TXF.6@300"; "flip:core0_y:0@300" ]) (Lazy.force sc_t) in
      all
        [ req (s.L.Run.exit_code = 2 && contains s.L.Run.result "never fired") "%s" s.L.Run.result;
          req (not (any_line "FIRST-MISMATCH")) "a FIRST-MISMATCH block was printed";
          req (List.exists (fun l -> has_prefix "STOP-ROW row=300 " l && contains l "verdict=ERROR") (out_lines ())) "no STOP-ROW line for row 300";
          req (List.exists (fun l -> has_prefix "  DIFF row=300 " l && contains l "item=core0.Y ") (out_lines ())) "no DIFF line for core0.Y";
          req (s.L.Run.mismatch_cycles = 0 && s.L.Run.compared = 300) "mismatch_cycles %d compared %d" s.L.Run.mismatch_cycles s.L.Run.compared ]);
  test "nf.mismatch_before_kept_block" (fun () ->
      let s = run_sc ~scope:None ~faults:(fs [ "flip:core0_y:0@290"; "model-x:core0.BOGUS@300" ]) (Lazy.force sc_t) in
      req (s.L.Run.mismatch_cycles = 1 && s.L.Run.first_mismatch = Some (290, [ "core0.Y" ]) && any_line "FIRST-MISMATCH row=290 ")
        "mismatch_cycles %d, first %s" s.L.Run.mismatch_cycles (first_items s));
  (* ---- the register-array FIFO form (MAPPING.md section 3) *)
  test "fifo.default_rows_register_form" (fun () ->
      let m = L.Mapping.default in
      all
        (List.concat_map
           (fun n ->
              List.map
                (fun (f, l) ->
                   let want = L.Mapping.Fifo (sp "core%d_%s_mem_<k>" n l, sp "core%d_%s_rd" n l) in
                   req (L.Mapping.find m (sp "core%d.%s" n f) = Some want) "core%d.%s: %s" n f
                     (match L.Mapping.find m (sp "core%d.%s" n f) with Some s -> L.Mapping.src_to_string s | None -> "none"))
                [ ("TXF", "txf"); ("RXF", "rxf") ])
           [ 0; 1; 2 ]));
  test "fifo.default_internal_rows" (fun () ->
      let names = List.map fst L.Mapping.default.L.Mapping.internal in
      req (names = [ "prog_sram_0_standin_mem"; "prog_sram_1_standin_mem"; "prog_sram_2_standin_mem"; "core0_stalling"; "core1_stalling"; "core2_stalling" ])
        "internal rows %s" (String.concat " " names));
  test "fifo.helpers" (fun () ->
      let f = L.Mapping.Fifo ("core0_txf_mem_<k>", "core0_txf_rd") in
      all
        [ req (L.Mapping.reg_array "core0_txf_mem_<k>" = Some "core0_txf_mem_") "reg_array of the pattern";
          req (L.Mapping.reg_array "core0_txf_mem" = None && L.Mapping.reg_array "core0_txf_mem_3" = None) "reg_array of a memory or a register";
          req (L.Mapping.reg_array_name "core2_rxf_mem_<k>" 5 = "core2_rxf_mem_5" && L.Mapping.reg_array_name "core0_txf_mem" 5 = "core0_txf_mem") "reg_array_name";
          req (L.Mapping.nodes_d ~depth:8 f = List.init 8 (sp "core0_txf_mem_%d") @ [ "core0_txf_rd" ]) "nodes_d depth 8: %s"
            (String.concat " " (L.Mapping.nodes_d ~depth:8 f));
          req (L.Mapping.nodes_d ~depth:6 f = List.init 6 (sp "core0_txf_mem_%d") @ [ "core0_txf_rd" ]) "nodes_d depth 6";
          req (L.Mapping.nodes_d ~depth:8 (L.Mapping.Fifo ("m", "r")) = [ "m"; "r" ]) "nodes_d memory form";
          req (L.Mapping.nodes_d ~depth:8 (L.Mapping.Node "core0_x") = [ "core0_x" ]) "nodes_d node";
          req (L.Mapping.nodes f = [ "core0_txf_mem_<k>"; "core0_txf_rd" ]) "nodes keeps the row's names" ]);
  test "fifo.mapping_text_roundtrip" (fun () ->
      let txt = L.Mapping.to_string L.Mapping.default in
      req (contains txt "\ncore1.RXF fifo core1_rxf_mem_<k> core1_rxf_rd\n" && L.Mapping.of_string txt = L.Mapping.default) "text form");
  let bad name txt = test ("fifo.reject." ^ name) (fun () ->
      match L.Mapping.of_string txt with _ -> Error "accepted" | exception Failure m -> req (contains m "line 2") "message %S" m) in
  bad "k_not_suffix" "# x\ncore0.TXF fifo core0_txf_<k>_mem core0_txf_rd\n";
  bad "k_twice" "# x\ncore0.TXF fifo core0_<k>_mem_<k> core0_txf_rd\n";
  bad "k_without_underscore" "# x\ncore0.TXF fifo core0_txf_mem<k> core0_txf_rd\n";
  bad "k_in_rd" "# x\ncore0.TXF fifo core0_txf_mem_<k> core0_txf_rd_<k>\n";
  bad "k_in_node" "# x\ncore0.X node core0_x_<k>\n";
  bad "k_in_signed" "# x\nLATCH.ERR signed chip_latch_err_<k>\n";
  bad "k_in_internal" "# x\ninternal core0_m_<k> a reason that is long enough\n";
  bad "k_in_input" "# x\ninput M ext_<k>\n";
  test "fifo.model_rtl_registers" (fun () ->
      let rtl = L.Model_rtl.create ~build:w4w5 ~mapping:L.Mapping.default () in
      let r = rtl.L.Rtl.registers in
      let regs = List.concat_map (fun n -> List.concat_map (fun f -> List.init 8 (sp "core%d_%s_mem_%d" n f)) [ "txf"; "rxf" ]) [ 0; 1; 2 ] in
      all
        [ req (List.for_all (fun x -> List.mem x r) regs) "missing: %s" (String.concat " " (List.filter (fun x -> not (List.mem x r)) regs));
          req (not (List.exists (fun x -> contains x "<k>" || x = "core0_txf_mem_8" || x = "core0_txf_mem") r)) "pattern or extra names in %s"
            (String.concat " " (List.filter (fun x -> contains x "txf_mem") r));
          req (List.for_all (fun x -> List.mem x r) [ "core0_stalling"; "core1_stalling"; "core2_stalling" ]) "no stalling registers";
          req (List.for_all rtl.L.Rtl.resolves regs) "the registers do not resolve";
          req (rtl.L.Rtl.mem_size "core0_txf_mem_<k>" = Some 8) "mem_size of the pattern" ]);
  test "fifo.model_rtl_build_depth" (fun () ->
      let b6 = { w4w5 with M.fifo_depth = 6 } in
      let rtl = L.Model_rtl.create ~build:b6 ~mapping:L.Mapping.default () in
      let fifo_regs = List.filter (fun x -> contains x "_txf_mem_" || contains x "_rxf_mem_") rtl.L.Rtl.registers in
      all
        [ req (List.length fifo_regs = 36 && not (List.mem "core0_txf_mem_6" fifo_regs)) "%d FIFO registers: %s" (List.length fifo_regs) (String.concat " " fifo_regs);
          req (L.Run.selfcheck ~rtl ~mapping:L.Mapping.default ~build:b6 = []) "self-check with FIFO_DEPTH 6: %s"
            (probs_text (L.Run.selfcheck ~rtl ~mapping:L.Mapping.default ~build:b6)) ]);
  (* FIFO_DEPTH of the register-array form is the RTL side's build: the stimulus's unless an rtl-build fault changes it
     (README H.5 6, H.6 (b)(d), MAPPING.md 3, amended after the run green1; written before the code change). A model side
     built with another depth is then a PARAM mismatch, as with the memory form (existing case f-rtl-build-fifo6,
     calibration P1/P2); PARAM and PARAM2 are left out by scope D, so a scope run sees only the FIFO comparisons, which
     must agree under the side's own modulus. *)
  let b6 = { w4w5 with M.fifo_depth = 6 } in
  test "fifo.rtl_build_depth6_full" (fun () ->
      let s = run_sc ~scope:None ~faults:(fs [ "rtl-build:fifo_depth=6" ]) (Lazy.force sc_t) in
      all
        [ req (s.L.Run.selfcheck = []) "self-check: %s" (probs_text s.L.Run.selfcheck);
          req (s.L.Run.exit_code = 1 && has_prefix "RESULT MISMATCH" s.L.Run.result) "%s" s.L.Run.result;
          req (match s.L.Run.first_mismatch with Some (_, l) -> List.mem "PARAM" l | None -> false) "first mismatch %s"
            (match s.L.Run.first_mismatch with Some (k, l) -> sp "row %d: %s" k (String.concat "," l) | None -> "none") ]);
  test "fifo.rtl_build_depth6_scope" (fun () ->
      let s = run_sc ~faults:(fs [ "rtl-build:fifo_depth=6" ]) (Lazy.force sc_t) in
      req (s.L.Run.exit_code = 5 && s.L.Run.selfcheck = []) "%s (self-check %s; first mismatch %s)" s.L.Run.result (probs_text s.L.Run.selfcheck)
        (match s.L.Run.first_mismatch with Some (k, l) -> sp "row %d: %s" k (String.concat "," l) | None -> "none"));
  test "fifo.rtl_build_depth8_on_6_scope" (fun () ->
      let t = Lazy.force sc_t in
      let t6 = { t with St.build = { t.St.build with M.fifo_depth = 6 } } in
      let s = run_sc ~faults:(fs [ "rtl-build:fifo_depth=8" ]) t6 in
      req (s.L.Run.exit_code = 5 && s.L.Run.selfcheck = []) "%s (self-check %s; first mismatch %s)" s.L.Run.result (probs_text s.L.Run.selfcheck)
        (match s.L.Run.first_mismatch with Some (k, l) -> sp "row %d: %s" k (String.concat "," l) | None -> "none"));
  test "fifo.rtl_build_selfcheck" (fun () ->
      let rtl6 = L.Model_rtl.create ~build:b6 ~mapping:L.Mapping.default () in
      let rtl8 = L.Model_rtl.create ~build:w4w5 ~mapping:L.Mapping.default () in
      let p6 = L.Run.selfcheck_scope ~faults:(fs [ "rtl-build:fifo_depth=6" ]) None ~rtl:rtl6 ~mapping:L.Mapping.default ~build:w4w5 in
      let p8 = L.Run.selfcheck_scope ~faults:(fs [ "rtl-build:fifo_depth=8" ]) None ~rtl:rtl8 ~mapping:L.Mapping.default ~build:b6 in
      all [ req (p6 = []) "depth 6 side, rtl-build 6, build 8: %s" (probs_text p6); req (p8 = []) "depth 8 side, rtl-build 8, build 6: %s" (probs_text p8) ]);
  (* without an rtl-build fault the stimulus's (here: the --build's) FIFO_DEPTH registers are required, as for Cyclesim *)
  test "fifo.depth_stimulus_without_rtl_build" (fun () ->
      let rtl6 = L.Model_rtl.create ~build:b6 ~mapping:L.Mapping.default () in
      let rtl8 = L.Model_rtl.create ~build:w4w5 ~mapping:L.Mapping.default () in
      let p6 = L.Run.selfcheck ~rtl:rtl6 ~mapping:L.Mapping.default ~build:w4w5 in
      let p8 = L.Run.selfcheck ~rtl:rtl8 ~mapping:L.Mapping.default ~build:b6 in
      all
        [ req (has_problem p6 "node-unresolved core0.TXF: core0_txf_mem_6 does not resolve" && has_problem p6 "core2_rxf_mem_7 does not resolve")
            "depth 6 side, build 8: %s" (probs_text p6);
          req (has_problem p8 "register-unmapped core0_txf_mem_6" && has_problem p8 "register-unmapped core2_rxf_mem_7") "depth 8 side, build 6: %s"
            (probs_text p8) ]);
  test "fifo.selfcheck_names_registers" (fun () ->
      let rtl = L.Model_rtl.create ~build:w4w5 ~mapping:L.Mapping.default () in
      let rtl' = { rtl with L.Rtl.resolves = (fun n -> n <> "core2_rxf_mem_7" && rtl.L.Rtl.resolves n) } in
      let p = L.Run.selfcheck ~rtl:rtl' ~mapping:L.Mapping.default ~build:w4w5 in
      let rtl'' = { rtl with L.Rtl.registers = rtl.L.Rtl.registers @ [ "core2_rxf_mem_8" ] } in
      let p2 = L.Run.selfcheck ~rtl:rtl'' ~mapping:L.Mapping.default ~build:w4w5 in
      all
        [ req (has_problem p "node-unresolved core2.RXF: core2_rxf_mem_7") "a missing storage register: %s" (probs_text p);
          req (p2 = [ "register-unmapped core2_rxf_mem_8: an RTL register or memory named by no mapping row and not internal" ]) "a ninth register: %s"
            (probs_text p2) ]);
  (* the storage word that holds entry j is register MEM_<(rd + j) mod FIFO_DEPTH>; rd as the side reports it *)
  test "fifo.entry_slot" (fun () ->
      let t = Lazy.force sc_t in
      let rd = ref None in
      let wrap (r : L.Rtl.t) =
        let row = ref 0 in
        { r with
          L.Rtl.apply = (fun ~row:k ~rst ~first ~m ~op -> row := k; r.L.Rtl.apply ~row:k ~rst ~first ~m ~op);
          read_post = (fun n -> let v = r.L.Rtl.read_post n in if n = "core0_txf_rd" && !row = 300 then rd := v; v) }
      in
      let _ = run_sc ~scope:None ~wrap t in
      match !rd with
      | None -> Error "core0_txf_rd was not read at row 300"
      | Some p ->
        let run_flip j = run_sc ~scope:None ~faults:(fs [ sp "flip:core0_txf_mem_%d:0@300" ((p + j) mod 8) ]) t in
        let s0 = run_flip 0 and s1 = run_flip 1 and s2 = run_flip 2 in
        all
          [ req (s0.L.Run.first_mismatch = Some (300, [ "core0.TXF.0" ])) "rd %d: flip of register %d: %s (first %s)" p p s0.L.Run.result (first_items s0);
            req (s1.L.Run.first_mismatch = Some (300, [ "core0.TXF.1" ])) "rd %d: flip of register %d: %s (first %s)" p ((p + 1) mod 8) s1.L.Run.result (first_items s1);
            req (s2.L.Run.exit_code = 0) "rd %d: flip of register %d (outside COUNT 2): %s" p ((p + 2) mod 8) s2.L.Run.result ]);
  test "fifo.fault_on_the_pattern_name" (fun () ->
      let s = run_sc ~scope:None ~faults:(fs [ "flip:core0_txf_mem_<k>:0@300" ]) (Lazy.force sc_t) in
      req (s.L.Run.first_mismatch = Some (300, [ "core0.TXF.0"; "core0.TXF.1" ])) "%s (first %s)" s.L.Run.result (first_items s));
  test "fifo.memory_form_still_read" (fun () ->
      let m = L.Mapping.default in
      let m =
        List.fold_left (fun m (n, f) -> set_row m (sp "core%d.%s" n f) (L.Mapping.Fifo (sp "core%d_%s_mem" n (String.lowercase_ascii f), sp "core%d_%s_rd" n (String.lowercase_ascii f))))
          m [ (0, "TXF"); (0, "RXF"); (1, "TXF"); (1, "RXF"); (2, "TXF"); (2, "RXF") ]
      in
      let s = run_sc ~scope:None ~mapping:m (Lazy.force sc_t) in
      let s2 = run_sc ~scope:None ~mapping:m ~faults:(fs [ "fifo-tail:0:TXF" ]) (Lazy.force sc_t) in
      all
        [ req (s.L.Run.exit_code = 0 && s.L.Run.selfcheck = []) "%s" s.L.Run.result;
          req (s2.L.Run.exit_code = 1 && (match s2.L.Run.first_mismatch with Some (_, i) -> List.mem "core0.TXF.0" i | None -> false)) "fifo-tail: %s" s2.L.Run.result ]);
  (* ---- core<n>_stalling *)
  test "stalling.model_rtl_register" (fun () ->
      let t = stall_stim () in
      let rtl = L.Model_rtl.create ~seed:1 ~build:t.St.build ~mapping:L.Mapping.default () in
      let own = M.create ~build:t.St.build () in
      let bad = ref [] and ones = ref 0 in
      Array.iteri
        (fun k (r : St.row) ->
           rtl.L.Rtl.apply ~row:k ~rst:r.St.rst ~first:(St.first_of_block t k) ~m:r.St.v ~op:r.St.op;
           ignore (M.step own ~rst:(r.St.rst <> St.Run) ~v:r.St.v ?op:r.St.op ());
           rtl.L.Rtl.edge ();
           for c = 0 to 2 do
             let want = if own.M.cores.(c).M.stalling then 1 else 0 in
             if want = 1 then incr ones;
             if rtl.L.Rtl.read_post (sp "core%d_stalling" c) <> Some want then bad := sp "row %d core%d" k c :: !bad
           done)
        t.St.rows;
      all
        [ req (!ones > 0) "no row in which a core stalls";
          req (!bad = []) "core<n>_stalling differs from the model's stalling bit: %s" (String.concat ", " (List.rev !bad)) ]);
  test "stalling.selfcheck_internal" (fun () ->
      let rtl = L.Model_rtl.create ~build:w4w5 ~mapping:L.Mapping.default () in
      let m = { L.Mapping.default with L.Mapping.internal = List.filter (fun (n, _) -> n <> "core1_stalling") L.Mapping.default.L.Mapping.internal } in
      let rtl_m = L.Model_rtl.create ~build:w4w5 ~mapping:m () in
      all
        [ req (L.Run.selfcheck ~rtl ~mapping:L.Mapping.default ~build:w4w5 = []) "default: %s" (probs_text (L.Run.selfcheck ~rtl ~mapping:L.Mapping.default ~build:w4w5));
          req (has_problem (L.Run.selfcheck ~rtl ~mapping:m ~build:w4w5) "register-unmapped core1_stalling") "the adapter of the default mapping against a mapping without the row";
          req (not (List.mem "core1_stalling" rtl_m.L.Rtl.registers)) "the adapter presents core1_stalling without an internal row" ]);
  test "stalling.run_green_and_fault_unseen" (fun () ->
      let t = stall_stim () in
      let s = run_sc ~scope:None t in
      let s2 = run_sc ~scope:None ~faults:(fs [ "flip:core0_stalling:0@270" ]) t in
      all [ req (s.L.Run.exit_code = 0) "%s" s.L.Run.result; req (s2.L.Run.exit_code = 0) "an internal register is not compared: %s" s2.L.Run.result ]);
  (* ---- the Cyclesim side on the chip boundary as hw/rtl builds it (W4-D D2: FIFO registers, stalling) *)
  test "cyclesim.d2_fifo_registers" (fun () ->
      let rtl = Lockstep_cyclesim.Cs_side.boundary ~mapping:L.Mapping.default () in
      let regs = List.concat_map (fun n -> List.concat_map (fun f -> List.init 8 (sp "core%d_%s_mem_%d" n f)) [ "txf"; "rxf" ]) [ 0; 1; 2 ] in
      let p = L.Run.selfcheck ~rtl ~mapping:L.Mapping.default ~build:w4w5 in
      let fifo_probs =
        List.filter (fun x -> contains x "xf_mem" || contains x "_stalling" || contains x ".TXF" || contains x ".RXF" || contains x "xf_rd") p
      in
      all
        [ req (List.for_all (fun x -> List.mem x rtl.L.Rtl.registers) regs) "registers missing: %s"
            (String.concat " " (List.filter (fun x -> not (List.mem x rtl.L.Rtl.registers)) regs));
          req (fifo_probs = []) "self-check problems of the FIFO rows or the stalling registers: %s" (probs_text fifo_probs);
          req (rtl.L.Rtl.mem_size "core0_txf_mem_<k>" = Some 8 && rtl.L.Rtl.mem_size "core2_rxf_mem_<k>" = Some 8) "mem_size of the pattern";
          req (rtl.L.Rtl.read_mem "core1_rxf_mem_<k>" 5 = rtl.L.Rtl.read_post "core1_rxf_mem_5" && rtl.L.Rtl.read_mem "core1_rxf_mem_<k>" 5 <> None
               && rtl.L.Rtl.read_mem "core1_rxf_mem_<k>" 8 = None) "read_mem of the pattern" ]);
  (* ---- W4 chip V2 round 1 (2026-11-21, role 乙, docs/plans/w4-chip-v2/; main-session ruling 12): --rtl cyclesim is the
     W4-G G2 boundary (hw/README.md 16.9.5, 16.11), the default mapping names its prog<n>_* ports and has no input const0
     row; Stubs.Boundary stays reachable as --rtl cyclesim-g1. Written before the code (README H.6, MAPPING.md). *)
  test "mapping.prog_port_rows" (fun () ->
      let m = L.Mapping.default in
      let want =
        List.concat_map
          (fun n -> List.map (fun f -> (sp "port.%d.%s" n f, L.Mapping.Node (sp "prog%d_%s" n (String.lowercase_ascii f)))) [ "MEN"; "WEN"; "REN"; "ADDR"; "DIN" ])
          [ 0; 1; 2 ]
      in
      let bad = List.filter (fun (i, s) -> L.Mapping.find m i <> Some s) want in
      all
        [ req (bad = []) "port rows not prog<n>_*: %s" (String.concat " " (List.map fst bad));
          req (m.L.Mapping.inputs.L.Mapping.zeros = []) "input const0 %s" (String.concat " " m.L.Mapping.inputs.L.Mapping.zeros);
          req (not (contains (L.Mapping.to_string m) "input const0")) "the printed mapping has an input const0 row" ]);
  test "cyclesim.g2_boundary_ports" (fun () ->
      let rtl = Lockstep_cyclesim.Cs_side.boundary ~mapping:L.Mapping.default () in
      let ins = rtl.L.Rtl.input_ports in
      req
        (List.for_all (fun p -> List.mem p ins) [ "rst_sync_n"; "ext"; "op_valid"; "op_type"; "op_addr"; "op_data" ]
         && not (List.mem "trace" ins || List.mem "frame" ins))
        "input ports [%s]" (String.concat " " ins));
  (* after run r1 (raw/r1-20261121101509.txt, MAPPING.md section 4 item 5): the default table's self-check on the G2
     chip had exactly the 102 node-unresolved problems of the W4-F items (the engine was a stub). Expectations corrected
     by the engine V2 (2026-11-21, docs/plans/w4-f-v2/README.md 1.2): at an engine pin (W4-F, 174f833 and later) the 34
     items of every core have RTL registers and item 5 is retired, so the default table has no problem, no engine item
     may be const0, and a table with the engine rows const0 has 102 const0-not-allowed and 102 register-unmapped *)
  let w4f_items = List.concat_map (fun n -> List.map (sp "core%d.%s" n) L.Mapping.w4f_core_items) [ 0; 1; 2 ] in
  let w4f_const0 (m : L.Mapping.t) =
    { m with L.Mapping.rows = List.map (fun (i, s) -> if List.mem i w4f_items then (i, L.Mapping.Const0) else (i, s)) m.L.Mapping.rows }
  in
  test "mapping.const0_allowed_w4f" (fun () ->
      let a = L.Mapping.const0_allowed w4w5 in
      let c0 = List.filter (fun (_, s) -> s = L.Mapping.Const0) L.Mapping.default.L.Mapping.rows in
      all
        [ req (List.length L.Mapping.w4f_core_items = 34 && not (List.exists a w4f_items)) "item 5 retired: %d names, allowed: %s"
            (List.length L.Mapping.w4f_core_items) (String.concat " " (List.filter a w4f_items));
          req (List.for_all (fun i -> List.mem i L.Mapping.post_items) w4f_items) "an item 5 name is not an export item";
          req (not (List.exists (fun i -> List.mem i w4f_items) (List.map fst c0))) "the default maps a W4-F item const0";
          req (not (a "core0.ACC" || a "core0.TICKP" || a "core1.MODE" || a "core2.X" || a "EVT")) "item 5 too wide" ]);
  test "cyclesim.g2_selfcheck_w4f" (fun () ->
      let rtl = Lockstep_cyclesim.Cs_side.boundary ~mapping:L.Mapping.default () in
      let p = L.Run.selfcheck ~rtl ~mapping:L.Mapping.default ~build:w4w5 in
      req (p = []) "%d problems, want 0 (engine pin): %s" (List.length p) (probs_text p));
  test "cyclesim.g2_selfcheck_pass_w4f_const0" (fun () ->
      let m = w4f_const0 L.Mapping.default in
      let rtl = Lockstep_cyclesim.Cs_side.boundary ~mapping:m () in
      let p = L.Run.selfcheck ~rtl ~mapping:m ~build:w4w5 in
      let c0 = List.map (fun i -> "const0-not-allowed " ^ i ^ ":") w4f_items in
      let regs = List.concat_map (fun i -> match L.Mapping.find L.Mapping.default i with Some s -> L.Mapping.nodes s | None -> [ "(no row) " ^ i ]) w4f_items in
      let is_c0 x = List.exists (fun w -> has_prefix w x) c0 in
      let unmapped_of x r = has_prefix ("register-unmapped " ^ r ^ ":") x || (has_prefix "register-unmapped " x && contains x ("$" ^ r ^ ":")) in
      let is_reg x = List.exists (unmapped_of x) regs in
      let other = List.filter (fun x -> not (is_c0 x || is_reg x)) p in
      all
        [ req (List.length p = 204) "%d problems, want 204" (List.length p);
          req (other = []) "problems other than the engine rows and registers: %s" (probs_text other);
          req (List.for_all (fun w -> List.exists (has_prefix w) p) c0) "an engine row is not const0-not-allowed";
          req (List.for_all (fun r -> List.exists (fun x -> unmapped_of x r) p) regs) "engine registers not register-unmapped: %s (first register-unmapped problems: %s)"
            (String.concat " " (List.filteri (fun k _ -> k < 4) (List.filter (fun r -> not (List.exists (fun x -> unmapped_of x r) p)) regs)))
            (probs_text (List.filteri (fun k _ -> k < 3) (List.filter (has_prefix "register-unmapped ") p))) ]);
  (* engine V2 (2026-11-21, docs/plans/w4-f-v2/README.md 1.2; written before the code): item 5 retired; the default's
     const0 rows are lists 1, 2, 4 only (59), and on the boundary at an engine pin each of the 102 engine registers is a
     register of the side named by the default row of its item *)
  test "mapping.const0_engine_retired" (fun () ->
      let a = L.Mapping.const0_allowed w4w5 in
      let c0 = List.filter_map (fun (i, s) -> if s = L.Mapping.Const0 then Some i else None) L.Mapping.default.L.Mapping.rows in
      let allowed = List.filter a w4f_items in
      all
        [ (* 59 -> 47 after W6-C1 (W定2; J1 NEW-T "47 const0 rows in the default, want 59") *)
          (* 47 -> 44 after W6-C4 (core0.LEARN.* bound; J0 NEW-T) *)
          req (List.length c0 = 44) "%d const0 rows in the default, want 44" (List.length c0);
          req (List.for_all a c0) "a default const0 row is not on the closed list";
          req (not (List.exists (fun i -> List.mem i w4f_items) c0)) "an engine item is const0 in the default";
          req (allowed = []) "engine items still allowed const0: %s" (String.concat " " allowed) ]);
  test "cyclesim.engine_registers_mapped" (fun () ->
      let rtl = Lockstep_cyclesim.Cs_side.boundary ~mapping:L.Mapping.default () in
      let bad =
        List.filter_map
          (fun i ->
             match L.Mapping.find L.Mapping.default i with
             | Some (L.Mapping.Node n) ->
               if n <> sp "core%c_%s" i.[4] (String.lowercase_ascii (String.map (fun c -> if c = '.' then '_' else c) (String.sub i 6 (String.length i - 6))))
               then Some (sp "%s: default row node %s is not the default name" i n)
               else if not (List.mem n rtl.L.Rtl.registers) then Some (sp "%s: %s is not a register of the cyclesim side" i n)
               else None
             | Some s -> Some (sp "%s: default row %s, want node" i (L.Mapping.src_to_string s))
             | None -> Some (sp "%s: no default row" i))
          w4f_items
      in
      all
        [ req (List.length w4f_items = 102) "%d engine items, want 102" (List.length w4f_items);
          req (bad = []) "%d of 102: %s" (List.length bad) (String.concat "; " (List.filteri (fun k _ -> k < 8) bad)) ]);
  test "cyclesim.g1_wrapper_kept" (fun () ->
      let rtl = Lockstep_cyclesim.Cs_side.boundary_g1 ~mapping:L.Mapping.default () in
      let ins = rtl.L.Rtl.input_ports in
      let p = L.Run.selfcheck ~rtl ~mapping:L.Mapping.default ~build:w4w5 in
      all
        [ req (List.mem "trace" ins && List.mem "frame" ins && not (List.mem "op_valid" ins)) "input ports [%s]" (String.concat " " ins);
          req (List.exists (has_prefix "input-unresolved OP") p) "no input-unresolved OP problem: %s" (probs_text p) ]);
  (* W4-J (2026-11-22, ruling 39; tools/lockstep/tests/harness/run-tests.sh map-noop.txt): the skeleton cases' "side
     without OP ports" without Stubs.Boundary: the --rtl cyclesim boundary with the default table's input OP row on
     names that are no port. Same expectation as cyclesim.g1_wrapper_kept on the self-check. *)
  test "cyclesim.no_op_mapping" (fun () ->
      let m = L.Mapping.default in
      let noop = { m with L.Mapping.inputs = { m.L.Mapping.inputs with L.Mapping.op = Some ("no_op_valid", "no_op_type", "no_op_addr", "no_op_data") } } in
      let rtl = Lockstep_cyclesim.Cs_side.boundary ~mapping:noop () in
      let ins = rtl.L.Rtl.input_ports in
      let p = L.Run.selfcheck ~rtl ~mapping:noop ~build:w4w5 in
      all
        [ req (List.mem "op_valid" ins && not (List.mem "no_op_valid" ins)) "input ports [%s]" (String.concat " " ins);
          req (List.exists (has_prefix "input-unresolved OP") p) "no input-unresolved OP problem: %s" (probs_text p) ])

(* ------------------------------------------------------------------ W4 checker fixes (2026-11-21, role 乙)
   Written before the code, from README H.6 "Refused faults" and H.7 (commit fc7f99f; main-session rulings 18 and 19 of
   2026-11-21, after role 丁's findings CS-SC-RB6 and FAS-T6-MEM6 in docs/plans/w4-c-scope-bad/README.md). Tests named
   chk.*; the controls (faults that must NOT be refused) are shown red by docs/plans/w4-checker-fixes/mutants.sh. *)

let refused_rtl_build = "fault rtl-build:fifo_depth=6: rtl-build is for --rtl model only (README H.6); the cyclesim side is not rebuilt"
let refused_node spec node side = sp "fault %s: %s is not a node of the %s side; it would never act (README H.6)" spec node side
let counts_zero = "COUNTS compared_cycles=0 model_only_cycles=0 items_total=0 items_per_cycle_min=0 items_per_cycle_max=0 dout_compares=0 mismatch_cycles=0"

(* a run of [rtl] wrapped by [faults] (mapping: the default after the mapping faults), output in [quiet] *)
let run_side ?scope ?(hooks = []) ~faults (rtl : L.Rtl.t) (t : St.t) =
  let m' = L.Fault.apply_mapping faults L.Mapping.default in
  let rtl = L.Fault.wrap faults ~mapping:m' rtl in
  quiet := [];
  L.Run.run ?scope
    { L.Run.rtl; mapping = m'; faults; stop_at_first = false; context = 4; hooks; label = "unit"; out = (fun l -> quiet := l :: !quiet) }
    t

(* Run.refusal as Run.run would call it: the side wrapped by the faults, the comparator's mapping *)
let refusal_of ~faults (rtl : L.Rtl.t) =
  let m' = L.Fault.apply_mapping faults L.Mapping.default in
  L.Run.refusal ~rtl:(L.Fault.wrap faults ~mapping:m' rtl) ~mapping:m' faults

let opt_text = function Some s -> s | None -> "None"

(* the shape of a refused run (README H.6, H.7): LOCKSTEP line(s), no SELFCHECK line, COUNTS all 0, the RESULT line *)
let refused_shape ?(scope = false) (s : L.Run.summary) want =
  let pre = if scope then "RESULT scope=D ERROR: " else "RESULT ERROR: " in
  let counts = if scope then counts_zero ^ " scope=D left_out_items=168 left_out_compares=0" else counts_zero in
  let ls = out_lines () in
  all
    [ req (s.L.Run.result = pre ^ want && s.L.Run.exit_code = 2) "result %S exit %d, want %S exit 2" s.L.Run.result s.L.Run.exit_code (pre ^ want);
      req (last_line () = pre ^ want) "last line %S" (last_line ());
      req (lines_with "SELFCHECK" = []) "SELFCHECK lines printed: %s" (String.concat " | " (lines_with "SELFCHECK"));
      req (lines_with "COUNTS " = [ counts ]) "COUNTS lines %s" (String.concat " | " (lines_with "COUNTS "));
      req (List.for_all (fun l -> has_prefix "LOCKSTEP " l || has_prefix "COUNTS " l || l = pre ^ want) ls) "other lines: %s"
        (String.concat " | " (List.filter (fun l -> not (has_prefix "LOCKSTEP " l || has_prefix "COUNTS " l || l = pre ^ want)) ls));
      req (lines_with "LOCKSTEP " <> []) "no LOCKSTEP line";
      req (s.L.Run.compared = 0 && s.L.Run.mismatch_cycles = 0 && s.L.Run.selfcheck = [] && s.L.Run.first_mismatch = None) "summary counts";
      req (match s.L.Run.verdict with L.Cover.Error e -> e = want | _ -> false) "verdict %s" (L.Cover.verdict_to_string s.L.Run.verdict) ]

let chk_tests () =
  let short = lazy (St.of_string (text good_rows)) in
  let sc_t = lazy (scenario ()) in
  let cs = lazy (Lockstep_cyclesim.Cs_side.boundary ~mapping:L.Mapping.default ()) in
  let model ?(build = w4w5) () = L.Model_rtl.create ~seed:1 ~build ~mapping:L.Mapping.default () in
  let b6 = { w4w5 with M.fifo_depth = 6 } in
  (* ---- ruling 18: rtl-build on the Cyclesim side *)
  test "chk.cs_rtl_build_refused_run" (fun () ->
      let s = run_side ~faults:(fs [ "rtl-build:fifo_depth=6" ]) (Lockstep_cyclesim.Cs_side.boundary ~mapping:L.Mapping.default ()) (Lazy.force short) in
      refused_shape s refused_rtl_build);
  test "chk.cs_rtl_build_refused_scope" (fun () ->
      let s =
        run_side ~scope:L.Scope.d ~faults:(fs [ "rtl-build:fifo_depth=6" ]) (Lockstep_cyclesim.Cs_side.boundary ~mapping:L.Mapping.default ())
          (Lazy.force short)
      in
      refused_shape ~scope:true s refused_rtl_build);
  test "chk.cs_rtl_build_refusal_fn" (fun () ->
      let r = refusal_of ~faults:(fs [ "rtl-build:fifo_depth=6" ]) (Lazy.force cs) in
      let r2 = refusal_of ~faults:(fs [ "rtl-build:init_rtl=0" ]) (Lazy.force cs) in
      let r0 = refusal_of ~faults:[] (Lazy.force cs) in
      all
        [ req (r = Some refused_rtl_build) "fifo_depth: %s" (opt_text r);
          req (r2 = Some "fault rtl-build:init_rtl=0: rtl-build is for --rtl model only (README H.6); the cyclesim side is not rebuilt") "init_rtl: %s" (opt_text r2);
          req (r0 = None) "no fault: %s" (opt_text r0) ]);
  (* control: other sides are rebuilt by their makers (the adapter; a side made from a model with Fault.rtl_build) *)
  test "chk.rtl_build_other_sides_accepted" (fun () ->
      let f = fs [ "rtl-build:fifo_depth=6" ] in
      let m6 = model ~build:b6 () in
      let r_model = refusal_of ~faults:f m6 in
      let r_cal = refusal_of ~faults:f { m6 with L.Rtl.side = "calibration-standin" } in
      let r_bench = refusal_of ~faults:f { m6 with L.Rtl.side = "bench" } in
      let s = run_sc ~scope:None ~faults:f (Lazy.force sc_t) in
      all
        [ req (r_model = None && r_cal = None && r_bench = None) "refused: model %s, calibration-standin %s, bench %s" (opt_text r_model) (opt_text r_cal) (opt_text r_bench);
          req (s.L.Run.exit_code = 1 && s.L.Run.selfcheck = []) "the model side with rtl-build:fifo_depth=6: %s" s.L.Run.result ]);
  (* ---- ruling 19: a read fault on a node the RTL side does not have *)
  test "chk.node_mem6_refused_scope" (fun () ->
      let spec = "flip:core1_txf_mem_6:0@300" in
      let s = run_sc ~faults:(fs [ "rtl-build:fifo_depth=6"; spec ]) (Lazy.force sc_t) in
      refused_shape ~scope:true s (refused_node spec "core1_txf_mem_6" "model"));
  test "chk.node_mem6_refused_full" (fun () ->
      let spec = "flip:core1_txf_mem_6:0@300" in
      let s = run_sc ~scope:None ~faults:(fs [ "rtl-build:fifo_depth=6"; spec ]) (Lazy.force sc_t) in
      refused_shape s (refused_node spec "core1_txf_mem_6" "model"));
  test "chk.node_add_set_refused" (fun () ->
      let sa = run_sc ~scope:None ~faults:(fs [ "add:core0_bogus:1" ]) (Lazy.force sc_t) in
      let ra = refused_shape sa (refused_node "add:core0_bogus:1" "core0_bogus" "model") in
      let ss = run_sc ~scope:None ~faults:(fs [ "set:core0_bogus:5@10" ]) (Lazy.force sc_t) in
      let rs = refused_shape ss (refused_node "set:core0_bogus:5@10" "core0_bogus" "model") in
      all [ ra; rs ]);
  test "chk.node_present_accepted" (fun () ->
      let m6 = model ~build:b6 () and m8 = model () in
      let none f rtl = let r = refusal_of ~faults:(fs f) rtl in req (r = None) "%s refused: %s" (String.concat " " f) (opt_text r) in
      all
        [ none [ "rtl-build:fifo_depth=6"; "flip:core1_txf_mem_5:0@300" ] m6;
          none [ "flip:core1_txf_mem_7:0@300" ] m8;
          none [ "flip:core0_x:0" ] m8;
          none [ "set:chip_cycle:0@280" ] m8;
          none [ "flip:uo_out_lo:2@330" ] m8;
          none [ "flip:core0_issue:0@300" ] m8;
          none [ "flip:core0_txf_mem_<k>:0@300" ] m8;
          none [ "flip:core0_stalling:0@270" ] m8;
          none [ "flip:prog_sram_0_standin_dout:0@300" ] m8;
          none [ "add:core1_acc:256@300-" ] m8;
          (* an input port of the side (README H.6 (i): "the input ports included"; added after R1) *)
          (match m8.L.Rtl.input_ports with
           | p :: _ -> none [ sp "flip:%s:0@300" p ] m8
           | [] -> Error "the model side has no input port") ]);
  test "chk.node_extra_reg_refused" (fun () ->
      let m8 = model () in
      let r = refusal_of ~faults:(fs [ "extra-reg:core0_bogus"; "flip:core0_bogus:0" ]) m8 in
      let r0 = refusal_of ~faults:(fs [ "extra-reg:core0_bogus" ]) m8 in
      all
        [ req (r = Some (refused_node "flip:core0_bogus:0" "core0_bogus" "model")) "flip on the extra register: %s" (opt_text r);
          req (r0 = None) "extra-reg alone: %s" (opt_text r0) ]);
  test "chk.node_cyclesim" (fun () ->
      let c = Lazy.force cs in
      let r_pat = refusal_of ~faults:(fs [ "flip:core0_txf_mem_<k>:0@300" ]) c in
      let r_reg = refusal_of ~faults:(fs [ "flip:core0_txf_mem_3:0@300" ]) c in
      let r_bad = refusal_of ~faults:(fs [ "flip:core0_bogus_q:0" ]) c in
      let r_badpat = refusal_of ~faults:(fs [ "flip:core0_bogus_<k>:0" ]) c in
      all
        [ req (r_pat = None) "the register-array pattern of a fifo row: %s" (opt_text r_pat);
          req (r_reg = None) "a FIFO register of the D2 boundary: %s" (opt_text r_reg);
          req (r_bad = Some (refused_node "flip:core0_bogus_q:0" "core0_bogus_q" "cyclesim")) "a name the side does not have: %s" (opt_text r_bad);
          req (r_badpat = Some (refused_node "flip:core0_bogus_<k>:0" "core0_bogus_<k>" "cyclesim")) "a pattern of no fifo row: %s" (opt_text r_badpat) ]);
  test "chk.refusal_order" (fun () ->
      let c = Lazy.force cs in
      let r1 = refusal_of ~faults:(fs [ "flip:core0_bogus_q:0"; "rtl-build:fifo_depth=6" ]) c in
      let r2 = refusal_of ~faults:(fs [ "rtl-build:fifo_depth=6"; "flip:core0_bogus_q:0" ]) c in
      let r3 = refusal_of ~faults:(fs [ "flip:core0_x:0"; "set:core0_nope:1"; "add:core0_nope2:1" ]) (model ()) in
      all
        [ req (r1 = Some (refused_node "flip:core0_bogus_q:0" "core0_bogus_q" "cyclesim")) "flip first: %s" (opt_text r1);
          req (r2 = Some refused_rtl_build) "rtl-build first: %s" (opt_text r2);
          req (r3 = Some (refused_node "set:core0_nope:1" "core0_nope" "model")) "the first refused of three: %s" (opt_text r3) ]);
  (* the refusal comes before the beyond-the-stimulus check; a beyond fault on a real node keeps its own message *)
  test "chk.refusal_before_beyond" (fun () ->
      let t = Lazy.force sc_t in
      let n = Array.length t.St.rows in
      let spec = sp "flip:core0_bogus:0@%d" (n + 10) in
      let s = run_sc ~scope:None ~faults:(fs [ spec ]) t in
      let r = refused_shape s (refused_node spec "core0_bogus" "model") in
      let spec2 = sp "flip:core0_x:0@%d" (n + 10) in
      let s2 = run_sc ~scope:None ~faults:(fs [ spec2 ]) t in
      all
        [ r;
          req (s2.L.Run.result = sp "RESULT ERROR: fault %s: row %d is beyond the stimulus (%d rows); it would never fire" spec2 (n + 10) n) "beyond: %s"
            s2.L.Run.result ]);
  test "chk.refused_no_hooks" (fun () ->
      let h, get = L.Cover.recorder () in
      let s = run_sc ~scope:None ~hooks:[ h ] ~faults:(fs [ "flip:core0_bogus:0" ]) (Lazy.force sc_t) in
      let rows, v = get () in
      all
        [ req (s.L.Run.exit_code = 2) "%s" s.L.Run.result;
          req (rows = [] && v = None) "the hook saw %d rows, verdict %s" (List.length rows) (match v with Some v -> L.Cover.verdict_to_string v | None -> "none") ]);
  (* in a scope run with hooks the fault refusal comes first (before the hooks refusal of H.10 item 5) *)
  test "chk.refused_before_scope_hooks" (fun () ->
      let h, _ = L.Cover.recorder () in
      let spec = "flip:core0_bogus:0" in
      let s = run_sc ~hooks:[ h ] ~faults:(fs [ spec ]) (Lazy.force sc_t) in
      req (s.L.Run.result = "RESULT scope=D ERROR: " ^ refused_node spec "core0_bogus" "model") "%s" s.L.Run.result)
(* ------------------------------------------------------------------ W4 checker fixes 2 (2026-11-21, role 乙)
   Written before the fix, from README H.2, H.6 and H.7 as changed by docs/plans/w4-checker-fixes-2 (main-session
   rulings 37 and 38). The red run is on the interface stub: Stim.t and the Cyclesim side take a preset and ignore it. *)

(* the first row whose model outputs are invalid, with its counter, from a model stepped here (not by Run) *)
let first_invalid (t : St.t) =
  let s = M.create ~build:t.St.build () in
  let rec go k =
    if k >= Array.length t.St.rows then None
    else
      let r = t.St.rows.(k) in
      let c = s.M.counter in
      let o = M.step s ~rst:(r.St.rst <> St.Run) ~v:r.St.v ?op:r.St.op () in
      if not o.M.valid then Some (k, c) else go (k + 1)
  in
  go 0

let build_line = "build fifo_depth=8 pkt_hw=0b111 latch_present=1 shd_present=0b001 init_rtl=1 follow_rtl=0 rec_depth_log2=9"

(* a stimulus text with [pre] lines between the build line and "rows N", and [post] lines after the row lines *)
let ptext ?(pre = []) ?(post = []) rows =
  String.concat "\n" ([ "lockstep stimulus 1"; "source unit test"; "period 20"; build_line ] @ pre @ [ sp "rows %d" (List.length rows) ] @ rows @ post) ^ "\n"

let parses s = match St.of_string s with _ -> true | exception St.Bad _ -> false
let checks t = match St.check t with () -> true | exception St.Bad _ -> false
let opt_hex = function Some x -> sp "0x%X" x | None -> "None"
let opts_hex l = String.concat "," (List.map opt_hex l)

let chk2_tests () =
  let he = lazy (L.Conv.of_modelrun (fx "hosterr.txt")) in
  let mo_prefix = "RESULT MODEL-ONLY from cycle 263 (row 266): " in
  let herr_words = " (host error in row 265, cycle 262: pre items compared, export X); " in
  let r rst = { St.rst; v = 0; op = None } in
  (* D2-D4 (ruling 37): c and K are the first model-only row's *)
  test "chk2.mo_first_row_hosterr" (fun () ->
      let t = Lazy.force he in
      let fi = first_invalid t in
      let s = run_model t in
      all
        [ req (fi = Some (266, 263) && Array.length t.St.rows = 303) "the test's own model: first invalid row %s, %d rows (want row 266, cycle 263, 303 rows)"
            (match fi with Some (k, c) -> sp "%d cycle %d" k c | None -> "none") (Array.length t.St.rows);
          req (s.L.Run.exit_code = 4 && has_prefix mo_prefix s.L.Run.result) "%s" s.L.Run.result;
          req (contains s.L.Run.result herr_words) "no %S in %s" herr_words s.L.Run.result;
          req (String.ends_with ~suffix:"; 266 cycles compared, 37 model-only" s.L.Run.result && s.L.Run.compared = 266 && s.L.Run.model_only = 37) "%s" s.L.Run.result;
          req (last_line () = s.L.Run.result) "last line %S" (last_line ()) ]);
  test "chk2.mo_first_row_scope" (fun () ->
      let s = run_sc (Lazy.force he) in
      let want = "RESULT scope=D MODEL-ONLY from cycle 263 (row 266): " in
      req (s.L.Run.exit_code = 4 && has_prefix want s.L.Run.result && contains s.L.Run.result herr_words) "%s" s.L.Run.result);
  test "chk2.mo_first_row_two_blocks" (fun () ->
      let t = Lazy.force he in
      let t' = { t with St.rows = Array.append t.St.rows (Array.of_list ([ r St.Low; r St.Sync; r St.Sync ] @ List.init 20 (fun _ -> r St.Run))) } in
      St.check t';
      let s = run_model t' in
      req
        (s.L.Run.exit_code = 4 && has_prefix mo_prefix s.L.Run.result && contains s.L.Run.result herr_words
         && String.ends_with ~suffix:"; 289 cycles compared, 37 model-only" s.L.Run.result)
        "%s" s.L.Run.result);
  (* the erroneous write in the last row before a chip reset: no model-only row follows it; a later model-invalid
     segment is the first model-only row and is not given that row's host-error words *)
  test "chk2.mo_herr_not_named_after_reset" (fun () ->
      let t = Lazy.force he in
      let rows = Array.append (Array.sub t.St.rows 0 266) (Array.of_list ([ r St.Low; r St.Sync; r St.Sync ] @ List.init 30 (fun _ -> r St.Run))) in
      let t' = { t with St.rows = rows } in
      St.check t';
      let s = run_model ~faults:[ fx_spec "model-invalid@290-" ] t' in
      req
        (s.L.Run.exit_code = 4
         && has_prefix "RESULT MODEL-ONLY from cycle " s.L.Run.result
         && contains s.L.Run.result "(row 290): model outputs treated as invalid (fault model-invalid); 290 cycles compared, 9 model-only"
         && not (contains s.L.Run.result "host error"))
        "%s" s.L.Run.result);
  test "chk2.mo_model_invalid_no_herr_words" (fun () ->
      let s = run_model ~faults:[ fx_spec "model-invalid@300" ] (scenario ()) in
      req (contains s.L.Run.result "(row 300): model outputs treated as invalid (fault model-invalid); " && not (contains s.L.Run.result "host error")) "%s"
        s.L.Run.result);
  (* ruling 38: the stimulus line dout_preset (H.2) *)
  test "chk2.stim_preset_parse" (fun () ->
      let p l = match St.of_string (ptext ~pre:[ l ] good_rows) with t -> t.St.dout_preset | exception St.Bad m -> failwith m in
      let got = List.map p [ "dout_preset C701"; "dout_preset FFFF"; "dout_preset 0500"; "dout_preset 0000"; "dout_preset c701" ] in
      let t = St.of_string (ptext ~pre:[ "dout_preset C701" ] good_rows) in
      all
        [ req (got = [ Some 0xC701; Some 0xFFFF; Some 0x0500; Some 0; Some 0xC701 ]) "%s" (opts_hex got);
          req (Array.length t.St.rows = 7 && t.St.build = w4w5 && t.St.sources = [ "unit test" ]) "the rest of the stimulus" ]);
  test "chk2.stim_preset_absent" (fun () ->
      let t = St.of_string (text good_rows) in
      req (t.St.dout_preset = None && not (contains (St.to_string t) "dout_preset")) "%s" (opt_hex t.St.dout_preset));
  test "chk2.stim_preset_roundtrip" (fun () ->
      let t = St.of_string (ptext ~pre:[ "dout_preset C701" ] good_rows) in
      let s = St.to_string t in
      all
        [ req (contains s ("\n" ^ build_line ^ "\ndout_preset C701\nrows 7\n")) "text form %S" s;
          req (St.of_string s = t) "of_string (to_string t) <> t";
          req (contains (St.to_string { t with St.dout_preset = Some 0x500 }) "\ndout_preset 0500\nrows 7\n") "0x500 not written as 0500" ]);
  test "chk2.stim_preset_rejects" (fun () ->
      let bad =
        [ [ "dout_preset 701" ]; [ "dout_preset 1C701" ]; [ "dout_preset C70G" ]; [ "dout_preset" ]; [ "dout_preset C701 0500" ]; [ "dout_preset 0xC7" ];
          [ "dout_preset C701"; "dout_preset C701" ] ]
      in
      let accepted = List.filter (fun pre -> parses (ptext ~pre good_rows)) bad in
      let t = St.of_string (text good_rows) in
      all
        [ req (accepted = []) "accepted: %s" (String.concat " | " (List.map (String.concat "; ") accepted));
          req (not (parses (ptext ~post:[ "dout_preset C701" ] good_rows))) "accepted after the row lines";
          req (not (checks { t with St.dout_preset = Some 0x10000 }) && not (checks { t with St.dout_preset = Some (-1) })) "check accepts a preset outside 0..0xFFFF";
          req (checks { t with St.dout_preset = Some 0xFFFF } && checks { t with St.dout_preset = Some 0 }) "check refuses 0 or 0xFFFF" ]);
  test "chk2.builder_preset" (fun () ->
      let mk ?dout_preset () = let b = B.create ?dout_preset () in B.reset b; B.idle b 3; B.to_stim b in
      let a = mk ~dout_preset:0x0500 () and n = mk () in
      req (a.St.dout_preset = Some 0x0500 && n.St.dout_preset = None && a.St.rows = n.St.rows) "%s / %s" (opt_hex a.St.dout_preset) (opt_hex n.St.dout_preset));
  test "chk2.conv_no_preset" (fun () ->
      let t = Lazy.force he in
      req (t.St.dout_preset = None) "%s" (opt_hex t.St.dout_preset));
  (* H.6: the Cyclesim side's stand-in DOUT registers hold the preset at power-up; the memories as without it *)
  test "chk2.cyclesim_preset" (fun () ->
      let regs = List.init 3 (sp "prog_sram_%d_standin_dout") in
      let mk ?dout_preset () = Lockstep_cyclesim.Cs_side.boundary ?dout_preset ~mapping:L.Mapping.default () in
      let p = mk ~dout_preset:0xC701 () and q = mk () in
      let g1 = Lockstep_cyclesim.Cs_side.boundary_g1 ~dout_preset:0x0500 ~mapping:L.Mapping.default () in
      let pu (rtl : L.Rtl.t) = List.map rtl.L.Rtl.read_post regs in
      let mems (rtl : L.Rtl.t) = List.init 3 (fun n -> List.init 32 (fun a -> rtl.L.Rtl.read_mem (sp "prog_sram_%d_standin_mem" n) a)) in
      let want d = List.init 3 (fun _ -> Some d) in
      let pu_p = pu p and pu_q = pu q and pu_g1 = pu g1 in
      let mp = mems p and mq = mems q in
      p.L.Rtl.apply ~row:0 ~rst:St.Low ~first:true ~m:0 ~op:None;
      let r0 = List.map p.L.Rtl.read_pre regs in
      all
        [ req (pu_p = want 0xC701) "boundary: power-up %s" (opts_hex pu_p);
          req (pu_g1 = want 0x0500) "boundary_g1: power-up %s" (opts_hex pu_g1);
          req (List.for_all Option.is_some pu_q && pu_q <> want 0xC701) "without a preset: %s" (opts_hex pu_q);
          req (mp = mq && List.for_all (List.for_all Option.is_some) mp) "the memories differ from the side without a preset";
          req (r0 = want 0xC701) "after the apply of reset row 0 (Cyclesim.reset): %s" (opts_hex r0) ]);
  (* H.7: the LOCKSTEP line *)
  test "chk2.lockstep_line_preset" (fun () ->
      let t = St.of_string (text good_rows) in
      let _ = run_model { t with St.dout_preset = Some 0xC701 } in
      let l1 = line_with "LOCKSTEP " in
      let _ = run_model t in
      let l2 = line_with "LOCKSTEP " in
      let _ = run_sc { t with St.dout_preset = Some 0x0500 } in
      let l3 = line_with "LOCKSTEP " in
      all
        [ req (String.ends_with ~suffix:" faults=none dout_preset=C701" l1) "%S" l1;
          req (not (contains l2 "dout_preset")) "%S" l2;
          req (contains l3 " faults=none dout_preset=0500 scope=D ") "%S" l3 ])


(* ------------------------------------------------------------------ W6-C1: 定3 lifted for core0 (W定2) *)

(* W6-C1 (role 乙, 2026-12-01; docs/plans/w6-c1/README.md sections 2 and 3.1, written before the mapping change). Plan
   W6 W定2 lifts the W4 decision 定3 together with the shadow unit of W6-B1: core0.SHD.<v>.K/Y/A are bound to the
   registers core0_shd_<v>_k, _y, _a (hw/README-shadow.md section 5) and may not be const0; core1's and core2's SHD.*
   and LEARN.* stay const0 and asserted 0 (README H.5 rule 14); core0.LEARN.* stay const0 and asserted 0, and core0 in
   SHADOW with LEARN = 1 and CHECK <> 0 stays INVALID, until W6-B2 builds LEARN (ruling W6-15; isa L7611-L7613,
   L7649-L7650 at s13-w5a: LEARN acts only with SHADOW, LEARN = 1 and CHECK[v] = 1). The tests marked "guard" hold on
   the W4 rule too; their red record is the stated bad implementation "定3 dropped entirely" (README 3.1). *)
let w6c1_tests () =
  let d = L.Mapping.default in
  let shd0 =
    List.concat_map (fun v -> List.map (fun (f, n) -> (sp "core0.SHD.%d.%s" v f, sp "core0_shd_%d_%s" v n)) [ ("K", "k"); ("Y", "y"); ("A", "a") ]) [ 0; 1; 2; 3 ]
  in
  let held12 =
    List.concat_map
      (fun c -> List.concat_map (fun v -> List.map (sp "core%d.SHD.%d.%s" c v) [ "K"; "Y"; "A" ]) [ 0; 1; 2; 3 ] @ List.map (sp "core%d.LEARN.%s" c) [ "LVL"; "VALID"; "REQ" ])
      [ 1; 2 ]
  in
  let learn0 = List.map (sp "core0.LEARN.%s") [ "LVL"; "VALID"; "REQ" ] in
  let src_text i = match L.Mapping.find d i with Some s -> L.Mapping.src_to_string s | None -> "no row" in
  test "w6c1.core0_shd_bound" (fun () ->
      let wrong = List.filter (fun (i, n) -> L.Mapping.find d i <> Some (L.Mapping.Node n)) shd0 in
      req (wrong = []) "%d of the 12 core0.SHD rows are not bound to core0_shd_<v>_k/_y/_a: %s" (List.length wrong)
        (String.concat "; " (List.map (fun (i, _) -> i ^ " " ^ src_text i) wrong)));
  test "w6c1.core0_shd_not_const0" (fun () ->
      let allowed = List.filter (fun (i, _) -> L.Mapping.const0_allowed w4w5 i) shd0 in
      req (allowed = []) "core0.SHD items still on the const0 list: %s" (String.concat " " (List.map fst allowed)));
  test "w6c1.const0_count_47" (fun () ->
      let c0 = List.filter (fun (_, s) -> s = L.Mapping.Const0) d.L.Mapping.rows in
      (* 47 -> 44 after W6-C4: the W4 59 without the 12 core0.SHD rows and the 3 core0.LEARN rows (J0 NEW-T) *)
      req (List.length c0 = 44) "%d const0 rows in the default table, want 44 (the W4 59 without the 12 core0.SHD and the 3 core0.LEARN rows)" (List.length c0));
  test "w6c1.selfcheck_core0_shd_const0_refused" (fun () ->
      (* the W4 rows kept for core0.SHD: the self-check refuses each of the 12 (const0-not-allowed) *)
      let m = { d with L.Mapping.rows = List.map (fun (i, s) -> if List.mem_assoc i shd0 then (i, L.Mapping.Const0) else (i, s)) d.L.Mapping.rows } in
      let rtl = L.Model_rtl.create ~seed:1 ~build:w4w5 ~mapping:m () in
      let p = L.Run.selfcheck ~rtl ~mapping:m ~build:w4w5 in
      let c0 = List.filter (has_prefix "const0-not-allowed core0.SHD.") p in
      req (List.length c0 = 12) "%d const0-not-allowed core0.SHD problems, want 12 (all problems: %s)" (List.length c0) (probs_text p));
  test "w6c1.core12_and_learn0_const0" (fun () ->
      (* guard *)
      (* W6-C4: core0.LEARN.* is bound to core0_learn_* and off the const0 list (J0 NEW-T); core1/core2 unchanged *)
      let not_c0 = List.filter (fun i -> L.Mapping.find d i <> Some L.Mapping.Const0) held12 in
      let not_allowed = List.filter (fun i -> not (L.Mapping.const0_allowed w4w5 i)) held12 in
      let l0_c0 = List.filter (fun i -> L.Mapping.find d i = Some L.Mapping.Const0 || L.Mapping.const0_allowed w4w5 i) learn0 in
      all
        [ req (List.length held12 = 30) "%d core1/core2 SHD/LEARN items, want 30" (List.length held12);
          req (not_c0 = []) "rows not const0: %s" (String.concat "; " (List.map (fun i -> i ^ " " ^ src_text i) not_c0));
          req (not_allowed = []) "not on the const0 list: %s" (String.concat " " not_allowed);
          req (l0_c0 = []) "core0.LEARN rows const0 or allowed const0: %s" (String.concat "; " (List.map (fun i -> i ^ " " ^ src_text i) l0_c0)) ]);
  let base = M.export (fresh w4w5) in
  let set_ex l kvs = List.map (fun (n, f) -> match List.assoc_opt n kvs with Some v -> (n, M.V v) | None -> (n, f)) l in
  let d3 l = L.Compare.d3_violation l in
  test "w6c1.d3_core0_shadow_allowed" (fun () ->
      let none what kvs = let l = set_ex base kvs in req (d3 l = None) "%s: %s" what (Option.value ~default:"" (d3 l)) in
      all
        [ none "SHADOW and CHECK = 0x1" [ ("core0.MODE", 1); ("core0.CFG.0x18", 0x01) ];
          none "SHADOW and CHECK = 0xF" [ ("core0.MODE", 1); ("core0.CFG.0x18", 0x0F) ];
          none "core0.SHD.0 LEVEL(1), A = 5" [ ("core0.MODE", 1); ("core0.CFG.0x18", 0x01); ("core0.SHD.0.K", 3); ("core0.SHD.0.Y", 1); ("core0.SHD.0.A", 5) ];
          none "core0.SHD.3.A = 511 (saturated, isa L7302)" [ ("core0.SHD.3.A", 511) ];
          none "core0.SHD.2.K = ICLAIM" [ ("core0.MODE", 1); ("core0.CFG.0x18", 0x04); ("core0.SHD.2.K", 7) ];
          none "SHADOW, LEARN = 1, CHECK = 0" [ ("core0.MODE", 1); ("core0.CFG.0x18", 0x10) ];
          none "DRIVE, LEARN = 1, CHECK = 0xF" [ ("core0.MODE", 0); ("core0.CFG.0x18", 0x1F) ] ]);
  test "w6c1.d3_still_invalid" (fun () ->
      (* guard *)
      let some what kvs = req (d3 (set_ex base kvs) <> None) "%s: no violation" what in
      let none what kvs = let l = set_ex base kvs in req (d3 l = None) "%s: %s" what (Option.value ~default:"" (d3 l)) in
      all
        [ some "core1.SHD.0.K = 1" [ ("core1.SHD.0.K", 1) ];
          some "core2.SHD.3.A = 1" [ ("core2.SHD.3.A", 1) ];
          some "core1.LEARN.VALID = 1" [ ("core1.LEARN.VALID", 1) ];
          some "core2.LEARN.REQ = 1" [ ("core2.LEARN.REQ", 1) ];
          (* W6-C4: core0.LEARN.* and SHADOW with LEARN and CHECK are compared since W6-B2 (J0 NEW-T): no violation *)
          none "core0.LEARN.LVL = 1 (compared since W6-C4)" [ ("core0.LEARN.LVL", 1) ];
          none "core0.LEARN.VALID = 1 (compared since W6-C4)" [ ("core0.LEARN.VALID", 1) ];
          none "core0.LEARN.REQ = 1 (compared since W6-C4)" [ ("core0.LEARN.REQ", 1) ];
          none "SHADOW, LEARN = 1, CHECK = 0x1 (compared since W6-C4)" [ ("core0.MODE", 1); ("core0.CFG.0x18", 0x11) ];
          none "SHADOW, LEARN = 1, CHECK = 0x8 (compared since W6-C4)" [ ("core0.MODE", 1); ("core0.CFG.0x18", 0x18) ];
          some "core1.SHD.2.Y = 1 while core0 is SHADOW with CHECK = 0x1" [ ("core0.MODE", 1); ("core0.CFG.0x18", 0x01); ("core1.SHD.2.Y", 1) ];
          some "core2.LEARN.LVL = 1 with core0.SHD.0.K = 3" [ ("core0.SHD.0.K", 3); ("core2.LEARN.LVL", 1) ] ]);
  test "w6c1.d3_message_prefix" (fun () ->
      (* guard: the INVALID reason keeps the prefix that README H.7 and the scope tests read *)
      let m = Option.value ~default:"<none>" (d3 (set_ex base [ ("core2.SHD.1.A", 5) ])) in
      req (has_prefix "定3: core2.SHD.1.A" m) "reason %S" m)


(* ------------------------------------------------------------------ W6-C4: core0's LEARN registers compared (W6-B2) *)

(* W6-C4 (role 乙, 2026-12-01; docs/plans/w6-c4/README.md section 2, written before the mapping change). W6-B2 built
   LEARN on core0 (hw/README-shadow.md sections 5 and 9: registers core0_learn_lvl, _valid, _req; ruling W6-27):
   core0.LEARN.LVL, .VALID and .REQ are bound to those registers and may not be const0 on a core with a shadow unit;
   a row with core0 in SHADOW, LEARN = 1 and CHECK <> 0 is compared like every other row (isa L7611-L7613, L7649-L7650
   at s13-w5a: LEARN acts only then). core1's and core2's SHD.* and LEARN.* stay const0 and asserted 0 at SHD_PRESENT
   0b001 (W定2). At 0b111 the closed list holds no SHD or LEARN item of any core (isa 8.2.3); the harness builds no 0b111
   side. Tests marked "guard" hold before the change too; their red record is the stated bad implementation "rule 14
   dropped entirely" (README 2.3). *)
let w6c4_tests () =
  let d = L.Mapping.default in
  let learn0 = List.map (fun (f, n) -> (sp "core0.LEARN.%s" f, sp "core0_learn_%s" n)) [ ("LVL", "lvl"); ("VALID", "valid"); ("REQ", "req") ] in
  let learn12 = List.concat_map (fun c -> List.map (sp "core%d.LEARN.%s" c) [ "LVL"; "VALID"; "REQ" ]) [ 1; 2 ] in
  let shd12 = List.concat_map (fun c -> List.concat_map (fun v -> List.map (sp "core%d.SHD.%d.%s" c v) [ "K"; "Y"; "A" ]) [ 0; 1; 2; 3 ]) [ 1; 2 ] in
  let src_text i = match L.Mapping.find d i with Some s -> L.Mapping.src_to_string s | None -> "no row" in
  test "w6c4.core0_learn_bound" (fun () ->
      let wrong = List.filter (fun (i, n) -> L.Mapping.find d i <> Some (L.Mapping.Node n)) learn0 in
      req (wrong = []) "%d of the 3 core0.LEARN rows are not bound to core0_learn_lvl/_valid/_req: %s" (List.length wrong)
        (String.concat "; " (List.map (fun (i, _) -> i ^ " " ^ src_text i) wrong)));
  test "w6c4.core0_learn_not_const0" (fun () ->
      let allowed = List.filter (fun (i, _) -> L.Mapping.const0_allowed w4w5 i) learn0 in
      req (allowed = []) "core0.LEARN items still on the const0 list at 0b001: %s" (String.concat " " (List.map fst allowed)));
  test "w6c4.const0_count_44" (fun () ->
      let c0 = List.filter (fun (_, s) -> s = L.Mapping.Const0) d.L.Mapping.rows in
      req (List.length c0 = 44) "%d const0 rows in the default table, want 44 (W6-C1's 47 without the 3 core0.LEARN rows)" (List.length c0));
  test "w6c4.core12_const0" (fun () ->
      (* guard: core1/core2 SHD and LEARN stay const0 and on the closed list at 0b001 (W定2) *)
      let not_c0 = List.filter (fun i -> L.Mapping.find d i <> Some L.Mapping.Const0) (shd12 @ learn12) in
      let not_allowed = List.filter (fun i -> not (L.Mapping.const0_allowed w4w5 i)) (shd12 @ learn12) in
      all
        [ req (List.length (shd12 @ learn12) = 30) "%d items, want 30" (List.length (shd12 @ learn12));
          req (not_c0 = []) "rows not const0: %s" (String.concat "; " (List.map (fun i -> i ^ " " ^ src_text i) not_c0));
          req (not_allowed = []) "not on the const0 list: %s" (String.concat " " not_allowed) ]);
  test "w6c4.const0_list_0b111" (fun () ->
      (* SHD_PRESENT = 0b111: every core has a shadow unit (isa 8.2.3, 8.18), so no core's SHD or LEARN item may be const0 *)
      let b7 = { w4w5 with M.shd_present = 7 } in
      let items = List.map fst learn0 @ learn12 @ shd12 in
      let allowed = List.filter (L.Mapping.const0_allowed b7) items in
      req (allowed = []) "on the const0 list at 0b111: %s" (String.concat " " allowed));
  test "w6c4.selfcheck_core0_learn_const0_refused" (fun () ->
      (* the W6-C1 rows kept for core0.LEARN: the self-check refuses each of the 3 (const0-not-allowed) *)
      let m = { d with L.Mapping.rows = List.map (fun (i, s) -> if List.mem_assoc i learn0 then (i, L.Mapping.Const0) else (i, s)) d.L.Mapping.rows } in
      let rtl = L.Model_rtl.create ~seed:1 ~build:w4w5 ~mapping:m () in
      let p = L.Run.selfcheck ~rtl ~mapping:m ~build:w4w5 in
      let c0 = List.filter (has_prefix "const0-not-allowed core0.LEARN.") p in
      req (List.length c0 = 3) "%d const0-not-allowed core0.LEARN problems, want 3 (all problems: %s)" (List.length c0) (probs_text p));
  let base = M.export (fresh w4w5) in
  let set_ex l kvs = List.map (fun (n, f) -> match List.assoc_opt n kvs with Some v -> (n, M.V v) | None -> (n, f)) l in
  let d3 l = L.Compare.d3_violation l in
  test "w6c4.d3_learn_compared" (fun () ->
      let none what kvs = let l = set_ex base kvs in req (d3 l = None) "%s: %s" what (Option.value ~default:"" (d3 l)) in
      all
        [ none "SHADOW, LEARN = 1, CHECK = 0x1" [ ("core0.MODE", 1); ("core0.CFG.0x18", 0x11) ];
          none "SHADOW, LEARN = 1, CHECK = 0x8" [ ("core0.MODE", 1); ("core0.CFG.0x18", 0x18) ];
          none "SHADOW, LEARN = 1, CHECK = 0xF" [ ("core0.MODE", 1); ("core0.CFG.0x18", 0x1F) ];
          none "core0.LEARN.LVL = 1" [ ("core0.LEARN.LVL", 1) ];
          none "core0.LEARN.VALID = 1" [ ("core0.LEARN.VALID", 1) ];
          none "core0.LEARN.REQ = 1" [ ("core0.LEARN.REQ", 1) ];
          none "engine learn: SHADOW, LEARN, CHECK = 0x1, LVL VALID REQ = 1"
            [ ("core0.MODE", 1); ("core0.CFG.0x18", 0x11); ("core0.LEARN.LVL", 1); ("core0.LEARN.VALID", 1); ("core0.LEARN.REQ", 1); ("core0.SHD.0.K", 5) ] ]);
  test "w6c4.d3_still_invalid" (fun () ->
      (* guard *)
      let some what want kvs =
        match d3 (set_ex base kvs) with
        | None -> Error (what ^ ": no violation")
        | Some m -> req (has_prefix want m) "%s: reason %S, want the prefix %S" what m want
      in
      all
        [ some "core1.LEARN.LVL = 1" "定3: core1.LEARN.LVL" [ ("core1.LEARN.LVL", 1) ];
          some "core2.LEARN.VALID = 1" "定3: core2.LEARN.VALID" [ ("core2.LEARN.VALID", 1) ];
          some "core1.LEARN.REQ = 1 with core0 in engine learn" "定3: core1.LEARN.REQ"
            [ ("core0.MODE", 1); ("core0.CFG.0x18", 0x11); ("core0.LEARN.VALID", 1); ("core1.LEARN.REQ", 1) ];
          some "core2.SHD.0.K = 5 with core0.LEARN.LVL = 1" "定3: core2.SHD.0.K" [ ("core0.LEARN.LVL", 1); ("core2.SHD.0.K", 5) ];
          some "core1.SHD.3.Y = 1" "定3: core1.SHD.3.Y" [ ("core1.SHD.3.Y", 1) ] ]);
  test "w6c4.model_side_core0_learn" (fun () ->
      let rtl = L.Model_rtl.create ~seed:1 ~build:w4w5 ~mapping:d () in
      let missing = List.filter (fun (_, n) -> not (List.mem n rtl.L.Rtl.registers)) learn0 in
      let p = L.Run.selfcheck ~rtl ~mapping:d ~build:w4w5 in
      all
        [ req (missing = []) "the model side has no register %s" (String.concat " " (List.map snd missing));
          req (p = []) "self-check: %s" (probs_text p) ]);
  test "w6c4.cyclesim_selfcheck_core0_learn" (fun () ->
      (* the W6-B2 boundary has core0_learn_lvl, _valid, _req (hw/README-shadow.md 5): named by the table, 0 problems *)
      let rtl = Lockstep_cyclesim.Cs_side.boundary ~mapping:d () in
      let missing = List.filter (fun (_, n) -> not (List.mem n rtl.L.Rtl.registers)) learn0 in
      let p = L.Run.selfcheck ~rtl ~mapping:d ~build:w4w5 in
      all
        [ req (missing = []) "the boundary has no register %s" (String.concat " " (List.map snd missing));
          req (p = []) "%d problems, want 0: %s" (List.length p) (probs_text p) ]);
  test "w6c4.model_set_core0_learn_mismatch" (fun () ->
      (* a fault on a compared item is a MISMATCH naming it, not INVALID *)
      let s = run_model ~faults:[ fx_spec "model-set:core0.LEARN.VALID:1@270" ] (dout_stim ()) in
      req (s.L.Run.exit_code = 1 && (match s.L.Run.first_mismatch with Some (270, items) -> List.mem "core0.LEARN.VALID" items | _ -> false))
        "%s (first %s)" s.L.Run.result (first_items s));
  test "w6c4.model_set_core1_learn_invalid" (fun () ->
      (* guard *)
      let s = run_model ~faults:[ fx_spec "model-set:core1.LEARN.VALID:1@270" ] (dout_stim ()) in
      req (s.L.Run.exit_code = 3 && contains s.L.Run.result "定3: core1.LEARN.VALID") "%s" s.L.Run.result);
  (* engine learn (isa 8.10.3): core0 in SHADOW, LEARN = 1, CHECK = 1 (VP_A = vp0), TX_EN = 1, NCO_PER = 10.0, E = L = 1;
     one OUTB vp0: its data slot is a learn slot (REQ 1 at the tick), the sample 4 cycles later writes the learn
     register (VALID 1, REQ 0), the next tick consumes it. The line stays 0. *)
  let elearn_stim () =
    let b = B.create ~sources:[ "unit w6c4 engine learn" ] () in
    B.reset b; B.goto b 256;
    List.iter (fun (a, v) -> B.cycle ~op:(B.wcfg 0 a v) b)
      [ (0x11, 0x3210); (0x19, 0x0101); (0x03, 0); (0x02, 0x0A00); (0x08, 0x0001); (0x18, 0x0011) ];
    B.cycle ~op:(B.ctrl 0 6) b;
    load b 0 0 [ 0xC400; 0x6500 ];
    B.cycle ~op:(B.ctrl 0 1) b;
    B.idle b 60;
    B.to_stim b
  in
  let seen t =
    let p = model_pass t in
    let g ex n = match List.assoc_opt n ex with Some (M.V x) -> x | _ -> -1 in
    let any n = Array.exists (fun (ex, _) -> g ex n = 1) p in
    (any "core0.LEARN.VALID", any "core0.LEARN.REQ")
  in
  test "w6c4.engine_learn_model_side" (fun () ->
      let t = elearn_stim () in
      let valid, reqd = seen t in
      let s = run_model t in
      all
        [ req (valid && reqd) "guard: the model never shows LEARN.VALID = 1 (%b) and LEARN.REQ = 1 (%b)" valid reqd;
          req (s.L.Run.exit_code = 0 && has_prefix "RESULT 0 mismatches" s.L.Run.result) "%s" s.L.Run.result ]);
  test "w6c4.engine_learn_cyclesim" (fun () ->
      let t = elearn_stim () in
      let s = run_rtl (Lockstep_cyclesim.Cs_side.boundary ~mapping:d ()) t in
      req (s.L.Run.exit_code = 0 && has_prefix "RESULT 0 mismatches" s.L.Run.result) "%s (first %s)" s.L.Run.result (first_items s))

(* ------------------------------------------------------------------ W7-R4M (main-session ruling W7-141, option A)
   The RTL of 4d5de8f5 no longer has the wires core<n>_hold (= RUN and INIT_HOLD); the rows mon.<n>.hold derive the
   hold monitor from the rows core<n>.RUN and core<n>.INIT_HOLD, read before the edge (isa L1574 "hold cycle": a
   running, non-refetch cycle with INIT_HOLD = 1; MAPPING.md "Changed 2026-12-13"). Written before the code: the tests
   use the text form only, so they build on the harness before the change. Guards: w7r4m.model_side_hold_stimulus and
   w7r4m.cyclesim_old_table_hold_unresolved (their red records: docs/plans/w7-r4m/README.md section 4). *)
let w7r4m_tests () =
  let derive_text n = sp "mon.%d.hold derive core%d.RUN=2 core%d.INIT_HOLD=1" n n n in
  (* the default table with the rows of [repl] (item, "KIND ARGS") instead of the default's rows of those items *)
  let remap repl =
    let lines = String.split_on_char '\n' (L.Mapping.to_string L.Mapping.default) in
    let keep l = not (List.exists (fun (it, _) -> has_prefix (it ^ " ") l) repl) in
    L.Mapping.of_string (String.concat "\n" (List.filter keep lines @ List.map (fun (it, r) -> it ^ " " ^ r) repl) ^ "\n")
  in
  (* core0 in SHADOW runs INIT vp0, HIGH, TR (o = 1) with TR = 5, then LDI X, 1; PARK: a 5-cycle hold ended by the TR
     timeout (test/lockstep/e/initset.ml case timeout-clock; isa 8.11.3). Then a chip reset, the same with TR = 60, and a
     chip reset (rst_n low 2 rows) inside that hold. *)
  let hold_stim () =
    let b = B.create ~sources:[ "unit w7r4m INIT hold" ] () in
    let run tr =
      B.goto b 256;
      List.iter (fun (a, v) -> B.cycle ~op:(B.wcfg 0 a v) b) [ (0x03, 0x0000); (0x02, 0x0A00); (0x05, 0x0000); (0x04, 0x0700) ];
      B.cycle ~op:(B.ctrl 0 6) b;
      load b 0 0 [ 0xD30C; 0x8001; 0x6500 ];
      B.cycle ~op:(B.wreg 0 2 tr) b;
      B.cycle ~op:(B.ctrl 0 1) b
    in
    B.reset b;
    run 5;
    B.idle b 30;
    B.reset b;
    run 60;
    B.idle b 20;
    B.reset ~low:2 b;
    B.idle b 30;
    B.to_stim b
  in
  let hold_rows t =
    let p = model_pass t in
    List.filter (fun k -> (snd p.(k)).M.mons.(0).M.hold) (List.init (Array.length p) Fun.id)
  in
  test "w7r4m.default_hold_rows_derive" (fun () ->
      all
        (List.map
           (fun n ->
              let item = sp "mon.%d.hold" n in
              match L.Mapping.find L.Mapping.default item with
              | Some s -> req (L.Mapping.row_to_string (item, s) = derive_text n) "%s, want %s" (L.Mapping.row_to_string (item, s)) (derive_text n)
              | None -> Error (item ^ " has no row"))
           [ 0; 1; 2 ]));
  test "w7r4m.derive_text_form" (fun () ->
      let good = derive_text 0 in
      let bad l =
        match L.Mapping.of_string (l ^ "\n") with
        | _ -> Error (sp "%S accepted" l)
        | exception Failure m -> req (has_prefix "mapping line 1: " m) "%S: message %S" l m
      in
      (match L.Mapping.of_string (good ^ "\n") with
       | m -> req (List.map L.Mapping.row_to_string m.L.Mapping.rows = [ good ]) "round trip of %S gives %s" good
                (String.concat " | " (List.map L.Mapping.row_to_string m.L.Mapping.rows))
       | exception Failure e -> Error (sp "%S refused: %s" good e))
      &&& fun () ->
      all
        [ bad "mon.0.hold derive"; bad "mon.0.hold derive core0.RUN"; bad "mon.0.hold derive =2"; bad "mon.0.hold derive core0.RUN=x";
          bad "mon.0.hold derive core0.RUN=-1"; bad "mon.0.hold derive core0.RUN=2=3"; bad "mon.0.hold derive core0.RUN=2 core0.RUN=2" ]);
  test "w7r4m.selfcheck_derive_bad_terms" (fun () ->
      let probs m = L.Run.selfcheck ~rtl:(L.Model_rtl.create ~seed:1 ~build:w4w5 ~mapping:m ()) ~mapping:m ~build:w4w5 in
      let one what m want_sub =
        match probs m with
        | p -> req (has_problem p want_sub) "%s: problems [%s], want one with %S" what (probs_text p) want_sub
        | exception Failure e -> Error (sp "%s: %s" what e)
      in
      let missing = remap [ ("mon.0.hold", "derive core0.NOPE=1 core0.INIT_HOLD=1") ] in
      let dropped = drop_rows (remap [ ("mon.0.hold", "derive core0.RUN=2 core0.INIT_HOLD=1") ]) [ "core0.INIT_HOLD" ] in
      all
        [ one "a term names no item" missing "derive-term mon.0.hold";
          one "a term's item has no row" dropped "derive-term mon.0.hold";
          one "a term names a pre item" (remap [ ("mon.0.hold", "derive pc.0=1") ]) "derive-term mon.0.hold";
          one "a term names a fifo row" (remap [ ("mon.0.hold", "derive core0.TXF=1") ]) "derive-term mon.0.hold";
          one "a term names a derive row" (remap [ ("mon.0.hold", "derive mon.1.hold=0") ]) "derive-term mon.0.hold";
          one "a derive row for a post item" (remap [ ("core0.X", "derive core0.RUN=2") ]) "derive-term core0.X";
          (match probs (remap [ ("mon.0.hold", "derive core0.RUN=2 core0.INIT_HOLD=1") ]) with
           | p -> req (p = []) "control: the default rows give [%s]" (probs_text p)
           | exception Failure e -> Error ("control: " ^ e)) ]);
  test "w7r4m.model_side_hold_stimulus" (fun () ->
      (* guard: the model shows hold cycles, one of them right before the reset inside the second hold; the default
         table gives 0 mismatches on the model side, reset rows included *)
      let t = hold_stim () in
      let h = hold_rows t in
      let rows = t.St.rows in
      let before_reset = List.filter (fun k -> k + 1 < Array.length rows && rows.(k + 1).St.rst <> St.Run) h in
      let s = run_model t in
      all
        [ req (List.length h >= 10) "only %d hold rows" (List.length h);
          req (before_reset <> []) "no hold row right before a chip reset";
          req (s.L.Run.exit_code = 0 && has_prefix "RESULT 0 mismatches" s.L.Run.result) "%s (first %s)" s.L.Run.result (first_items s) ]);
  test "w7r4m.fault_on_init_hold_seen_on_hold" (fun () ->
      (* a planted value of core0_init_hold before the edge of a hold row: mon.0.hold differs in that row *)
      let t = hold_stim () in
      match hold_rows t with
      | [] -> Error "no hold row"
      | k :: _ ->
        let s = run_model ~faults:[ fx_spec (sp "set:core0_init_hold:0@%d" k) ] t in
        req (s.L.Run.exit_code = 1 && (match s.L.Run.first_mismatch with Some (r, items) -> r = k && List.mem "mon.0.hold" items | None -> false))
          "fault at row %d: %s (first %s)" k s.L.Run.result (first_items s));
  test "w7r4m.derive_wrong_value_diff" (fun () ->
      (* a derive row with a wrong expected value (INIT_HOLD = 0): 1 in every running non-hold cycle, the model 0 *)
      let m = remap [ ("mon.0.hold", "derive core0.RUN=2 core0.INIT_HOLD=0") ] in
      let s = run_model ~mapping:m (dout_stim ()) in
      req (s.L.Run.exit_code = 1 && (match s.L.Run.first_mismatch with Some (_, items) -> List.mem "mon.0.hold" items | None -> false))
        "%s (first %s)" s.L.Run.result (first_items s));
  test "w7r4m.cyclesim_default_resolves" (fun () ->
      let rtl = Lockstep_cyclesim.Cs_side.boundary ~mapping:L.Mapping.default () in
      let p = L.Run.selfcheck ~rtl ~mapping:L.Mapping.default ~build:w4w5 in
      all
        [ req (not (has_problem p "node-unresolved")) "node-unresolved: %s" (probs_text p);
          req (p = []) "%d problems, want 0: %s" (List.length p) (probs_text p) ]);
  test "w7r4m.cyclesim_old_table_hold_unresolved" (fun () ->
      (* guard: the table before the change (node core<n>_hold) at the pin of 4d5de8f5: exactly the 3 hold rows *)
      let m = remap (List.map (fun n -> (sp "mon.%d.hold" n, sp "node core%d_hold" n)) [ 0; 1; 2 ]) in
      let rtl = Lockstep_cyclesim.Cs_side.boundary ~mapping:m () in
      let p = L.Run.selfcheck ~rtl ~mapping:m ~build:w4w5 in
      let want = List.map (fun n -> sp "node-unresolved mon.%d.hold" n) [ 0; 1; 2 ] in
      req (List.length p = 3 && List.for_all (fun w -> has_problem p w) want) "%d problems: %s" (List.length p) (probs_text p));
  test "w7r4m.cyclesim_hold_stimulus" (fun () ->
      let t = hold_stim () in
      let s = run_rtl (Lockstep_cyclesim.Cs_side.boundary ~mapping:L.Mapping.default ()) t in
      req (s.L.Run.exit_code = 0 && has_prefix "RESULT 0 mismatches" s.L.Run.result) "%s (first %s)" s.L.Run.result (first_items s))


let () =
  stim_tests ();
  names_tests ();
  mapping_tests ();
  compare_tests ();
  conv_tests ();
  run_tests ();
  cyclesim_tests ();
  fix_tests ();
  scope_tests ();
  chk_tests ();
  chk2_tests ();
  w6c1_tests ();
  w6c4_tests ();
  w7r4m_tests ();
  Printf.printf "UNIT SUMMARY ok=%d wrong=%d\n" !ok_n !wrong_n;
  exit (if !wrong_n = 0 then 0 else 1)
