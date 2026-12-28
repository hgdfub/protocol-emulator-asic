(* The model-as-RTL adapter (README H.6): a second model instance presented under the RTL names of a mapping.
   Every mapping row is inverted: the adapter holds, under the row's RTL name, the value the comparator
   expects from a correct RTL (node: the value; signed: the two's-complement pattern; cpl: value XOR init;
   acc_as_r: max(NCO_PER, 0x100) - ACC; fifo: a storage memory whose read pointer rotates with the row, the
   entries from it and seeded garbage elsewhere). Don't-care port fields (ADDR with paddr = None, DIN with
   WEN = 0), DOUT while the model gives X, and FIFO words outside the count hold seeded garbage. The adapter
   model is stepped in [apply] with M as its V input: the model's own readback stage replaces the masked bits
   (tools/ditto/drive.ml), so a correct RTL sees M.
   W7-R4M (MAPPING.md section 3, derive): a derive row has no node of its own; the adapter presents, before the edge,
   the nodes of its terms' rows (node, signed, cpl) with the model's state the row starts from: the export before the
   step, or in a reset row the reset state (the export after the reset step), as an RTL whose flip-flops are cleared
   asynchronously shows it in every reset row (README H.4). *)
open Modelrun_model

let sp = Printf.sprintf
let b2i b = if b then 1 else 0

(* widths of signed rows: the register widths the RTL would have *)
(* "prog_sram_<k>_standin_mem" -> Some k (Scanf %d would also eat the "_" that follows the digit) *)
let prog_mem_index n =
  let p = "prog_sram_" and s = "_standin_mem" in
  let ln = String.length n and lp = String.length p and ls = String.length s in
  if ln = lp + 1 + ls && String.sub n 0 lp = p && String.sub n (lp + 1) ls = s && n.[lp] >= '0' && n.[lp] <= '2' then
    Some (Char.code n.[lp] - Char.code '0')
  else None

let signed_width item =
  if item = "LATCH.ERR" then 9
  else if String.length item > 4 && String.sub item (String.length item - 4) 4 = ".ACC" then 25
  else 16

let create ?(seed = 1) ~(build : Model.build) ~(mapping : Mapping.t) () : Rtl.t =
  let s = Model.create ~build () in
  let rng = Random.State.make [| seed; 0x4c53 |] in
  let garbage () = Random.State.int rng 0x10000 in
  let depth = build.Model.fifo_depth in
  let row = ref 0 in
  let outs = ref None and post = ref None and post_tbl_v : (string, Model.field) Hashtbl.t = Hashtbl.create 512 in
  let pre_tbl : (string, unit -> int option) Hashtbl.t = Hashtbl.create 64 in
  let post_tbl : (string, unit -> int option) Hashtbl.t = Hashtbl.create 512 in
  let mems : (string, int array) Hashtbl.t = Hashtbl.create 16 in
  let fifo_rows = ref [] in
  let widths : (string, int) Hashtbl.t = Hashtbl.create 8 in
  (* W7-R4M: the state a row starts from, for the terms of derive rows (filled in [apply] only when a derive row exists) *)
  let pre_ex : (string, Model.field) Hashtbl.t = Hashtbl.create 512 in
  let need_pre_ex = ref false in
  let fill_pre_ex e = Hashtbl.reset pre_ex; List.iter (fun (n, f) -> if not (Hashtbl.mem pre_ex n) then Hashtbl.replace pre_ex n f) e in
  let o () = match !outs with Some o -> o | None -> failwith "Model_rtl: read before apply" in
  let ex () = match !post with Some e -> e | None -> failwith "Model_rtl: read_post before edge" in
  let field name = ignore (ex ()); match Hashtbl.find_opt post_tbl_v name with Some (Model.V x) -> Some x | Some _ -> Some (garbage ()) | None -> None in
  let pre_value item =
    match String.split_on_char '.' item with
    | [ "pad"; "uo_out" ] -> fun () -> Some ((o ()).Model.uo_out land 0x7F)
    | [ "pad"; "uio_out" ] -> fun () -> Some (o ()).Model.uio_out
    | [ "pad"; "uio_oe" ] -> fun () -> Some (o ()).Model.uio_oe
    | [ "pc"; n ] -> let n = int_of_string n in fun () -> Some (o ()).Model.pcs.(n)
    | [ "port"; n; f ] ->
      let n = int_of_string n in
      let p () = (o ()).Model.ports.(n) in
      (match f with
       | "MEN" -> fun () -> Some (b2i (p ()).Model.men)
       | "WEN" -> fun () -> Some (b2i (p ()).Model.wen)
       | "REN" -> fun () -> Some (b2i (p ()).Model.ren)
       | "ADDR" -> fun () -> (match (p ()).Model.paddr with Some a -> Some a | None -> Some (garbage () land 0xFF))
       | "DIN" -> fun () -> if (p ()).Model.wen then Some (p ()).Model.din else Some (garbage ())
       | _ -> invalid_arg item)
    | [ "mon"; n; f ] ->
      let n = int_of_string n in
      let m () = (o ()).Model.mons.(n) in
      let g =
        match f with
        | "refetch" -> fun (x : Model.mon) -> x.Model.refetch
        | "issue" -> fun x -> x.Model.issue
        | "stall" -> fun x -> x.Model.stall
        | "retire" -> fun x -> x.Model.retire
        | "trap" -> fun x -> x.Model.trap
        | "hold" -> fun x -> x.Model.hold
        | "halted" -> fun x -> x.Model.halted_c
        | _ -> invalid_arg item
      in
      fun () -> Some (b2i (g (m ())))
    | _ -> invalid_arg item
  in
  let is_pre item = List.mem item Mapping.pre_items in
  List.iter
    (fun (item, src) ->
       if is_pre item then
         (match src with
          | Mapping.Node n -> Hashtbl.replace pre_tbl n (pre_value item)
          | Mapping.Signed n -> Hashtbl.replace widths n 16; Hashtbl.replace pre_tbl n (fun () -> Option.map (fun x -> x land 0xFFFF) (pre_value item ()))
          | Mapping.Cpl (n, init) -> Hashtbl.replace pre_tbl n (fun () -> Option.map (fun x -> x lxor init) (pre_value item ()))
          | Mapping.Acc_as_r n | Mapping.Fifo (n, _) -> Hashtbl.replace pre_tbl n (fun () -> None)
          | Mapping.Const0 -> ()
          | Mapping.Derive terms ->
            need_pre_ex := true;
            List.iter
              (fun (t, _) ->
                 let v () = match Hashtbl.find_opt pre_ex t with Some (Model.V x) -> Some x | Some _ -> Some (garbage ()) | None -> None in
                 match Mapping.find mapping t with
                 | Some (Mapping.Node n) -> Hashtbl.replace pre_tbl n v
                 | Some (Mapping.Signed n) -> let w = signed_width t in Hashtbl.replace pre_tbl n (fun () -> Option.map (fun x -> x land ((1 lsl w) - 1)) (v ()))
                 | Some (Mapping.Cpl (n, init)) -> Hashtbl.replace pre_tbl n (fun () -> Option.map (fun x -> x lxor init) (v ()))
                 | _ -> ())
              terms)
       else
         match src with
         | Mapping.Node n -> Hashtbl.replace post_tbl n (fun () -> field item)
         | Mapping.Signed n ->
           let w = signed_width item in
           Hashtbl.replace widths n w;
           Hashtbl.replace post_tbl n (fun () -> Option.map (fun x -> x land ((1 lsl w) - 1)) (field item))
         | Mapping.Cpl (n, init) -> Hashtbl.replace post_tbl n (fun () -> Option.map (fun x -> x lxor init) (field item))
         | Mapping.Acc_as_r n ->
           let core = Char.code item.[4] - Char.code '0' in
           Hashtbl.replace post_tbl n (fun () -> Compare.expected_r (ex ()) ~core)
         | Mapping.Fifo (mem, rd) ->
           let a = Array.init depth (fun _ -> garbage ()) in
           Hashtbl.replace mems mem a;
           (* the register-array form (MAPPING.md section 3): storage word s is also register MEM_<s> *)
           if Mapping.reg_array mem <> None then
             for s = 0 to depth - 1 do Hashtbl.replace post_tbl (Mapping.reg_array_name mem s) (fun () -> ignore (ex ()); Some a.(s)) done;
           fifo_rows := (item, mem, rd) :: !fifo_rows;
           Hashtbl.replace post_tbl rd (fun () -> Some ((!row + seed) mod depth))
         | Mapping.Const0 | Mapping.Derive _ -> ())
    mapping.Mapping.rows;
  (* the program SRAM arrays of the internal rows that name one *)
  List.iter
    (fun (n, _) ->
       match prog_mem_index n with
       | Some k when k >= 0 && k < 3 -> Hashtbl.replace mems n [||]
       | _ -> (
           (* the stall register of a core (rd RD-01): the adapter model's stalling bit after the row *)
           match List.find_opt (fun c -> n = sp "core%d_stalling" c) [ 0; 1; 2 ] with
           | Some c -> Hashtbl.replace post_tbl n (fun () -> ignore (ex ()); Some (b2i s.Model.cores.(c).Model.stalling))
           | None -> ()))
    mapping.Mapping.internal;
  let prog_mem n = prog_mem_index n in
  let fill_fifos () =
    List.iter
      (fun (item, mem, _) ->
         let a = Hashtbl.find mems mem in
         for i = 0 to Array.length a - 1 do a.(i) <- garbage () done;
         let rd = (!row + seed) mod depth in
         let count = match field (item ^ ".COUNT") with Some c -> c | None -> 0 in
         for k = 0 to min count depth - 1 do
           match field (sp "%s.%d" item k) with Some w -> a.((rd + k) mod depth) <- w | None -> ()
         done)
      !fifo_rows
  in
  let input_ports =
    let i = mapping.Mapping.inputs in
    Option.to_list i.Mapping.rst_sync_n @ Option.to_list i.Mapping.m
    @ (match i.Mapping.op with Some (a, b, c, d) -> [ a; b; c; d ] | None -> [])
    @ i.Mapping.zeros
  in
  let registers =
    List.sort_uniq compare
      (List.concat_map (fun (_, src) -> Mapping.nodes_d ~depth src) mapping.Mapping.rows @ List.map fst mapping.Mapping.internal
       |> List.filter (fun n -> (Hashtbl.mem pre_tbl n || Hashtbl.mem post_tbl n || Hashtbl.mem mems n) && Mapping.reg_array n = None))
  in
  let resolves n = Hashtbl.mem pre_tbl n || Hashtbl.mem post_tbl n || Hashtbl.mem mems n || List.mem n input_ports in
  { Rtl.side = "model";
    registers;
    input_ports;
    resolves;
    width = (fun n -> match Hashtbl.find_opt widths n with Some w -> Some w | None -> if resolves n then Some 32 else None);
    apply =
      (fun ~row:k ~rst ~first:_ ~m ~op ->
         row := k;
         let is_rst = rst <> Stim.Run in
         (* the state before the step is the export after the previous row's edge, if there was one *)
         if !need_pre_ex && not is_rst then fill_pre_ex (match !post with Some e -> e | None -> Model.export s);
         post := None;
         outs := Some (Model.step s ~rst:is_rst ~v:m ?op ());
         if !need_pre_ex && is_rst then fill_pre_ex (Model.export s));
    read_pre =
      (fun n ->
         match Hashtbl.find_opt pre_tbl n with
         | Some f -> f ()
         | None -> None);
    edge =
      (fun () ->
         let e = Model.export s in
         post := Some e;
         Hashtbl.reset post_tbl_v;
         List.iter (fun (n, f) -> if not (Hashtbl.mem post_tbl_v n) then Hashtbl.replace post_tbl_v n f) e;
         fill_fifos ());
    read_post = (fun n -> match Hashtbl.find_opt post_tbl n with Some f -> f () | None -> None);
    read_mem =
      (fun n a ->
         match prog_mem n with
         | Some k when Hashtbl.mem mems n -> if a >= 0 && a < Array.length s.Model.mem.(k) then Some s.Model.mem.(k).(a) else None
         | _ -> (
             match Hashtbl.find_opt mems n with
             | Some arr when a >= 0 && a < Array.length arr -> Some arr.(a)
             | _ -> None));
    mem_size =
      (fun n ->
         match prog_mem n with
         | Some k when Hashtbl.mem mems n -> Some (Array.length s.Model.mem.(k))
         | _ -> Option.map Array.length (Hashtbl.find_opt mems n)) }
