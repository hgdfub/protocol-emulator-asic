// L6 by one-step induction: the frozen top (instance t) unchanged, plus lemmas. Every lemma is an assertion.
module ind_top (input clk, input rst_n, input [7:0] ui_a, input [7:0] uio_a);
  w7f4_t4_top t (.clk(clk), .rst_n(rst_n), .ui_a(ui_a), .uio_a(uio_a));
  wire         rs;     // @B t.a.u_reset_sync$rs_sync
  wire         rsq;    // @B t.rs_q
  wire [3:0]   q;      // @B t.a.u_recorder$rec_q
  wire [1:0]   st;     // @B t.a.u_recorder$rec_state_q
  wire [9:0]   count;  // @B t.a.u_recorder$rec_count
  wire [9:0]   wcnt;   // @B t.a.u_recorder$rec_wcnt_q
  wire         nwv;    // @B t.a.u_recorder$rec_nwv
  wire [2:0]   cl;     // @B t.a.u_recorder$rec_close_left
  wire         ovf;    // @B t.a.u_recorder$rec_ovf_q
  wire         started; // @B t.a.u_recorder$rec_started
  wire [8:0]   wp;     // @B t.a.u_recorder$rec_wp
  wire [8:0]   rp;     // @B t.a.u_recorder$rec_rp
  wire [15:0]  dout;   // @B t.a_dout
  wire [15:0]  f0;     // @B t.a.u_recorder$rec_ffq_0
  wire [15:0]  f1;     // @B t.a.u_recorder$rec_ffq_1
  wire [15:0]  f2;     // @B t.a.u_recorder$rec_ffq_2
  wire [15:0]  f3;     // @B t.a.u_recorder$rec_ffq_3
  wire [15:0]  f4;     // @B t.a.u_recorder$rec_ffq_4
  wire [15:0]  f5;     // @B t.a.u_recorder$rec_ffq_5
  wire [15:0]  f6;     // @B t.a.u_recorder$rec_ffq_6
  wire [15:0]  f7;     // @B t.a.u_recorder$rec_ffq_7
  wire [15:0]  f8;     // @B t.a.u_recorder$rec_ffq_8
  wire [15:0]  f9;     // @B t.a.u_recorder$rec_ffq_9
  wire [15:0]  f10;    // @B t.a.u_recorder$rec_ffq_10
  wire [15:0]  f11;    // @B t.a.u_recorder$rec_ffq_11
  wire [3:0]   tq_p;   // @B t.q_p
  wire         twen_p; // @B t.wen_p
  wire [3:0]   bq_p;   // @B t.bun_a.q_p
  wire         bwen_p; // @B t.bun_a.wen_p
  wire         brs_p;  // @B t.bun_a.rs_p
  wire         bseen;  // @B t.bun_a.seen
  wire         org;    // @B t.org
  wire [3:0]   e;      // @B t.e
  wire [10:0]  lf_K; // @B t.lf.K
  wire [10:0]  lf_g; // @B t.lf.gen
  wire [10:0]  lf_d; // @B t.lf.del
  wire [15:0]  lf_w; // @B t.lf.shw
  wire         lf_v; // @B t.lf.shv
  wire [10:0]  ls_K; // @B t.ls.K
  wire [10:0]  ls_g; // @B t.ls.gen
  wire [10:0]  ls_d; // @B t.ls.del
  wire [15:0]  ls_w; // @B t.ls.shw
  wire         ls_v; // @B t.ls.shv
  wire [2:0]   bytec;  // @B t.a.u_host_if$hif_bytec
  wire [7:0]   cmd;    // @B t.a.u_host_if$hif_cmd
  wire         rf;     // @B t.a.u_host_if$hif_ref
  wire         ign;    // @B t.a.u_host_if$hif_ign
  wire [8191:0] mem_flat;  // @MEM (mw_<i> = record-SRAM word i, bound by gen_ind.py)
  wire [15:0] mw_0; assign mem_flat[15:0] = mw_0;
  wire [15:0] mw_1; assign mem_flat[31:16] = mw_1;
  wire [15:0] mw_2; assign mem_flat[47:32] = mw_2;
  wire [15:0] mw_3; assign mem_flat[63:48] = mw_3;
  wire [15:0] mw_4; assign mem_flat[79:64] = mw_4;
  wire [15:0] mw_5; assign mem_flat[95:80] = mw_5;
  wire [15:0] mw_6; assign mem_flat[111:96] = mw_6;
  wire [15:0] mw_7; assign mem_flat[127:112] = mw_7;
  wire [15:0] mw_8; assign mem_flat[143:128] = mw_8;
  wire [15:0] mw_9; assign mem_flat[159:144] = mw_9;
  wire [15:0] mw_10; assign mem_flat[175:160] = mw_10;
  wire [15:0] mw_11; assign mem_flat[191:176] = mw_11;
  wire [15:0] mw_12; assign mem_flat[207:192] = mw_12;
  wire [15:0] mw_13; assign mem_flat[223:208] = mw_13;
  wire [15:0] mw_14; assign mem_flat[239:224] = mw_14;
  wire [15:0] mw_15; assign mem_flat[255:240] = mw_15;
  wire [15:0] mw_16; assign mem_flat[271:256] = mw_16;
  wire [15:0] mw_17; assign mem_flat[287:272] = mw_17;
  wire [15:0] mw_18; assign mem_flat[303:288] = mw_18;
  wire [15:0] mw_19; assign mem_flat[319:304] = mw_19;
  wire [15:0] mw_20; assign mem_flat[335:320] = mw_20;
  wire [15:0] mw_21; assign mem_flat[351:336] = mw_21;
  wire [15:0] mw_22; assign mem_flat[367:352] = mw_22;
  wire [15:0] mw_23; assign mem_flat[383:368] = mw_23;
  wire [15:0] mw_24; assign mem_flat[399:384] = mw_24;
  wire [15:0] mw_25; assign mem_flat[415:400] = mw_25;
  wire [15:0] mw_26; assign mem_flat[431:416] = mw_26;
  wire [15:0] mw_27; assign mem_flat[447:432] = mw_27;
  wire [15:0] mw_28; assign mem_flat[463:448] = mw_28;
  wire [15:0] mw_29; assign mem_flat[479:464] = mw_29;
  wire [15:0] mw_30; assign mem_flat[495:480] = mw_30;
  wire [15:0] mw_31; assign mem_flat[511:496] = mw_31;
  wire [15:0] mw_32; assign mem_flat[527:512] = mw_32;
  wire [15:0] mw_33; assign mem_flat[543:528] = mw_33;
  wire [15:0] mw_34; assign mem_flat[559:544] = mw_34;
  wire [15:0] mw_35; assign mem_flat[575:560] = mw_35;
  wire [15:0] mw_36; assign mem_flat[591:576] = mw_36;
  wire [15:0] mw_37; assign mem_flat[607:592] = mw_37;
  wire [15:0] mw_38; assign mem_flat[623:608] = mw_38;
  wire [15:0] mw_39; assign mem_flat[639:624] = mw_39;
  wire [15:0] mw_40; assign mem_flat[655:640] = mw_40;
  wire [15:0] mw_41; assign mem_flat[671:656] = mw_41;
  wire [15:0] mw_42; assign mem_flat[687:672] = mw_42;
  wire [15:0] mw_43; assign mem_flat[703:688] = mw_43;
  wire [15:0] mw_44; assign mem_flat[719:704] = mw_44;
  wire [15:0] mw_45; assign mem_flat[735:720] = mw_45;
  wire [15:0] mw_46; assign mem_flat[751:736] = mw_46;
  wire [15:0] mw_47; assign mem_flat[767:752] = mw_47;
  wire [15:0] mw_48; assign mem_flat[783:768] = mw_48;
  wire [15:0] mw_49; assign mem_flat[799:784] = mw_49;
  wire [15:0] mw_50; assign mem_flat[815:800] = mw_50;
  wire [15:0] mw_51; assign mem_flat[831:816] = mw_51;
  wire [15:0] mw_52; assign mem_flat[847:832] = mw_52;
  wire [15:0] mw_53; assign mem_flat[863:848] = mw_53;
  wire [15:0] mw_54; assign mem_flat[879:864] = mw_54;
  wire [15:0] mw_55; assign mem_flat[895:880] = mw_55;
  wire [15:0] mw_56; assign mem_flat[911:896] = mw_56;
  wire [15:0] mw_57; assign mem_flat[927:912] = mw_57;
  wire [15:0] mw_58; assign mem_flat[943:928] = mw_58;
  wire [15:0] mw_59; assign mem_flat[959:944] = mw_59;
  wire [15:0] mw_60; assign mem_flat[975:960] = mw_60;
  wire [15:0] mw_61; assign mem_flat[991:976] = mw_61;
  wire [15:0] mw_62; assign mem_flat[1007:992] = mw_62;
  wire [15:0] mw_63; assign mem_flat[1023:1008] = mw_63;
  wire [15:0] mw_64; assign mem_flat[1039:1024] = mw_64;
  wire [15:0] mw_65; assign mem_flat[1055:1040] = mw_65;
  wire [15:0] mw_66; assign mem_flat[1071:1056] = mw_66;
  wire [15:0] mw_67; assign mem_flat[1087:1072] = mw_67;
  wire [15:0] mw_68; assign mem_flat[1103:1088] = mw_68;
  wire [15:0] mw_69; assign mem_flat[1119:1104] = mw_69;
  wire [15:0] mw_70; assign mem_flat[1135:1120] = mw_70;
  wire [15:0] mw_71; assign mem_flat[1151:1136] = mw_71;
  wire [15:0] mw_72; assign mem_flat[1167:1152] = mw_72;
  wire [15:0] mw_73; assign mem_flat[1183:1168] = mw_73;
  wire [15:0] mw_74; assign mem_flat[1199:1184] = mw_74;
  wire [15:0] mw_75; assign mem_flat[1215:1200] = mw_75;
  wire [15:0] mw_76; assign mem_flat[1231:1216] = mw_76;
  wire [15:0] mw_77; assign mem_flat[1247:1232] = mw_77;
  wire [15:0] mw_78; assign mem_flat[1263:1248] = mw_78;
  wire [15:0] mw_79; assign mem_flat[1279:1264] = mw_79;
  wire [15:0] mw_80; assign mem_flat[1295:1280] = mw_80;
  wire [15:0] mw_81; assign mem_flat[1311:1296] = mw_81;
  wire [15:0] mw_82; assign mem_flat[1327:1312] = mw_82;
  wire [15:0] mw_83; assign mem_flat[1343:1328] = mw_83;
  wire [15:0] mw_84; assign mem_flat[1359:1344] = mw_84;
  wire [15:0] mw_85; assign mem_flat[1375:1360] = mw_85;
  wire [15:0] mw_86; assign mem_flat[1391:1376] = mw_86;
  wire [15:0] mw_87; assign mem_flat[1407:1392] = mw_87;
  wire [15:0] mw_88; assign mem_flat[1423:1408] = mw_88;
  wire [15:0] mw_89; assign mem_flat[1439:1424] = mw_89;
  wire [15:0] mw_90; assign mem_flat[1455:1440] = mw_90;
  wire [15:0] mw_91; assign mem_flat[1471:1456] = mw_91;
  wire [15:0] mw_92; assign mem_flat[1487:1472] = mw_92;
  wire [15:0] mw_93; assign mem_flat[1503:1488] = mw_93;
  wire [15:0] mw_94; assign mem_flat[1519:1504] = mw_94;
  wire [15:0] mw_95; assign mem_flat[1535:1520] = mw_95;
  wire [15:0] mw_96; assign mem_flat[1551:1536] = mw_96;
  wire [15:0] mw_97; assign mem_flat[1567:1552] = mw_97;
  wire [15:0] mw_98; assign mem_flat[1583:1568] = mw_98;
  wire [15:0] mw_99; assign mem_flat[1599:1584] = mw_99;
  wire [15:0] mw_100; assign mem_flat[1615:1600] = mw_100;
  wire [15:0] mw_101; assign mem_flat[1631:1616] = mw_101;
  wire [15:0] mw_102; assign mem_flat[1647:1632] = mw_102;
  wire [15:0] mw_103; assign mem_flat[1663:1648] = mw_103;
  wire [15:0] mw_104; assign mem_flat[1679:1664] = mw_104;
  wire [15:0] mw_105; assign mem_flat[1695:1680] = mw_105;
  wire [15:0] mw_106; assign mem_flat[1711:1696] = mw_106;
  wire [15:0] mw_107; assign mem_flat[1727:1712] = mw_107;
  wire [15:0] mw_108; assign mem_flat[1743:1728] = mw_108;
  wire [15:0] mw_109; assign mem_flat[1759:1744] = mw_109;
  wire [15:0] mw_110; assign mem_flat[1775:1760] = mw_110;
  wire [15:0] mw_111; assign mem_flat[1791:1776] = mw_111;
  wire [15:0] mw_112; assign mem_flat[1807:1792] = mw_112;
  wire [15:0] mw_113; assign mem_flat[1823:1808] = mw_113;
  wire [15:0] mw_114; assign mem_flat[1839:1824] = mw_114;
  wire [15:0] mw_115; assign mem_flat[1855:1840] = mw_115;
  wire [15:0] mw_116; assign mem_flat[1871:1856] = mw_116;
  wire [15:0] mw_117; assign mem_flat[1887:1872] = mw_117;
  wire [15:0] mw_118; assign mem_flat[1903:1888] = mw_118;
  wire [15:0] mw_119; assign mem_flat[1919:1904] = mw_119;
  wire [15:0] mw_120; assign mem_flat[1935:1920] = mw_120;
  wire [15:0] mw_121; assign mem_flat[1951:1936] = mw_121;
  wire [15:0] mw_122; assign mem_flat[1967:1952] = mw_122;
  wire [15:0] mw_123; assign mem_flat[1983:1968] = mw_123;
  wire [15:0] mw_124; assign mem_flat[1999:1984] = mw_124;
  wire [15:0] mw_125; assign mem_flat[2015:2000] = mw_125;
  wire [15:0] mw_126; assign mem_flat[2031:2016] = mw_126;
  wire [15:0] mw_127; assign mem_flat[2047:2032] = mw_127;
  wire [15:0] mw_128; assign mem_flat[2063:2048] = mw_128;
  wire [15:0] mw_129; assign mem_flat[2079:2064] = mw_129;
  wire [15:0] mw_130; assign mem_flat[2095:2080] = mw_130;
  wire [15:0] mw_131; assign mem_flat[2111:2096] = mw_131;
  wire [15:0] mw_132; assign mem_flat[2127:2112] = mw_132;
  wire [15:0] mw_133; assign mem_flat[2143:2128] = mw_133;
  wire [15:0] mw_134; assign mem_flat[2159:2144] = mw_134;
  wire [15:0] mw_135; assign mem_flat[2175:2160] = mw_135;
  wire [15:0] mw_136; assign mem_flat[2191:2176] = mw_136;
  wire [15:0] mw_137; assign mem_flat[2207:2192] = mw_137;
  wire [15:0] mw_138; assign mem_flat[2223:2208] = mw_138;
  wire [15:0] mw_139; assign mem_flat[2239:2224] = mw_139;
  wire [15:0] mw_140; assign mem_flat[2255:2240] = mw_140;
  wire [15:0] mw_141; assign mem_flat[2271:2256] = mw_141;
  wire [15:0] mw_142; assign mem_flat[2287:2272] = mw_142;
  wire [15:0] mw_143; assign mem_flat[2303:2288] = mw_143;
  wire [15:0] mw_144; assign mem_flat[2319:2304] = mw_144;
  wire [15:0] mw_145; assign mem_flat[2335:2320] = mw_145;
  wire [15:0] mw_146; assign mem_flat[2351:2336] = mw_146;
  wire [15:0] mw_147; assign mem_flat[2367:2352] = mw_147;
  wire [15:0] mw_148; assign mem_flat[2383:2368] = mw_148;
  wire [15:0] mw_149; assign mem_flat[2399:2384] = mw_149;
  wire [15:0] mw_150; assign mem_flat[2415:2400] = mw_150;
  wire [15:0] mw_151; assign mem_flat[2431:2416] = mw_151;
  wire [15:0] mw_152; assign mem_flat[2447:2432] = mw_152;
  wire [15:0] mw_153; assign mem_flat[2463:2448] = mw_153;
  wire [15:0] mw_154; assign mem_flat[2479:2464] = mw_154;
  wire [15:0] mw_155; assign mem_flat[2495:2480] = mw_155;
  wire [15:0] mw_156; assign mem_flat[2511:2496] = mw_156;
  wire [15:0] mw_157; assign mem_flat[2527:2512] = mw_157;
  wire [15:0] mw_158; assign mem_flat[2543:2528] = mw_158;
  wire [15:0] mw_159; assign mem_flat[2559:2544] = mw_159;
  wire [15:0] mw_160; assign mem_flat[2575:2560] = mw_160;
  wire [15:0] mw_161; assign mem_flat[2591:2576] = mw_161;
  wire [15:0] mw_162; assign mem_flat[2607:2592] = mw_162;
  wire [15:0] mw_163; assign mem_flat[2623:2608] = mw_163;
  wire [15:0] mw_164; assign mem_flat[2639:2624] = mw_164;
  wire [15:0] mw_165; assign mem_flat[2655:2640] = mw_165;
  wire [15:0] mw_166; assign mem_flat[2671:2656] = mw_166;
  wire [15:0] mw_167; assign mem_flat[2687:2672] = mw_167;
  wire [15:0] mw_168; assign mem_flat[2703:2688] = mw_168;
  wire [15:0] mw_169; assign mem_flat[2719:2704] = mw_169;
  wire [15:0] mw_170; assign mem_flat[2735:2720] = mw_170;
  wire [15:0] mw_171; assign mem_flat[2751:2736] = mw_171;
  wire [15:0] mw_172; assign mem_flat[2767:2752] = mw_172;
  wire [15:0] mw_173; assign mem_flat[2783:2768] = mw_173;
  wire [15:0] mw_174; assign mem_flat[2799:2784] = mw_174;
  wire [15:0] mw_175; assign mem_flat[2815:2800] = mw_175;
  wire [15:0] mw_176; assign mem_flat[2831:2816] = mw_176;
  wire [15:0] mw_177; assign mem_flat[2847:2832] = mw_177;
  wire [15:0] mw_178; assign mem_flat[2863:2848] = mw_178;
  wire [15:0] mw_179; assign mem_flat[2879:2864] = mw_179;
  wire [15:0] mw_180; assign mem_flat[2895:2880] = mw_180;
  wire [15:0] mw_181; assign mem_flat[2911:2896] = mw_181;
  wire [15:0] mw_182; assign mem_flat[2927:2912] = mw_182;
  wire [15:0] mw_183; assign mem_flat[2943:2928] = mw_183;
  wire [15:0] mw_184; assign mem_flat[2959:2944] = mw_184;
  wire [15:0] mw_185; assign mem_flat[2975:2960] = mw_185;
  wire [15:0] mw_186; assign mem_flat[2991:2976] = mw_186;
  wire [15:0] mw_187; assign mem_flat[3007:2992] = mw_187;
  wire [15:0] mw_188; assign mem_flat[3023:3008] = mw_188;
  wire [15:0] mw_189; assign mem_flat[3039:3024] = mw_189;
  wire [15:0] mw_190; assign mem_flat[3055:3040] = mw_190;
  wire [15:0] mw_191; assign mem_flat[3071:3056] = mw_191;
  wire [15:0] mw_192; assign mem_flat[3087:3072] = mw_192;
  wire [15:0] mw_193; assign mem_flat[3103:3088] = mw_193;
  wire [15:0] mw_194; assign mem_flat[3119:3104] = mw_194;
  wire [15:0] mw_195; assign mem_flat[3135:3120] = mw_195;
  wire [15:0] mw_196; assign mem_flat[3151:3136] = mw_196;
  wire [15:0] mw_197; assign mem_flat[3167:3152] = mw_197;
  wire [15:0] mw_198; assign mem_flat[3183:3168] = mw_198;
  wire [15:0] mw_199; assign mem_flat[3199:3184] = mw_199;
  wire [15:0] mw_200; assign mem_flat[3215:3200] = mw_200;
  wire [15:0] mw_201; assign mem_flat[3231:3216] = mw_201;
  wire [15:0] mw_202; assign mem_flat[3247:3232] = mw_202;
  wire [15:0] mw_203; assign mem_flat[3263:3248] = mw_203;
  wire [15:0] mw_204; assign mem_flat[3279:3264] = mw_204;
  wire [15:0] mw_205; assign mem_flat[3295:3280] = mw_205;
  wire [15:0] mw_206; assign mem_flat[3311:3296] = mw_206;
  wire [15:0] mw_207; assign mem_flat[3327:3312] = mw_207;
  wire [15:0] mw_208; assign mem_flat[3343:3328] = mw_208;
  wire [15:0] mw_209; assign mem_flat[3359:3344] = mw_209;
  wire [15:0] mw_210; assign mem_flat[3375:3360] = mw_210;
  wire [15:0] mw_211; assign mem_flat[3391:3376] = mw_211;
  wire [15:0] mw_212; assign mem_flat[3407:3392] = mw_212;
  wire [15:0] mw_213; assign mem_flat[3423:3408] = mw_213;
  wire [15:0] mw_214; assign mem_flat[3439:3424] = mw_214;
  wire [15:0] mw_215; assign mem_flat[3455:3440] = mw_215;
  wire [15:0] mw_216; assign mem_flat[3471:3456] = mw_216;
  wire [15:0] mw_217; assign mem_flat[3487:3472] = mw_217;
  wire [15:0] mw_218; assign mem_flat[3503:3488] = mw_218;
  wire [15:0] mw_219; assign mem_flat[3519:3504] = mw_219;
  wire [15:0] mw_220; assign mem_flat[3535:3520] = mw_220;
  wire [15:0] mw_221; assign mem_flat[3551:3536] = mw_221;
  wire [15:0] mw_222; assign mem_flat[3567:3552] = mw_222;
  wire [15:0] mw_223; assign mem_flat[3583:3568] = mw_223;
  wire [15:0] mw_224; assign mem_flat[3599:3584] = mw_224;
  wire [15:0] mw_225; assign mem_flat[3615:3600] = mw_225;
  wire [15:0] mw_226; assign mem_flat[3631:3616] = mw_226;
  wire [15:0] mw_227; assign mem_flat[3647:3632] = mw_227;
  wire [15:0] mw_228; assign mem_flat[3663:3648] = mw_228;
  wire [15:0] mw_229; assign mem_flat[3679:3664] = mw_229;
  wire [15:0] mw_230; assign mem_flat[3695:3680] = mw_230;
  wire [15:0] mw_231; assign mem_flat[3711:3696] = mw_231;
  wire [15:0] mw_232; assign mem_flat[3727:3712] = mw_232;
  wire [15:0] mw_233; assign mem_flat[3743:3728] = mw_233;
  wire [15:0] mw_234; assign mem_flat[3759:3744] = mw_234;
  wire [15:0] mw_235; assign mem_flat[3775:3760] = mw_235;
  wire [15:0] mw_236; assign mem_flat[3791:3776] = mw_236;
  wire [15:0] mw_237; assign mem_flat[3807:3792] = mw_237;
  wire [15:0] mw_238; assign mem_flat[3823:3808] = mw_238;
  wire [15:0] mw_239; assign mem_flat[3839:3824] = mw_239;
  wire [15:0] mw_240; assign mem_flat[3855:3840] = mw_240;
  wire [15:0] mw_241; assign mem_flat[3871:3856] = mw_241;
  wire [15:0] mw_242; assign mem_flat[3887:3872] = mw_242;
  wire [15:0] mw_243; assign mem_flat[3903:3888] = mw_243;
  wire [15:0] mw_244; assign mem_flat[3919:3904] = mw_244;
  wire [15:0] mw_245; assign mem_flat[3935:3920] = mw_245;
  wire [15:0] mw_246; assign mem_flat[3951:3936] = mw_246;
  wire [15:0] mw_247; assign mem_flat[3967:3952] = mw_247;
  wire [15:0] mw_248; assign mem_flat[3983:3968] = mw_248;
  wire [15:0] mw_249; assign mem_flat[3999:3984] = mw_249;
  wire [15:0] mw_250; assign mem_flat[4015:4000] = mw_250;
  wire [15:0] mw_251; assign mem_flat[4031:4016] = mw_251;
  wire [15:0] mw_252; assign mem_flat[4047:4032] = mw_252;
  wire [15:0] mw_253; assign mem_flat[4063:4048] = mw_253;
  wire [15:0] mw_254; assign mem_flat[4079:4064] = mw_254;
  wire [15:0] mw_255; assign mem_flat[4095:4080] = mw_255;
  wire [15:0] mw_256; assign mem_flat[4111:4096] = mw_256;
  wire [15:0] mw_257; assign mem_flat[4127:4112] = mw_257;
  wire [15:0] mw_258; assign mem_flat[4143:4128] = mw_258;
  wire [15:0] mw_259; assign mem_flat[4159:4144] = mw_259;
  wire [15:0] mw_260; assign mem_flat[4175:4160] = mw_260;
  wire [15:0] mw_261; assign mem_flat[4191:4176] = mw_261;
  wire [15:0] mw_262; assign mem_flat[4207:4192] = mw_262;
  wire [15:0] mw_263; assign mem_flat[4223:4208] = mw_263;
  wire [15:0] mw_264; assign mem_flat[4239:4224] = mw_264;
  wire [15:0] mw_265; assign mem_flat[4255:4240] = mw_265;
  wire [15:0] mw_266; assign mem_flat[4271:4256] = mw_266;
  wire [15:0] mw_267; assign mem_flat[4287:4272] = mw_267;
  wire [15:0] mw_268; assign mem_flat[4303:4288] = mw_268;
  wire [15:0] mw_269; assign mem_flat[4319:4304] = mw_269;
  wire [15:0] mw_270; assign mem_flat[4335:4320] = mw_270;
  wire [15:0] mw_271; assign mem_flat[4351:4336] = mw_271;
  wire [15:0] mw_272; assign mem_flat[4367:4352] = mw_272;
  wire [15:0] mw_273; assign mem_flat[4383:4368] = mw_273;
  wire [15:0] mw_274; assign mem_flat[4399:4384] = mw_274;
  wire [15:0] mw_275; assign mem_flat[4415:4400] = mw_275;
  wire [15:0] mw_276; assign mem_flat[4431:4416] = mw_276;
  wire [15:0] mw_277; assign mem_flat[4447:4432] = mw_277;
  wire [15:0] mw_278; assign mem_flat[4463:4448] = mw_278;
  wire [15:0] mw_279; assign mem_flat[4479:4464] = mw_279;
  wire [15:0] mw_280; assign mem_flat[4495:4480] = mw_280;
  wire [15:0] mw_281; assign mem_flat[4511:4496] = mw_281;
  wire [15:0] mw_282; assign mem_flat[4527:4512] = mw_282;
  wire [15:0] mw_283; assign mem_flat[4543:4528] = mw_283;
  wire [15:0] mw_284; assign mem_flat[4559:4544] = mw_284;
  wire [15:0] mw_285; assign mem_flat[4575:4560] = mw_285;
  wire [15:0] mw_286; assign mem_flat[4591:4576] = mw_286;
  wire [15:0] mw_287; assign mem_flat[4607:4592] = mw_287;
  wire [15:0] mw_288; assign mem_flat[4623:4608] = mw_288;
  wire [15:0] mw_289; assign mem_flat[4639:4624] = mw_289;
  wire [15:0] mw_290; assign mem_flat[4655:4640] = mw_290;
  wire [15:0] mw_291; assign mem_flat[4671:4656] = mw_291;
  wire [15:0] mw_292; assign mem_flat[4687:4672] = mw_292;
  wire [15:0] mw_293; assign mem_flat[4703:4688] = mw_293;
  wire [15:0] mw_294; assign mem_flat[4719:4704] = mw_294;
  wire [15:0] mw_295; assign mem_flat[4735:4720] = mw_295;
  wire [15:0] mw_296; assign mem_flat[4751:4736] = mw_296;
  wire [15:0] mw_297; assign mem_flat[4767:4752] = mw_297;
  wire [15:0] mw_298; assign mem_flat[4783:4768] = mw_298;
  wire [15:0] mw_299; assign mem_flat[4799:4784] = mw_299;
  wire [15:0] mw_300; assign mem_flat[4815:4800] = mw_300;
  wire [15:0] mw_301; assign mem_flat[4831:4816] = mw_301;
  wire [15:0] mw_302; assign mem_flat[4847:4832] = mw_302;
  wire [15:0] mw_303; assign mem_flat[4863:4848] = mw_303;
  wire [15:0] mw_304; assign mem_flat[4879:4864] = mw_304;
  wire [15:0] mw_305; assign mem_flat[4895:4880] = mw_305;
  wire [15:0] mw_306; assign mem_flat[4911:4896] = mw_306;
  wire [15:0] mw_307; assign mem_flat[4927:4912] = mw_307;
  wire [15:0] mw_308; assign mem_flat[4943:4928] = mw_308;
  wire [15:0] mw_309; assign mem_flat[4959:4944] = mw_309;
  wire [15:0] mw_310; assign mem_flat[4975:4960] = mw_310;
  wire [15:0] mw_311; assign mem_flat[4991:4976] = mw_311;
  wire [15:0] mw_312; assign mem_flat[5007:4992] = mw_312;
  wire [15:0] mw_313; assign mem_flat[5023:5008] = mw_313;
  wire [15:0] mw_314; assign mem_flat[5039:5024] = mw_314;
  wire [15:0] mw_315; assign mem_flat[5055:5040] = mw_315;
  wire [15:0] mw_316; assign mem_flat[5071:5056] = mw_316;
  wire [15:0] mw_317; assign mem_flat[5087:5072] = mw_317;
  wire [15:0] mw_318; assign mem_flat[5103:5088] = mw_318;
  wire [15:0] mw_319; assign mem_flat[5119:5104] = mw_319;
  wire [15:0] mw_320; assign mem_flat[5135:5120] = mw_320;
  wire [15:0] mw_321; assign mem_flat[5151:5136] = mw_321;
  wire [15:0] mw_322; assign mem_flat[5167:5152] = mw_322;
  wire [15:0] mw_323; assign mem_flat[5183:5168] = mw_323;
  wire [15:0] mw_324; assign mem_flat[5199:5184] = mw_324;
  wire [15:0] mw_325; assign mem_flat[5215:5200] = mw_325;
  wire [15:0] mw_326; assign mem_flat[5231:5216] = mw_326;
  wire [15:0] mw_327; assign mem_flat[5247:5232] = mw_327;
  wire [15:0] mw_328; assign mem_flat[5263:5248] = mw_328;
  wire [15:0] mw_329; assign mem_flat[5279:5264] = mw_329;
  wire [15:0] mw_330; assign mem_flat[5295:5280] = mw_330;
  wire [15:0] mw_331; assign mem_flat[5311:5296] = mw_331;
  wire [15:0] mw_332; assign mem_flat[5327:5312] = mw_332;
  wire [15:0] mw_333; assign mem_flat[5343:5328] = mw_333;
  wire [15:0] mw_334; assign mem_flat[5359:5344] = mw_334;
  wire [15:0] mw_335; assign mem_flat[5375:5360] = mw_335;
  wire [15:0] mw_336; assign mem_flat[5391:5376] = mw_336;
  wire [15:0] mw_337; assign mem_flat[5407:5392] = mw_337;
  wire [15:0] mw_338; assign mem_flat[5423:5408] = mw_338;
  wire [15:0] mw_339; assign mem_flat[5439:5424] = mw_339;
  wire [15:0] mw_340; assign mem_flat[5455:5440] = mw_340;
  wire [15:0] mw_341; assign mem_flat[5471:5456] = mw_341;
  wire [15:0] mw_342; assign mem_flat[5487:5472] = mw_342;
  wire [15:0] mw_343; assign mem_flat[5503:5488] = mw_343;
  wire [15:0] mw_344; assign mem_flat[5519:5504] = mw_344;
  wire [15:0] mw_345; assign mem_flat[5535:5520] = mw_345;
  wire [15:0] mw_346; assign mem_flat[5551:5536] = mw_346;
  wire [15:0] mw_347; assign mem_flat[5567:5552] = mw_347;
  wire [15:0] mw_348; assign mem_flat[5583:5568] = mw_348;
  wire [15:0] mw_349; assign mem_flat[5599:5584] = mw_349;
  wire [15:0] mw_350; assign mem_flat[5615:5600] = mw_350;
  wire [15:0] mw_351; assign mem_flat[5631:5616] = mw_351;
  wire [15:0] mw_352; assign mem_flat[5647:5632] = mw_352;
  wire [15:0] mw_353; assign mem_flat[5663:5648] = mw_353;
  wire [15:0] mw_354; assign mem_flat[5679:5664] = mw_354;
  wire [15:0] mw_355; assign mem_flat[5695:5680] = mw_355;
  wire [15:0] mw_356; assign mem_flat[5711:5696] = mw_356;
  wire [15:0] mw_357; assign mem_flat[5727:5712] = mw_357;
  wire [15:0] mw_358; assign mem_flat[5743:5728] = mw_358;
  wire [15:0] mw_359; assign mem_flat[5759:5744] = mw_359;
  wire [15:0] mw_360; assign mem_flat[5775:5760] = mw_360;
  wire [15:0] mw_361; assign mem_flat[5791:5776] = mw_361;
  wire [15:0] mw_362; assign mem_flat[5807:5792] = mw_362;
  wire [15:0] mw_363; assign mem_flat[5823:5808] = mw_363;
  wire [15:0] mw_364; assign mem_flat[5839:5824] = mw_364;
  wire [15:0] mw_365; assign mem_flat[5855:5840] = mw_365;
  wire [15:0] mw_366; assign mem_flat[5871:5856] = mw_366;
  wire [15:0] mw_367; assign mem_flat[5887:5872] = mw_367;
  wire [15:0] mw_368; assign mem_flat[5903:5888] = mw_368;
  wire [15:0] mw_369; assign mem_flat[5919:5904] = mw_369;
  wire [15:0] mw_370; assign mem_flat[5935:5920] = mw_370;
  wire [15:0] mw_371; assign mem_flat[5951:5936] = mw_371;
  wire [15:0] mw_372; assign mem_flat[5967:5952] = mw_372;
  wire [15:0] mw_373; assign mem_flat[5983:5968] = mw_373;
  wire [15:0] mw_374; assign mem_flat[5999:5984] = mw_374;
  wire [15:0] mw_375; assign mem_flat[6015:6000] = mw_375;
  wire [15:0] mw_376; assign mem_flat[6031:6016] = mw_376;
  wire [15:0] mw_377; assign mem_flat[6047:6032] = mw_377;
  wire [15:0] mw_378; assign mem_flat[6063:6048] = mw_378;
  wire [15:0] mw_379; assign mem_flat[6079:6064] = mw_379;
  wire [15:0] mw_380; assign mem_flat[6095:6080] = mw_380;
  wire [15:0] mw_381; assign mem_flat[6111:6096] = mw_381;
  wire [15:0] mw_382; assign mem_flat[6127:6112] = mw_382;
  wire [15:0] mw_383; assign mem_flat[6143:6128] = mw_383;
  wire [15:0] mw_384; assign mem_flat[6159:6144] = mw_384;
  wire [15:0] mw_385; assign mem_flat[6175:6160] = mw_385;
  wire [15:0] mw_386; assign mem_flat[6191:6176] = mw_386;
  wire [15:0] mw_387; assign mem_flat[6207:6192] = mw_387;
  wire [15:0] mw_388; assign mem_flat[6223:6208] = mw_388;
  wire [15:0] mw_389; assign mem_flat[6239:6224] = mw_389;
  wire [15:0] mw_390; assign mem_flat[6255:6240] = mw_390;
  wire [15:0] mw_391; assign mem_flat[6271:6256] = mw_391;
  wire [15:0] mw_392; assign mem_flat[6287:6272] = mw_392;
  wire [15:0] mw_393; assign mem_flat[6303:6288] = mw_393;
  wire [15:0] mw_394; assign mem_flat[6319:6304] = mw_394;
  wire [15:0] mw_395; assign mem_flat[6335:6320] = mw_395;
  wire [15:0] mw_396; assign mem_flat[6351:6336] = mw_396;
  wire [15:0] mw_397; assign mem_flat[6367:6352] = mw_397;
  wire [15:0] mw_398; assign mem_flat[6383:6368] = mw_398;
  wire [15:0] mw_399; assign mem_flat[6399:6384] = mw_399;
  wire [15:0] mw_400; assign mem_flat[6415:6400] = mw_400;
  wire [15:0] mw_401; assign mem_flat[6431:6416] = mw_401;
  wire [15:0] mw_402; assign mem_flat[6447:6432] = mw_402;
  wire [15:0] mw_403; assign mem_flat[6463:6448] = mw_403;
  wire [15:0] mw_404; assign mem_flat[6479:6464] = mw_404;
  wire [15:0] mw_405; assign mem_flat[6495:6480] = mw_405;
  wire [15:0] mw_406; assign mem_flat[6511:6496] = mw_406;
  wire [15:0] mw_407; assign mem_flat[6527:6512] = mw_407;
  wire [15:0] mw_408; assign mem_flat[6543:6528] = mw_408;
  wire [15:0] mw_409; assign mem_flat[6559:6544] = mw_409;
  wire [15:0] mw_410; assign mem_flat[6575:6560] = mw_410;
  wire [15:0] mw_411; assign mem_flat[6591:6576] = mw_411;
  wire [15:0] mw_412; assign mem_flat[6607:6592] = mw_412;
  wire [15:0] mw_413; assign mem_flat[6623:6608] = mw_413;
  wire [15:0] mw_414; assign mem_flat[6639:6624] = mw_414;
  wire [15:0] mw_415; assign mem_flat[6655:6640] = mw_415;
  wire [15:0] mw_416; assign mem_flat[6671:6656] = mw_416;
  wire [15:0] mw_417; assign mem_flat[6687:6672] = mw_417;
  wire [15:0] mw_418; assign mem_flat[6703:6688] = mw_418;
  wire [15:0] mw_419; assign mem_flat[6719:6704] = mw_419;
  wire [15:0] mw_420; assign mem_flat[6735:6720] = mw_420;
  wire [15:0] mw_421; assign mem_flat[6751:6736] = mw_421;
  wire [15:0] mw_422; assign mem_flat[6767:6752] = mw_422;
  wire [15:0] mw_423; assign mem_flat[6783:6768] = mw_423;
  wire [15:0] mw_424; assign mem_flat[6799:6784] = mw_424;
  wire [15:0] mw_425; assign mem_flat[6815:6800] = mw_425;
  wire [15:0] mw_426; assign mem_flat[6831:6816] = mw_426;
  wire [15:0] mw_427; assign mem_flat[6847:6832] = mw_427;
  wire [15:0] mw_428; assign mem_flat[6863:6848] = mw_428;
  wire [15:0] mw_429; assign mem_flat[6879:6864] = mw_429;
  wire [15:0] mw_430; assign mem_flat[6895:6880] = mw_430;
  wire [15:0] mw_431; assign mem_flat[6911:6896] = mw_431;
  wire [15:0] mw_432; assign mem_flat[6927:6912] = mw_432;
  wire [15:0] mw_433; assign mem_flat[6943:6928] = mw_433;
  wire [15:0] mw_434; assign mem_flat[6959:6944] = mw_434;
  wire [15:0] mw_435; assign mem_flat[6975:6960] = mw_435;
  wire [15:0] mw_436; assign mem_flat[6991:6976] = mw_436;
  wire [15:0] mw_437; assign mem_flat[7007:6992] = mw_437;
  wire [15:0] mw_438; assign mem_flat[7023:7008] = mw_438;
  wire [15:0] mw_439; assign mem_flat[7039:7024] = mw_439;
  wire [15:0] mw_440; assign mem_flat[7055:7040] = mw_440;
  wire [15:0] mw_441; assign mem_flat[7071:7056] = mw_441;
  wire [15:0] mw_442; assign mem_flat[7087:7072] = mw_442;
  wire [15:0] mw_443; assign mem_flat[7103:7088] = mw_443;
  wire [15:0] mw_444; assign mem_flat[7119:7104] = mw_444;
  wire [15:0] mw_445; assign mem_flat[7135:7120] = mw_445;
  wire [15:0] mw_446; assign mem_flat[7151:7136] = mw_446;
  wire [15:0] mw_447; assign mem_flat[7167:7152] = mw_447;
  wire [15:0] mw_448; assign mem_flat[7183:7168] = mw_448;
  wire [15:0] mw_449; assign mem_flat[7199:7184] = mw_449;
  wire [15:0] mw_450; assign mem_flat[7215:7200] = mw_450;
  wire [15:0] mw_451; assign mem_flat[7231:7216] = mw_451;
  wire [15:0] mw_452; assign mem_flat[7247:7232] = mw_452;
  wire [15:0] mw_453; assign mem_flat[7263:7248] = mw_453;
  wire [15:0] mw_454; assign mem_flat[7279:7264] = mw_454;
  wire [15:0] mw_455; assign mem_flat[7295:7280] = mw_455;
  wire [15:0] mw_456; assign mem_flat[7311:7296] = mw_456;
  wire [15:0] mw_457; assign mem_flat[7327:7312] = mw_457;
  wire [15:0] mw_458; assign mem_flat[7343:7328] = mw_458;
  wire [15:0] mw_459; assign mem_flat[7359:7344] = mw_459;
  wire [15:0] mw_460; assign mem_flat[7375:7360] = mw_460;
  wire [15:0] mw_461; assign mem_flat[7391:7376] = mw_461;
  wire [15:0] mw_462; assign mem_flat[7407:7392] = mw_462;
  wire [15:0] mw_463; assign mem_flat[7423:7408] = mw_463;
  wire [15:0] mw_464; assign mem_flat[7439:7424] = mw_464;
  wire [15:0] mw_465; assign mem_flat[7455:7440] = mw_465;
  wire [15:0] mw_466; assign mem_flat[7471:7456] = mw_466;
  wire [15:0] mw_467; assign mem_flat[7487:7472] = mw_467;
  wire [15:0] mw_468; assign mem_flat[7503:7488] = mw_468;
  wire [15:0] mw_469; assign mem_flat[7519:7504] = mw_469;
  wire [15:0] mw_470; assign mem_flat[7535:7520] = mw_470;
  wire [15:0] mw_471; assign mem_flat[7551:7536] = mw_471;
  wire [15:0] mw_472; assign mem_flat[7567:7552] = mw_472;
  wire [15:0] mw_473; assign mem_flat[7583:7568] = mw_473;
  wire [15:0] mw_474; assign mem_flat[7599:7584] = mw_474;
  wire [15:0] mw_475; assign mem_flat[7615:7600] = mw_475;
  wire [15:0] mw_476; assign mem_flat[7631:7616] = mw_476;
  wire [15:0] mw_477; assign mem_flat[7647:7632] = mw_477;
  wire [15:0] mw_478; assign mem_flat[7663:7648] = mw_478;
  wire [15:0] mw_479; assign mem_flat[7679:7664] = mw_479;
  wire [15:0] mw_480; assign mem_flat[7695:7680] = mw_480;
  wire [15:0] mw_481; assign mem_flat[7711:7696] = mw_481;
  wire [15:0] mw_482; assign mem_flat[7727:7712] = mw_482;
  wire [15:0] mw_483; assign mem_flat[7743:7728] = mw_483;
  wire [15:0] mw_484; assign mem_flat[7759:7744] = mw_484;
  wire [15:0] mw_485; assign mem_flat[7775:7760] = mw_485;
  wire [15:0] mw_486; assign mem_flat[7791:7776] = mw_486;
  wire [15:0] mw_487; assign mem_flat[7807:7792] = mw_487;
  wire [15:0] mw_488; assign mem_flat[7823:7808] = mw_488;
  wire [15:0] mw_489; assign mem_flat[7839:7824] = mw_489;
  wire [15:0] mw_490; assign mem_flat[7855:7840] = mw_490;
  wire [15:0] mw_491; assign mem_flat[7871:7856] = mw_491;
  wire [15:0] mw_492; assign mem_flat[7887:7872] = mw_492;
  wire [15:0] mw_493; assign mem_flat[7903:7888] = mw_493;
  wire [15:0] mw_494; assign mem_flat[7919:7904] = mw_494;
  wire [15:0] mw_495; assign mem_flat[7935:7920] = mw_495;
  wire [15:0] mw_496; assign mem_flat[7951:7936] = mw_496;
  wire [15:0] mw_497; assign mem_flat[7967:7952] = mw_497;
  wire [15:0] mw_498; assign mem_flat[7983:7968] = mw_498;
  wire [15:0] mw_499; assign mem_flat[7999:7984] = mw_499;
  wire [15:0] mw_500; assign mem_flat[8015:8000] = mw_500;
  wire [15:0] mw_501; assign mem_flat[8031:8016] = mw_501;
  wire [15:0] mw_502; assign mem_flat[8047:8032] = mw_502;
  wire [15:0] mw_503; assign mem_flat[8063:8048] = mw_503;
  wire [15:0] mw_504; assign mem_flat[8079:8064] = mw_504;
  wire [15:0] mw_505; assign mem_flat[8095:8080] = mw_505;
  wire [15:0] mw_506; assign mem_flat[8111:8096] = mw_506;
  wire [15:0] mw_507; assign mem_flat[8127:8112] = mw_507;
  wire [15:0] mw_508; assign mem_flat[8143:8128] = mw_508;
  wire [15:0] mw_509; assign mem_flat[8159:8144] = mw_509;
  wire [15:0] mw_510; assign mem_flat[8175:8160] = mw_510;
  wire [15:0] mw_511; assign mem_flat[8191:8176] = mw_511;
  wire [3:0]  base = tq_p - {3'd0, twen_p};
  wire [10:0] nn = {1'b0, count} + {10'd0, nwv};
  wire [10:0] fx = lf_K - lf_d;                      // FF-queue position of word K of checker lf
  wire [10:0] x  = ls_K - ls_d;                      // place of word K of checker ls: 0 = oldest
  wire [8:0]  ma = rp + x[8:0] - {8'd0, nwv};
  wire [191:0] fsh = {f11, f10, f9, f8, f7, f6, f5, f4, f3, f2, f1, f0} >> {fx[3:0], 4'd0};
  // mem[ma] as nine levels of two-way multiplexers
  wire [8191:0] l0 = mem_flat;
  wire [4095:0] l1; wire [2047:0] l2; wire [1023:0] l3; wire [511:0] l4; wire [255:0] l5; wire [127:0] l6;
  wire [63:0] l7; wire [31:0] l8; wire [15:0] mv;
  genvar i;
  generate
    for (i = 0; i < 256; i = i + 1) begin : g1 assign l1[16*i +: 16] = ma[0] ? l0[32*i+16 +: 16] : l0[32*i +: 16]; end
    for (i = 0; i < 128; i = i + 1) begin : g2 assign l2[16*i +: 16] = ma[1] ? l1[32*i+16 +: 16] : l1[32*i +: 16]; end
    for (i = 0; i < 64; i = i + 1) begin : g3 assign l3[16*i +: 16] = ma[2] ? l2[32*i+16 +: 16] : l2[32*i +: 16]; end
    for (i = 0; i < 32; i = i + 1) begin : g4 assign l4[16*i +: 16] = ma[3] ? l3[32*i+16 +: 16] : l3[32*i +: 16]; end
    for (i = 0; i < 16; i = i + 1) begin : g5 assign l5[16*i +: 16] = ma[4] ? l4[32*i+16 +: 16] : l4[32*i +: 16]; end
    for (i = 0; i < 8; i = i + 1) begin : g6 assign l6[16*i +: 16] = ma[5] ? l5[32*i+16 +: 16] : l5[32*i +: 16]; end
    for (i = 0; i < 4; i = i + 1) begin : g7 assign l7[16*i +: 16] = ma[6] ? l6[32*i+16 +: 16] : l6[32*i +: 16]; end
    for (i = 0; i < 2; i = i + 1) begin : g8 assign l8[16*i +: 16] = ma[7] ? l7[32*i+16 +: 16] : l7[32*i +: 16]; end
  endgenerate
  assign mv = ma[8] ? l8[31:16] : l8[15:0];
  always @(*) if (rs) assert (q <= 4'd12);                                                    // @I-Q
  always @(*) if (rs) assert ((cl == 3'd0 || st[1]) && (!ovf || st[1]));                      // @I-CLOSE
  always @(*) if (rs && st[0]) assert (count == 10'd0 && !nwv);                               // @I-BOOT0
  always @(*) if (rs) assert (count <= 10'd512 && wcnt <= 10'd512 && count[8:0] == wp - rp);  // @I-CNT
  always @(*) if (rs && !rsq) assert (q == 4'd0 && count == 10'd0 && wcnt == 10'd0 && !nwv && cl == 3'd0 && st == 2'd0 && !started && lf_g == 11'd0 && lf_d == 11'd0 && ls_g == 11'd0 && ls_d == 11'd0);  // @I-RST
  always @(*) assert (bq_p == tq_p && bwen_p == twen_p && brs_p == rsq && (!rsq || bseen));   // @I-OBS
  always @(*) if (rsq) assert (tq_p <= 4'd12 && (!twen_p || tq_p != 4'd0));                   // @I-OBSQ
  always @(*) if (rs && rsq) assert (started);                                                // @I-START
  always @(*) if (rs && bytec != 3'd0 && cmd == 8'h03 && !rf && !ign) assert (st[0]);         // @I-RDB
  always @(*) assert (e <= 4'd9);                                                             // @I-NW
  always @(*) if (rs && org) assert (base == 4'd0 && count == 10'd0 && !nwv && wcnt == 10'd0);  // @I-ORG
  always @(*) if (rs && rsq) assert (lf_g - lf_d == {7'd0, base} && ls_g - ls_d == nn);       // @I-OCC
  always @(*) if (rs && rsq && nwv && x == 11'd0) assert (ls_v && ls_w == dout);              // @I-DOUT
  always @(*) if (rs && rsq && x >= {10'd0, nwv} && x < nn) assert (ls_v && ls_w == mv);      // @I-MEM
  always @(*) if (rs && rsq && fx < {7'd0, base}) assert (lf_v && lf_w == fsh[15:0]);         // @I-FFQ
endmodule
