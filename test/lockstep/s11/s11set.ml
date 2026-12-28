(* test/lockstep/s11/s11set.exe gen DIR (W7-S11, role 乙, 2026-12-16): writes DIR/<name>.stim for every stimulus of
   the S11 lockstep set and DIR/sets.txt (columns: set name cores kind seed rows md5; md5 = OCaml Digest of the .stim
   file). The set: pk-u of tools/coverage/pred/b18_pkrx.ml (the isa 6.14.3 test firmware fw/usb/usb_device.s on
   core0 with the T1-T4 transactions; PKRX-074, 075, 077, ruling W6-39 (3)) and the b24-s11 stimuli s11-rs50,
   s11-rs40, s11-sh28, s11-sf18 (s11-r0 is a Never case of the batch check only). Prints "S11GEN <name> rows=<n>"
   per stimulus and "S11GEN OK <n> stimuli" (exit 0), or "S11GEN ERROR <name>: <exception>" (exit 2). *)
module S = Lockstep.Stim

let sp = Printf.sprintf

let set : (string * S.t Lazy.t) list =
  [ ("pk-u", List.assoc "pk-u" B18_pkrx.stims) ]
  @ List.filter (fun (n, _) -> not (List.mem n [ "s11-r0"; "s11-sh29-late"; "s11-i26-x15" ])) B24_s11.stims

let gen dir =
  (try Sys.mkdir dir 0o755 with Sys_error _ -> ());
  let buf = Buffer.create 1024 in
  Buffer.add_string buf
    "# W7-S11 lockstep set (test/lockstep/s11/s11set.exe gen; docs/plans/w7-s11/README.md). Columns: set name cores kind seed rows md5.\n";
  let bad = ref false in
  List.iter
    (fun (name, st) ->
       match Lazy.force st with
       | exception e -> bad := true; print_endline (sp "S11GEN ERROR %s: %s" name (Printexc.to_string e))
       | t ->
         let fl = Filename.concat dir (name ^ ".stim") in
         S.write fl t;
         let md5 = Digest.to_hex (Digest.file fl) in
         let rows = Array.length t.S.rows in
         Buffer.add_string buf (sp "s11 %s 3 dir - %d %s\n" name rows md5);
         print_endline (sp "S11GEN %s rows=%d" name rows))
    set;
  Out_channel.with_open_bin (Filename.concat dir "sets.txt") (fun oc -> Out_channel.output_string oc (Buffer.contents buf));
  if !bad then exit 2;
  print_endline (sp "S11GEN OK %d stimuli" (List.length set))

let () =
  match Sys.argv with
  | [| _; "gen"; dir |] -> gen dir
  | _ -> prerr_endline "usage: s11set.exe gen DIR"; exit 2
