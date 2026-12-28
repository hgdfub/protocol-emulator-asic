(* Delivery 7 (W4-0d): the V2 export list is the same for every core and every build (isa 1.1 lines 240-243; A2
   ruling A10 of 2026-11-15, WP7 Q71): state that the build or the core does not have stays in the list and is
   exported as 0. Builds: the default (SHD_PRESENT 0b001), SHD_PRESENT 0b000 with LATCH_PRESENT 0 and with
   LATCH_PRESENT 1, INIT_RTL 0, FOLLOW_RTL 0, SHD_PRESENT 0b111. The FIFO entry names follow the count (isa 1.1
   line 240, WP7 Q37); they are left out of the name comparison (the scenario pushes nothing anyway). *)
open H
module S = T_shadow

let pr = Printf.sprintf
let d = M.default_build

let builds =
  [ ("default build (SHD_PRESENT 0b001)", d);
    ("SHD_PRESENT 0b000, LATCH_PRESENT 0", { d with M.shd_present = 0; latch_present = false });
    ("INIT_RTL 0", { d with M.init_rtl = false });
    ("FOLLOW_RTL 0", { d with M.follow_rtl = false });
    ("SHD_PRESENT 0b000, LATCH_PRESENT 1", { d with M.shd_present = 0 });
    ("SHD_PRESENT 0b111", { d with M.shd_present = 7 }) ]

let has_shd (b : M.build) i = (b.M.shd_present lsr i) land 1 = 1
let has_init (b : M.build) i = b.M.init_rtl && has_shd b i
let has_follow (b : M.build) i = b.M.follow_rtl && has_shd b i

(* coreN.TXF.k and coreN.RXF.k, k a number; the .COUNT names stay in *)
let fifo_entry n =
  match String.split_on_char '.' n with [ _; ("TXF" | "RXF"); k ] -> k <> "COUNT" | _ -> false

let names s = List.filter (fun n -> not (fifo_entry n)) (List.map fst (M.export s))

let core_names s i =
  let p = pr "core%d." i in
  let lp = String.length p in
  List.filter_map
    (fun n -> if String.length n > lp && String.sub n 0 lp = p then Some (String.sub n lp (String.length n - lp)) else None)
    (names s)

let same_names what got want =
  let hd = function x :: _ -> x | [] -> "<end>" in
  let rec go k g w =
    match (g, w) with
    | [], [] -> ()
    | x :: g', y :: w' when x = y -> go (k + 1) g' w'
    | _ ->
      raise (Check (pr "%s: %d names, want %d; first difference at position %d: got %s, want %s" what
                      (List.length got) (List.length want) k (hd g) (hd w)))
  in
  go 0 got want

(* names of state a core or a build may not have (isa 1.1 lines 241-242, 8.2.1, 8.6.1, 8.19, 1.10) *)
let shd_names =
  List.concat (List.init 4 (fun v -> List.map (fun f -> pr "SHD.%d.%s" v f) [ "K"; "Y"; "A" ]))
  @ [ "LEARN.LVL"; "LEARN.VALID"; "LEARN.REQ" ]
let init_names = [ "INIT_HOLD"; "INIT_HOLD.O"; "INIT_HOLD.P"; "INIT_HOLD.V"; "INIT_HOLD.TR0" ]
let latch_names =
  [ "LATCH.KIND"; "LATCH.CYCLE"; "LATCH.CORE"; "LATCH.PC"; "LATCH.VPIN"; "LATCH.EXPECTED"; "LATCH.OBSERVED";
    "LATCH.ERR"; "LATCH.CODE"; "DIVCNT"; "TP0"; "TP1" ]

let absent (b : M.build) =
  (if b.M.latch_present then [] else latch_names)
  @ List.concat
    (List.map
       (fun i ->
          List.map (pr "core%d.%s" i)
            ((if has_shd b i then [] else shd_names) @ (if has_init b i then [] else init_names)))
       [ 0; 1; 2 ])

(* the state the scenario must reach where the build and the core have it (the positive controls) *)
let present (b : M.build) =
  (if b.M.latch_present then [ "LATCH.KIND"; "DIVCNT"; "TP0"; "TP1" ] else [])
  @ List.concat
    (List.map
       (fun i ->
          (if has_shd b i then [ pr "core%d.SHD.0.K" i ] else [])
          @ (if has_init b i then [ pr "core%d.INIT_HOLD" i; pr "core%d.INIT_HOLD.P" i ] else []))
       [ 0; 1; 2 ])

(* the same OPs and programs on every core of every build: INSEL 0x3210, FOLLOW_EN written 1 (stored only with
   FOLLOW), E = L = 5 and CHECK vp0 (rejected on a core without a shadow unit), SHADOW; the program SETX vp0 = 1
   (a LATE on a checked pin, the line held at 0), FAIL #7 (an ASSERT event), INIT vp0,HIGH (a hold the line never
   ends; a no-op without INIT in RTL), an illegal word (a trap); the three cores started in three cycles *)
let scenario b =
  let prog = [ S.setx 0 1; 0x65C7; 0xD304; 0xFFFF ] in
  let ops i = [ wcfg i 0x11 0x3210; wcfg i 0x06 0x02; wcfg i 0x19 0x0505; wcfg i 0x18 0x01; mode_shadow i ] in
  let s = setup ~build:b ~progs:(List.map (fun i -> (i, prog)) [ 0; 1; 2 ]) ~ops:(List.concat (List.map ops [ 0; 1; 2 ])) () in
  vfun := (fun _ -> 0);
  List.iter (fun i -> ignore (step s ~op:(start i))) [ 0; 1; 2 ];
  s

let value what s n =
  match List.assoc_opt n (M.export s) with
  | Some (M.V v) -> v
  | Some M.X -> raise (Check (pr "%s: %s is X" what n))
  | Some M.NM -> raise (Check (pr "%s: %s is NM" what n))
  | None -> raise (Check (pr "%s: export has no field %s" what n))

let run () =
  test "export.a10_same_name_list_every_core_and_build" (fun () ->
      let r = scenario d in
      let want = names r and want_core = core_names r 0 in
      (* the reference holds the state that some builds or cores lack (a list without it everywhere is no fix) *)
      List.iter (fun n -> ok ("reference core list has " ^ n) (List.mem n want_core)) (shd_names @ init_names);
      List.iter (fun n -> ok ("reference list has " ^ n) (List.mem n want)) latch_names;
      List.iter
        (fun (bn, b) ->
           let s = scenario b in
           let check at =
             List.iter
               (fun i -> same_names (pr "%s, %s: core%d's names against core0's of the default build" bn at i)
                   (core_names s i) want_core)
               [ 0; 1; 2 ];
             same_names (pr "%s, %s: the whole list against the default build's" bn at) (names s) want
           in
           check "after setup";
           idle s 40;
           check "40 cycles later")
        builds);
  test "export.a10_absent_state_exported_as_0" (fun () ->
      List.iter
        (fun (bn, b) ->
           let s = scenario b in
           let seen = Hashtbl.create 16 in
           for _ = 1 to 40 do
             ignore (step s);
             let what = pr "%s, after cycle %d" bn (s.M.counter - 1) in
             List.iter
               (fun n ->
                  let v = value what s n in
                  if v <> 0 then raise (Check (pr "%s: %s = %d, want 0 (state the build or core does not have)" what n v)))
               (absent b);
             List.iter
               (fun i ->
                  let n = pr "core%d.CFG.0x06" i in
                  let v = value what s n in
                  if (not (has_follow b i)) && v land 2 <> 0 then
                    raise (Check (pr "%s: %s = 0x%X, FOLLOW_EN bit 1, want 0 (no FOLLOW on this core)" what n v));
                  if v land 2 <> 0 then Hashtbl.replace seen (n ^ " bit 1") ())
               [ 0; 1; 2 ];
             List.iter (fun n -> if value what s n <> 0 then Hashtbl.replace seen n ()) (present b)
           done;
           let controls = present b @ List.filter_map (fun i -> if has_follow b i then Some (pr "core%d.CFG.0x06 bit 1" i) else None) [ 0; 1; 2 ] in
           List.iter
             (fun n -> ok (pr "%s: positive control %s never nonzero (the scenario does not reach the state)" bn n) (Hashtbl.mem seen n))
             controls)
        builds)
