(* test/lockstep/jk/jkset.ml: the J/K chip stimuli of W4-REG1 (role 乙, 2026-11-22; main-session rulings 36 and 41):
   a JMP on condition J or K with VIS <> 0 on the full chip, so that the planted core defect jk_swapped (J and K
   exchanged, hw/README.md 15.8) is visible to the lockstep harness (lockstep.exe --core-variant, README H.6). Written
   from the spec, not from the RTL: docs/specs/isa.md (tag s13-w4a) 2.9.2 (condition sources 14-16: J = D- high, D+
   low; K = D+ high, D- low; SE0 = both low; decoded per cycle from VIS of the configured pair), 4.2 (JMP encoding
   00iccccctttttttt, "if (cond[idx] XOR i) = 1 then PC <- t else PC <- n1"), 2.15.3 (VPIN_IN 0x11: INSEL0-INSEL3;
   BE_PINS 0x13: VP_A [1:0] = D+, VP_B [3:2] = D-), 1.5 (V bit i = external input i), 3.14.2 (START), A.8 (OPs).
   The case list is the one of hw/README.md 19.1 group corevar, which names the same spec lines.

   Stimuli (three cores, each a chip reset and scrub per case, one OP per cycle from cycle 256):
     jk-vis   four cases (a, b) = (0, 1) J, (1, 0) K, (0, 0) SE0, (1, 1); VPIN_IN = 0x0021 (vpin 0 = input 1, vpin 1 =
              input 2) and BE_PINS = 0x0004 (VP_A = vpin 0, VP_B = vpin 1) on every core, V = (a << 1) | (b << 2)
              from cycle 256 on (so VIS[VP_A] = a, VIS[VP_B] = b); on every core the program 0x00 JMP J, 0x10;
              0x01 JMP K, 0x20; 0x02 JMP ALWAYS, 0x30 and the parking words JMP ALWAYS, t at t = 0x10, 0x20, 0x30;
              START of cores 0, 1, 2 in three consecutive cycles T, T+1, T+2; expected: 12 cycles after T every
              core's PC is 0x10 for J, 0x20 for K, 0x30 for SE0 and (1, 1), and still so 8 cycles later
     jk-vis0  the control: the same configuration and program with V = 0 in every row (VIS = 0, SE0 only), the case
              the core bench's scope D always has; expected PC 0x30 on every core. J and K are false in every row,
              so exchanging them changes nothing: jk_swapped gives 0 mismatches here

   usage (from the root of the tree; OCaml runs only on the build machine):
     jkset.exe gen OUTDIR   writes OUTDIR/<name>.stim; one line "JKSET CHECK <name> OK <n> expectations" or
                            "JKSET CHECK <name> FAIL <k> of <n>: ..." per stimulus (every expectation is checked on a
                            fresh model run of the written stimulus); last line "JKGEN OK <n> stimuli" (exit 0),
                            "JKGEN CHECK-FAIL <k> of <n> stimuli" (exit 1) or "JKGEN ERROR: <why>" (exit 2)
     jkset.exe bad          the expectation checker's own red test: per stimulus the first expectation negated, one
                            expectation at a cycle never reached, and (jk-vis only) every J and K target exchanged,
                            each must fail on the model; "JKBAD <stim>/<case> FAILS-AS-WANTED: ..." or "JKBAD ...
                            WRONG ..."; last line "JKBAD OK <n> planted cases fail" (exit 0) or "JKBAD WRONG <k> of
                            <n>" (exit 1) *)
open Modelrun_model
module B = Lockstep.Conv.Builder
module S = Lockstep.Stim

let sp = Printf.sprintf

(* ------------------------------------------------------------------ words (isa 4.2) and OPs (isa A.8) *)
let jmp ?(i = 0) c t = (i lsl 13) lor (c lsl 8) lor (t land 0xFF)
let c_always = 5
let c_j = 14
let c_k = 15
let start n = B.ctrl n 1
let vpin_in = 0x11
let be_pins = 0x13

(* ------------------------------------------------------------------ expectations on the model's run *)
type exp = { what : string; f : (string -> int option) -> bool; kv : (string * int) option }

let after n v = { what = sp "%s = 0x%X after" n v; f = (fun g1 -> g1 n = Some v); kv = Some (n, v) }

type g = { b : B.b; mutable v : int; mutable epoch : int; mutable exps : ((int * int) * exp) list }

let cnt g = match B.counter g.b with Some c -> c | None -> invalid_arg "counter before the first reset"
let at g k es = List.iter (fun e -> g.exps <- ((g.epoch, k), e) :: g.exps) es
let row ?op g = B.cycle ~v:g.v ?op g.b
let op g o = row ~op:o g
let hold g n = for _ = 1 to n do row g done

(* one case: chip reset, scrub (V = 0 up to cycle 256, isa 3.13.2 and RD-74 / S4), then V = [v] in every row *)
let case g ~v ~target =
  B.reset g.b;
  g.epoch <- g.epoch + 1;
  B.goto g.b 256;
  g.v <- v;
  for n = 0 to 2 do op g (B.wcfg n vpin_in 0x0021); op g (B.wcfg n be_pins 0x0004) done;
  let prog = [ (0x00, jmp c_j 0x10); (0x01, jmp c_k 0x20); (0x02, jmp c_always 0x30);
               (0x10, jmp c_always 0x10); (0x20, jmp c_always 0x20); (0x30, jmp c_always 0x30) ] in
  for n = 0 to 2 do List.iter (fun (pc, w) -> op g (B.wprog n pc w)) prog done;
  let t = cnt g in
  for n = 0 to 2 do op g (start n) done;
  let pcs = List.init 3 (fun n -> after (sp "core%d.PC" n) target) in
  at g (t + 12) pcs;
  at g (t + 20) pcs;
  hold g (t + 24 - cnt g)

type st = { name : string; build : unit -> g }

let mk name = { b = B.create ~sources:[ sp "jkset (W4-REG1): %s" name; "isa (s13-w4a): 2.9.2, 4.2, 2.15.3, 1.5, 3.14.2, A.8; hw/README.md 19.1" ] ();
                v = 0; epoch = 0; exps = [] }

let all =
  [ { name = "jk-vis";
      build =
        (fun () ->
           let g = mk "jk-vis: JMP J / JMP K with (VIS[VP_A], VIS[VP_B]) = (0,1) J, (1,0) K, (0,0) SE0, (1,1)" in
           List.iter (fun (a, b, target) -> case g ~v:((a lsl 1) lor (b lsl 2)) ~target) [ (0, 1, 0x10); (1, 0, 0x20); (0, 0, 0x30); (1, 1, 0x30) ];
           g) };
    { name = "jk-vis0";
      build =
        (fun () ->
           let g = mk "jk-vis0: the same program with VIS = 0 in every row (SE0 only; the control)" in
           case g ~v:0 ~target:0x30;
           g) } ]

let built x = let g = x.build () in (B.to_stim g.b, List.rev g.exps)

(* the expectations on a fresh model run of [t]: (failures, number of expectations) *)
let check (t : S.t) exps =
  let s = Model.create ~build:t.S.build () in
  let get ex n = match List.assoc_opt n ex with Some (Model.V x) -> Some x | _ -> None in
  let seen = Hashtbl.create 64 in
  let fails = ref [] in
  let epoch = ref 0 and in_reset = ref false in
  Array.iter
    (fun (r : S.row) ->
       let is_reset = r.S.rst <> S.Run in
       if is_reset && not !in_reset then incr epoch;
       in_reset := is_reset;
       let k = s.Model.counter in
       let _ = Model.step s ~rst:is_reset ~v:r.S.v ?op:r.S.op () in
       let ex1 = Model.export s in
       if not is_reset then
         List.iteri
           (fun i ((ep, kk), e) ->
              if ep = !epoch && kk = k then begin
                Hashtbl.replace seen i ();
                if not (e.f (get ex1)) then fails := sp "%s at cycle %d (epoch %d)" e.what kk ep :: !fails
              end)
           exps)
    t.S.rows;
  List.iteri
    (fun i ((ep, kk), e) -> if not (Hashtbl.mem seen i) then fails := sp "%s at cycle %d (epoch %d): never evaluated" e.what kk ep :: !fails)
    exps;
  (List.rev !fails, List.length exps)

let cmd_gen dir =
  (try Sys.mkdir dir 0o755 with Sys_error _ -> ());
  let nfail = ref 0 in
  List.iter
    (fun x ->
       let t, exps = built x in
       let fails, n = check t exps in
       let f = Filename.concat dir (x.name ^ ".stim") in
       S.write f t;
       (match fails with
        | [] -> print_endline (sp "JKSET CHECK %s OK %d expectations rows=%d md5=%s" x.name n (Array.length t.S.rows) (Digest.to_hex (Digest.file f)))
        | _ ->
          incr nfail;
          print_endline (sp "JKSET CHECK %s FAIL %d of %d: %s" x.name (List.length fails) n (String.concat "; " fails))))
    all;
  if !nfail = 0 then (print_endline (sp "JKGEN OK %d stimuli" (List.length all)); exit 0)
  else (print_endline (sp "JKGEN CHECK-FAIL %d of %d stimuli" !nfail (List.length all)); exit 1)

(* J and K exchanged in an expectation's target: what jk_swapped would show *)
let swap_target e =
  let sw = function 0x10 -> 0x20 | 0x20 -> 0x10 | v -> v in
  match e.kv with Some (n, v) when sw v <> v -> Some (after n (sw v)) | _ -> None

let cmd_bad () =
  let wrong = ref 0 and n = ref 0 in
  List.iter
    (fun x ->
       let t, exps = built x in
       let swapped = List.filter_map (fun (k, e) -> Option.map (fun e' -> (k, e')) (swap_target e)) exps in
       let planted =
         [ ("negated-first",
            match exps with
            | (k, e) :: rest -> (k, { what = "NOT " ^ e.what; f = (fun g -> not (e.f g)); kv = None }) :: rest
            | [] -> []);
           ("never-reached", ((1, 1_000_000), after "core0.PC" 0) :: exps) ]
         @ (if swapped = [] then [] else [ ("jk-exchanged", swapped) ])
       in
       List.iter
         (fun (pn, ex) ->
            incr n;
            let fails, _ = check t ex in
            if fails <> [] && ex <> [] then print_endline (sp "JKBAD %s/%s FAILS-AS-WANTED: %s (%d failures)" x.name pn (List.hd fails) (List.length fails))
            else begin incr wrong; print_endline (sp "JKBAD %s/%s WRONG: the planted expectations pass" x.name pn) end)
         planted)
    all;
  if !wrong = 0 then (print_endline (sp "JKBAD OK %d planted cases fail" !n); exit 0)
  else (print_endline (sp "JKBAD WRONG %d of %d" !wrong !n); exit 1)

let () =
  match List.tl (Array.to_list Sys.argv) with
  | [ "gen"; dir ] -> (try cmd_gen dir with Stdlib.Exit -> exit 0 | e -> print_endline ("JKGEN ERROR: " ^ Printexc.to_string e); exit 2)
  | [ "bad" ] -> (try cmd_bad () with e -> print_endline ("JKBAD ERROR: " ^ Printexc.to_string e); exit 2)
  | _ -> print_endline "usage: jkset.exe gen OUTDIR | bad"; exit 2
