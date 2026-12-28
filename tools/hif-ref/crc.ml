(* CRC-16/IBM-3740 (CRC-16/CCITT-FALSE), A.10.2: poly 0x1021, init 0xFFFF, no reflection, no final XOR. *)
let init = 0xFFFF

let update_byte crc b =
  let c = ref ((crc lxor ((b land 0xFF) lsl 8)) land 0xFFFF) in
  for _ = 1 to 8 do
    c := if !c land 0x8000 <> 0 then ((!c lsl 1) lxor 0x1021) land 0xFFFF else (!c lsl 1) land 0xFFFF
  done;
  !c

let of_bytes l = List.fold_left update_byte init l

(* One accepted program word: bytes {000000, core[1:0]}, pc, word[15:8], word[7:0]. *)
let program_word crc ~core ~pc ~word =
  List.fold_left update_byte crc [ core land 3; pc land 0xFF; (word lsr 8) land 0xFF; word land 0xFF ]
