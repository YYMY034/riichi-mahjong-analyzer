// ==UserScript==
// @name         Majsoul Local Unlock (local-only cosmetics)
// @namespace    local.majsoul.unlock
// @version      1.0.0
// @description  Local-only display unlock for Mahjong Soul web client: patches ResFetchInfo / ResCharacterInfo / ResBagInfo / ResTitleList / ResCommonView / ResLogin in the WebSocket response. Server is not modified.
// @match        https://game.maj-soul.com/*
// @match        https://*.maj-soul.com/*
// @run-at       document-start
// @grant        none
// ==/UserScript==
//
// 说明：
//  - 本脚本只改“服务器 → 客户端”的 WebSocket 响应帧，不改服务器，也不会把数据写回服务器。
//  - 通过 add_init_script 注入（启动器已注入）或 Tampermonkey 注入均可。
//  - 可在注入前设置 window.__MS_UNLOCK = { ... } 调整范围（见下方 CFG 默认值）。
//  - 调试：window.__MS_UNLOCK_API / window.__MS_UNLOCK_STATS。
//
(() => {
  'use strict';
  if (window.__msUnlockHooked) { return; }
  window.__msUnlockHooked = true;

  // ------------------------------------------------------------
  // 配置
  // ------------------------------------------------------------
  let _userCfg = {};
  try { _userCfg = JSON.parse(localStorage.getItem('ms_unlock_cfg') || '{}') || {}; } catch (e) {}
  const CFG = Object.assign({
    enabled: true,
    mainCharacter: 0,      // 0=保持服务器当前主角色；否则强制 charid（如 200001）
    mainSkin: 0,           // 0=用该角色默认皮肤；否则强制 skin id
    title: 0,              // 0=不改；否则本地强制称号
    avatarFrame: 0,        // 0=不改；否则本地强制头像框
    nickname: '',          // ''=不改
    verified: 0,           // 0=不改
    loadingImages: null,   // null=不改；数组=替换 loading_image
    views: null,           // null=保持服务器装扮页；{index:[{slot,item_id,type}]}=替换
    viewsIndex: -1,        // -1=保持；>=0 设置 use
    emoji: true,           // 解锁角色全部额外表情（契约表情）；false 关闭
    extraCharacters: [20000126, 20000127, 20000128, 20000129, 20000130, 20000131, 20000132, 20000133],
    extraSkins: [],       // 目录外新皮肤（默认自动生成 extraCharacters 的 01..04）
    extraItems: [308063, 30550050], // 目录外补充的真实 item_id（30550042 已在新目录）
    addItems: [],          // 额外自定义 item_id（stack=1）
    addItemStack: 1,
    commonViewSlots: [],   // 强制装备的装扮槽：[{slot,value}, ...]
    addViews: [],          // 额外 ViewSlot：{slot,item_id,type,item_id_list:[]}
    patchInMatch: true,   // 对局内也显示本地选择的角色/装扮（FastTest.authGame）
    showCharName: true,   // 对局内玩家昵称后追加其所用角色名（如「昵称【一姬】」）
    showUnknownCharId: true, // 没有官方名的角色（200061+）用「#charid」占位，便于对应；false 则不显示
    charNamePosition: 'prefix', // 'prefix'=【角色名】昵称（截断时优先保住角色名）；'suffix'=昵称【角色名】
    charNameFmt: '【{name}】',  // 角色名格式，{name} 占位
    showCharNameSelf: false, // 自己也追加（默认只给别人加）
    charNames: {},        // 手动补充 charid->角色名
    localOnlyBroadcast: true, // 对局内表情/快捷消息只本地显示：拦下 broadcastInGame，本地回放 NotifyGameBroadcast
    patchCharacters: true,
    patchBag: true,
    patchTitles: true,
    patchViews: true,
    debug: false,
  }, _userCfg, window.__MS_UNLOCK || {});

  // === MajsoulMax config/max_data.yaml 完整有效 ID 目录 ===
  // === MajsoulMax-rs liqi_config/max_data.yaml（2026-12 更新：123 角色 / 504 皮肤 / 161 称号 / 505 装扮 / 279 加载图 / 160 结局） ===
  const MAX_DATA = {
    character: [200001,200002,200003,200004,200005,200006,200007,200008,200009,200010,200011,200012,200013,200014,200015,200016,200017,200018,200019,200020,200021,200022,200023,200024,200025,200026,200027,200028,200029,200030,200031,200032,200033,200034,200035,200036,200037,200038,200039,200040,200041,200042,200043,200044,200045,200046,200047,200048,200049,200050,200051,200052,200053,200054,200055,200056,200057,200058,200059,200060,200061,200062,200063,200064,200065,200066,200067,200068,200069,200070,200071,200072,200073,200074,200075,200076,200077,200078,200079,200080,200081,200082,200083,200084,200085,200086,200087,200088,200089,200090,200091,200092,200093,200094,200095,200096,200097,200098,200099,20000100,20000101,20000102,20000103,20000106,20000107,20000108,20000109,20000110,20000111,20000112,20000113,20000114,20000115,20000116,20000117,20000118,20000119,20000120,20000121,20000122,20000123,20000124,20000125],
    skin: [400000,400001,400101,400102,400103,400104,400105,400106,400107,400201,400202,400203,400206,400207,400208,400301,400302,400303,400304,400305,400306,400307,400401,400402,400403,400404,400405,400406,400407,400501,400502,400503,400504,400505,400506,400507,400508,400601,400602,400603,400604,400605,400606,400701,400702,400703,400704,400705,400706,400707,400708,400709,400801,400802,400803,400804,400805,400806,400807,400901,400902,400903,400904,400905,400906,400907,400908,401001,401002,401003,401004,401101,401102,401103,401104,401105,401201,401202,401203,401204,401205,401301,401302,401303,401304,401305,401306,401401,401402,401403,401404,401405,401406,401501,401502,401503,401601,401602,401603,401604,401605,401606,401607,401701,401702,401706,401707,401708,401709,401801,401802,401803,401804,401805,401806,401901,401902,401903,401904,401905,401906,401907,402001,402002,402003,402004,402005,402006,402101,402102,402103,402104,402105,402106,402107,402201,402202,402203,402301,402302,402303,402304,402401,402402,402403,402404,402405,402406,402407,402501,402502,402503,402504,402505,402601,402602,402603,402604,402605,402606,402701,402702,402703,402704,402705,402801,402802,402803,402804,402805,402806,402901,402902,402903,402904,402905,402906,402907,403001,403002,403003,403004,403101,403102,403103,403104,403105,403201,403202,403203,403204,403205,403206,403207,403301,403302,403303,403304,403305,403401,403402,403403,403404,403501,403502,403503,403504,403601,403602,403603,403604,403701,403702,403703,403704,403801,403802,403803,403804,403805,403806,403807,403901,403902,403903,403904,403905,404001,404002,404003,404101,404102,404103,404201,404202,404203,404301,404302,404303,404401,404402,404403,404404,404405,404406,404501,404502,404503,404504,404505,404601,404602,404603,404604,404701,404702,404703,404704,404705,404801,404802,404803,404804,404805,404806,404901,404902,404903,404904,404905,405001,405002,405003,405004,405101,405102,405103,405104,405201,405202,405301,405302,405303,405304,405401,405402,405403,405404,405405,405501,405502,405503,405601,405602,405603,405701,405702,405703,405801,405802,405803,405901,405902,405903,405904,405905,405906,406001,406002,406003,406004,406101,406102,406201,406202,406203,406301,406302,406303,406401,406402,406403,406501,406502,406503,406601,406602,406603,406604,406605,406606,406701,406702,406703,406704,406801,406802,406803,406804,406901,406902,406903,406904,407001,407002,407003,407101,407102,407103,407201,407202,407203,407301,407302,407303,407401,407402,407403,407404,407501,407502,407503,407504,407601,407602,407701,407702,407703,407801,407802,407901,407902,407903,408001,408002,408003,408101,408102,408103,408201,408202,408203,408301,408302,408303,408304,408401,408402,408403,408404,408501,408502,408503,408601,408602,408603,408701,408702,408703,408801,408802,408803,408901,408902,408903,409001,409002,409003,409101,409102,409103,409201,409202,409203,409301,409302,409303,409304,409401,409402,409403,409501,409502,409601,409602,409701,409702,409703,409801,409802,409803,409901,409902,409903,40010001,40010002,40010003,40010101,40010102,40010103,40010201,40010202,40010203,40010301,40010302,40010303,40010601,40010602,40010603,40010701,40010702,40010703,40010704,40010801,40010802,40010803,40010901,40010902,40010903,40011001,40011002,40011003,40011101,40011102,40011103,40011201,40011202,40011203,40011301,40011302,40011303,40011401,40011402,40011403,40011501,40011502,40011503,40011601,40011602,40011603,40011701,40011702,40011703,40011801,40011802,40011901,40011902,40012001,40012002,40012101,40012102,40012103,40012201,40012202,40012203,40012301,40012302,40012303,40012401,40012402,40012403,40012501,40012502,40012503],
    title: [600001,600002,600003,600004,600005,600006,600007,600008,600009,600010,600011,600012,600013,600014,600015,600016,600017,600018,600019,600020,600021,600022,600023,600024,600025,600026,600027,600028,600029,600031,600032,600033,600034,600035,600036,600037,600038,600039,600040,600041,600042,600043,600044,600045,600046,600047,600048,600049,600050,600051,600052,600053,600054,600055,600056,600064,600065,600066,600067,600068,600069,600070,600071,600072,600073,600074,600075,600076,600077,600078,600079,600080,600081,600082,600083,600084,600085,600086,600087,600088,600089,600090,600091,600092,600093,600094,600095,600096,600097,600098,600099,600100,600101,600102,600103,600104,600105,600106,600107,600108,600109,600110,600111,600112,600113,600114,600115,600116,600117,600118,600119,600120,600121,600122,600123,600124,600125,600126,600127,600128,600129,600130,600131,600132,600133,600134,600135,600136,600137,600138,600139,600140,600141,600142,600143,600144,600145,600146,600147,600148,600149,600150,600151,600152,600153,600154,600155,600156,600157,600158,600159,600160,600161,600162,600163,600164,600165,600166,600167,600168,600169],
    item: [305001,305002,305003,305004,305005,305006,305007,305008,305009,305010,305011,305012,305013,305014,305015,305016,305017,305018,305019,305020,305021,305022,305023,305024,305025,305026,305027,305028,305029,305030,305031,305032,305033,305034,305035,305036,305037,305038,305039,305040,305041,305042,305044,305045,305046,305048,305049,305050,305051,305052,305053,305054,305055,305056,305200,305201,305202,305203,305204,305205,305206,305207,305208,305209,305210,305211,305212,305213,305214,305215,305216,305217,305218,305219,305220,305221,305222,305223,305224,305225,305226,305300,305301,305302,305303,305304,305305,305306,305307,305308,305309,305310,305311,305312,305313,305314,305315,305316,305317,305318,305319,305320,305321,305322,305323,305324,305325,305326,305500,305501,305510,305511,305512,305513,305514,305515,305516,305517,305518,305519,305520,305521,305522,305523,305524,305525,305526,305527,305528,305529,305530,305531,305532,305533,305534,305535,305536,305537,305538,305539,305540,305541,305542,305543,305544,305545,305546,305547,305548,305549,305550,305551,305552,305553,305555,305600,305601,305602,305603,305604,305605,305606,305607,305608,305609,305610,305611,305612,305613,305614,305615,305616,305617,305618,305619,305620,305621,305622,305623,305624,305625,305626,305700,305701,305702,305703,305704,305705,305706,305707,305708,305709,305710,305711,305712,305713,305714,305715,305716,305717,305718,305719,305720,305721,305722,305723,305724,305725,305801,305802,305803,305804,305805,305806,305807,305808,305809,305810,305811,305812,305813,305814,305815,305816,305817,305818,305819,305820,305901,305902,306001,306002,306003,306004,306005,306006,306101,306102,306103,306104,306105,306106,306107,306201,307001,307002,307003,307005,307006,307007,307008,307009,307010,307011,307012,307013,307014,308001,308002,308003,308004,308005,308006,308007,308008,308009,308010,308011,308012,308013,308014,308015,308016,308017,308018,308019,308020,308021,308022,308023,308024,308025,308026,308027,308028,308029,308030,308031,308032,308033,308034,308035,308036,308037,308038,308039,308040,308041,308042,308043,308044,308045,308046,308047,308048,308049,308050,308051,308052,308053,308054,308055,308056,308057,308996,308997,308998,308999,309500,309991,309992,309993,309994,309995,309996,309997,309998,309999,30505001,30505002,30505003,30505004,30505005,30505006,30505007,30520001,30520002,30520003,30520004,30520005,30520006,30520007,30520008,30520009,30520010,30520011,30520012,30520013,30520014,30530001,30530002,30530003,30530004,30530005,30530006,30530007,30530008,30530009,30530010,30530011,30530012,30530013,30530014,30550001,30550002,30550003,30550004,30550005,30550006,30550007,30550008,30550009,30550010,30550011,30550012,30550013,30550014,30550015,30550016,30550017,30550018,30550019,30550020,30550021,30550022,30550023,30550024,30550025,30550026,30550027,30550028,30550029,30550030,30550031,30550032,30550033,30550034,30550035,30550036,30550037,30550038,30550039,30550040,30550041,30550042,30550043,30550044,30550045,30550046,30550047,30550048,30560001,30560002,30560003,30560004,30560005,30560006,30560007,30560008,30560009,30560010,30560011,30570001,30570002,30570003,30570004,30570005,30570006,30570007,30570008,30570009,30570010,30570011,30570012,30570013,30570014,30570015,30570016,30570017,30570018,30580001,30580002,30580003,30580004,30580005,30580006,30580007,30580008,30580009,30580010,30580011,30580012,30580013,30580014,30580015,30580016,30580017,30580018,30580019,30580020,30580021,30580022,30580023,30580024,30580025,30580027,30580028,30580029,30590001,30590002,30600001,30600002,30600003,30610001,30610002,30610003,30610004,30610005,30610006,30700001,30700002,30700003,30700004,30700005,30700006,30700007,30700008,30700009,30710001,30990001,30990002,30990003,30990004,30990005,30990006,30990007,30990008,30990009,30990010,30990011,30990012,30990013,30990014,30990015,30990016],
    loading_image: [230401,260101,221201,221202,230601,250901,307225,307226,307227,307228,307229,307230,307231,220701,307233,307234,307235,307236,307237,307238,307239,307240,307241,307242,307243,307244,307245,307246,307247,307248,307249,307250,307251,307252,307253,307254,307255,307256,307257,307258,307259,307260,307261,307262,307263,307264,307265,307266,307267,307268,307269,307270,307271,307272,307273,307274,307275,307276,307277,307278,307279,307280,307281,307282,307283,307284,230103,307286,307287,307288,307289,307290,307291,307292,307293,307294,231001,260701,230501,241201,260201,260202,260203,241202,251001,220801,220802,220803,240901,250501,220301,240701,211101,240801,240802,240803,240804,240805,210601,211202,230101,240301,240302,240401,211201,30740001,231101,240201,260801,260802,307401,307402,307403,307404,307405,307406,307407,307408,307409,307410,307411,307412,307413,307414,307415,307416,307417,307418,307419,307420,307421,307422,307423,307424,307425,307426,307427,307428,307429,307430,307431,307432,307433,307434,307435,307436,307437,307438,307439,307440,307441,307442,307443,307444,307445,307446,307447,307448,307449,307450,307451,307452,307453,307454,307455,307456,307457,307458,307459,307460,307461,307462,307463,307464,307465,307466,307467,307468,307469,307470,307471,307472,307473,307474,307475,307476,307477,307478,307479,307480,307481,307482,307483,307484,307485,307486,307487,307488,307489,307490,307491,307492,307493,307494,30740003,30740004,210201,230102,30740005,250601,230701,30740006,260401,260402,30740007,250401,30740008,30740009,251201,251202,30740010,30740011,221001,250701,30740012,250101,30740013,220501,250102,30740014,250201,250103,30740015,230602,30740016,30740017,241001,30740018,30740019,210801,210802,210803,220901,30740020,240501,30740021,30740022,30740023,230801,230802,230803,260501,230301,230302,220201,210701,250801,250802,220601,30740002,250301,250302,220101,220102,260301,241101,251101,210901,240601,240602,231201,231202,240101,240102,201201,201202,230901,260601,260602],
    endings: [300041,300042,300051,300052,300061,300062,400041,400042,400051,400052,400053,400061,400062,500041,500042,500051,500052,500053,500061,500062,500063,600041,600042,600051,600052,600053,600061,600062,600063,700011,700012,700021,700022,700031,700032,700033,800041,800042,800043,800051,800052,800053,800061,800062,800063,900011,900012,900013,900021,900022,900031,900032,1000041,1000042,1000043,1000051,1000052,1000061,1000062,1100011,1100012,1100021,1100022,1100023,1100031,1100032,1300041,1300042,1300043,1300051,1300052,1300061,1300062,1400041,1400042,1400051,1400052,1400053,1400061,1400062,1600041,1600042,1600051,1600052,1600061,1600062,1600063,1700041,1700042,1700051,1700052,1700053,1700061,1700062,1800041,1800042,1800051,1800052,1800053,1800061,1800062,1900041,1900042,1900051,1900052,1900061,1900062,1900063,2000041,2000042,2000051,2000052,2000061,2000062,2100041,2100042,2100051,2100052,2100061,2100062,2100063,2200041,2200042,2200051,2200052,2200061,2200062,2500041,2500042,2500043,2500051,2500052,2500061,2500062,2500063,4400041,4400042,4400051,4400052,4400061,4400062,9400041,9400042,9400051,9400052,9400061,9400062,10600011,10600012,10600021,10600022,10600031,10600032,20000041,20000042,20000051,20000052,20000053,20000061,20000062],
    emoji: {"200001":[10,11,12,13,14,15,16,17,18,888,997,996,984,983,966,937],"200002":[10,11,12,13,14,15,16,17,18,888,998,995,952,948],"200003":[10,11,12,13,14,15,16,17,18,888,999,979,959,943,927],"200004":[10,11,12,13,14,15,16,17,18,888,999,994,986,957,943],"200005":[10,11,12,13,14,15,16,17,18,888,997,989,968,952,947,932],"200006":[10,11,12,13,14,15,16,17,18,888,997,977,961,949],"200007":[13,10,11,12,14,15,16,17,18,888,999,993,976,970,961,947,935],"200008":[13,10,11,12,14,15,16,17,18,888,997,991,972,950,937],"200009":[10,11,12,14,15,16,17,18,888,998,994,966,947,937,929],"200010":[10,11,12,14,15,16,17,18,888,982,965],"200011":[10,11,12,14,15,16,17,18,888,998,977,970],"200012":[10,11,12,14,15,16,17,18,888,998,959,944],"200013":[10,11,12,14,15,16,17,18,888,999,988,966,946],"200014":[10,11,12,14,15,16,17,18,888,993,982,969,941],"200015":[10,11,12,14,15,16,17,18,888,994],"200016":[10,11,12,14,15,16,17,18,888,996,988,970,961,943],"200017":[10,11,12,14,15,16,17,18,888,995,982,962,944],"200018":[10,11,12,14,15,16,17,18,888,994,962,944,927],"200019":[10,11,12,14,15,16,17,18,888,986,981,972,949,938],"200020":[10,11,12,14,888,994,988,967,949],"200021":[10,11,12,14,888,985,981,954,939,924],"200022":[10,11,12,14,888,991],"200023":[10,11,12,14,888,981,955],"200024":[10,11,12,14,888,992,976,960,950,941],"200025":[10,11,12,14,888,982,957,932],"200026":[10,11,12,14,888,989,973,944,936],"200027":[10,11,12,14,888,988,968,952],"200028":[10,11,12,14,888,991,971,952,937],"200029":[10,11,12,14,888,992,976,964,942,933],"200030":[10,11,12,14,888,979,955],"200031":[10,11,12,14,888,978,959,925],"200032":[10,11,12,14,888,985,976,957,950,932],"200033":[10,11,12,14,888,969,948,929],"200034":[10,11,12,14,990,969],"200035":[10,11,12,14,990,969],"200036":[10,11,12,14,990,969],"200037":[10,11,12,14,990,969],"200038":[10,11,12,14,888,974,967,959,947,930],"200039":[10,11,12,14,888,970,961,932],"200040":[10,11,12,14,987],"200041":[10,11,12,14,987],"200042":[10,11,12,14,987],"200043":[10,11,12,14,987],"200044":[10,11,12,14,888,978,960,944,925],"200045":[10,11,12,14,888,981,973,946],"200046":[10,11,12,14,888,967,951],"200047":[10,11,12,14,888,967,957,924],"200048":[10,11,12,14,888,971,965,946,932],"200049":[10,11,12,14,888,964,954,933],"200050":[10,11,12,14,980,926],"200051":[10,11,12,14,980,926],"200052":[10,11,12,14,888],"200053":[10,11,12,14,888,958,936],"200054":[10,11,12,14,888,974,953,938],"200055":[10,11,12,14,975],"200056":[10,11,12,14,975],"200057":[10,11,12,14,975],"200058":[10,11,12,14,975],"200059":[10,11,12,14,888,960,955,948,939],"200060":[10,11,12,14,888,958,943],"200061":[10,11,12,14,888],"200062":[10,11,12,14,969],"200063":[10,11,12,14,969],"200064":[10,11,12,14,969],"200065":[10,11,12,14,969],"200066":[10,11,12,14,888,962,955,951,927],"200067":[10,11,12,14,888,954,936],"200068":[10,11,12,14,888,955,944],"200069":[10,11,12,14,888,953,939],"200070":[10,11,12,14,963],"200071":[10,11,12,14,963],"200072":[10,11,12,14,963],"200073":[10,11,12,14,963],"200074":[10,11,12,14,888,946,933],"200075":[10,11,12,14,888,948,935],"200076":[10,11,12,14,888],"200077":[10,11,12,14,888,953],"200078":[10,11,12,14,888],"200079":[10,11,12,14,956],"200080":[10,11,12,14,956],"200081":[10,11,12,14,956],"200082":[10,11,12,14,956],"200083":[10,11,12,14,888,938,930],"200084":[10,11,12,14,888,951,932],"200085":[10,11,12,14,888,935],"200086":[10,11,12,14,952],"200087":[10,11,12,14,952],"200088":[10,11,12,14,952],"200089":[10,11,12,14,952],"200090":[10,11,12,14,888,936],"200091":[10,11,12,14,888,933],"200092":[10,11,12,14,888,930],"200093":[10,11,12,14,888,942,924],"200094":[10,11,12,14,888,941],"200095":[10,11,12,14,888],"200096":[10,11,12,14,888],"200097":[10,11,12,14,888,931],"200098":[10,11,12,14,888,931],"200099":[10,11,12,14,888,931],"20000100":[10,11,12,14,945],"20000101":[10,11,12,14,945],"20000102":[10,11,12,14,945],"20000103":[10,11,12,14,945],"20000106":[10,11,12,14,888,927],"20000107":[10,11,12,14,888,935,924],"20000108":[10,11,12,14,940],"20000109":[10,11,12,14,940],"20000110":[10,11,12,14,940],"20000111":[10,11,12,14,940],"20000112":[10,11,12,14,888,936],"20000113":[10,11,12,14,934],"20000114":[10,11,12,14,934],"20000115":[10,11,12,14,934],"20000116":[10,11,12,14,934],"20000117":[10,11,12,888,925],"20000118":[10,11,12,888],"20000119":[10,11,12,888],"20000120":[10,11,12,888],"20000121":[10,11,12,924],"20000122":[10,11,12,928],"20000123":[10,11,12,928],"20000124":[10,11,12,928],"20000125":[10,11,12,928]},
  };

  const CHAR_NAMES = {"200001":"一姬","200002":"二阶堂美树","200003":"藤田佳奈","200004":"三上千织","200005":"相原舞","200006":"抚子","200007":"八木唯","200008":"九条璃雨","200009":"泽尼娅","200010":"卡维","200011":"四宫夏生","200012":"汪次郎","200013":"一之濑空","200014":"明智英树","200015":"轻库娘","200016":"莎拉","200017":"二之宫花","200018":"白石奈奈","200019":"小鸟游雏田","200020":"五十岚阳菜","200021":"凉宫杏树","200022":"约瑟夫","200023":"斋藤治","200024":"北见纱和子","200025":"艾因","200026":"雏桃","200027":"月见山","200028":"藤本绮罗","200029":"辉夜姬","200030":"如月莲","200031":"石原碓海","200032":"艾丽莎","200033":"寺崎千穗理","200034":"宫永咲","200035":"原村和","200036":"天江衣","200037":"宫永照","200038":"福姬","200039":"七夕","200040":"蛇喰梦子","200041":"早乙女芽亚里","200042":"生志摩妄","200043":"桃喰绮罗莉","200044":"七海礼奈","200045":"A-37","200046":"姬川响","200047":"莱恩","200048":"森川绫子","200049":"泷川夏彦","200050":"赤木茂","200051":"鹫巢岩","200052":"西园寺一羽","200053":"小野寺七羽","200054":"夏弥尔","200055":"四宫辉夜","200056":"白银御行","200057":"早坂爱","200058":"白银圭","200059":"柚","200060":"泽克斯","200061":"北原莉莉","200062":"竹井久","200063":"福路美穗子","200064":"新子憧","200065":"园城寺怜","200066":"四宫冬实","200067":"青鸾","200068":"如月彩音","200069":"未来","200070":"鲁鲁修·兰佩洛基","200071":"C.C.","200072":"枢木朱雀","200073":"红月卡莲","200074":"岚星","200075":"凌","200076":"东城玄音","200077":"汉娜","200078":"穆萨","200079":"伊莉雅","200080":"美游","200081":"小黑","200082":"吉尔","200083":"伊芙·克里斯特","200084":"琳琅","200085":"袁枫","200086":"砂狼白子","200087":"小鸟游星野","200088":"陆八魔爱露","200089":"浅黄睦月","200090":"玖辻","200091":"希里","200092":"局","200093":"莱娅","200094":"辛西娅","200095":"南枫花","200096":"非名","200097":"萨塔恩","200098":"花语青","200099":"花语白","20000100":"浅仓透","20000101":"樋口圆香","20000102":"福丸小糸","20000103":"市川雏菜","20000106":"简","20000107":"元宵","20000108":"间桐樱","20000109":"远坂凛","20000110":"Saber","20000111":"Archer","20000112":"璃央","20000113":"坂田银时","20000114":"桂小太郎","20000115":"高杉晋助","20000116":"坂本辰马","20000117":"弥拉","20000118":"北落","20000119":"筱原米亚","20000120":"金乌","20000121":"赤麟","20000122":"桐人","20000123":"亚丝娜","20000124":"莉法","20000125":"诗乃","20000126":"墨菲","20000127":"泠星","20000128":"芙莉莲","20000129":"菲伦","20000130":"休塔尔克","20000131":"尤贝尔","20000132":"阿南刻","20000133":"狛良"};

  const STATS = { patched: 0, byMethod: {}, errors: 0, blobs: 0, commonView: [], views: [], sentViews: [], authGame: 0, localBroadcasts: 0, seenChars: {}, playerChars: {}, accountInfoPatched: 0, lastAccountInfo: null, lastAuthGameSelf: null };
  let MY_ACCOUNT_ID = 0;
  let MY_SEAT = 0;
  let LAST_LOBBY_WS = null;

  // 本地选择状态（角色/皮肤切换在本地记住；不改服务器）
  let LOCAL_STATE = {};
  try { LOCAL_STATE = JSON.parse(localStorage.getItem('ms_unlock_state') || '{}') || {}; } catch (e) {}
  if (!LOCAL_STATE.skinByChar || typeof LOCAL_STATE.skinByChar !== 'object') { LOCAL_STATE.skinByChar = {}; }
  if (!MY_ACCOUNT_ID && LOCAL_STATE.myAccountId) { MY_ACCOUNT_ID = LOCAL_STATE.myAccountId || 0; }
  if (!MY_SEAT && typeof LOCAL_STATE.mySeat === 'number') { MY_SEAT = LOCAL_STATE.mySeat; }
  if (!STATS.playerChars) { STATS.playerChars = {}; }
  if (!LOCAL_STATE.playerChars || typeof LOCAL_STATE.playerChars !== 'object') { LOCAL_STATE.playerChars = {}; }
  function saveLocalState() {
    try { localStorage.setItem('ms_unlock_state', JSON.stringify(LOCAL_STATE)); } catch (e) {}
  }
  function rememberAccountId() {
    try {
      if (MY_ACCOUNT_ID) { LOCAL_STATE.myAccountId = MY_ACCOUNT_ID; }
      if (MY_SEAT) { LOCAL_STATE.mySeat = MY_SEAT; }
      saveLocalState();
    } catch (e) {}
  }
  function clearCfgViewSlots() {
    try {
      if (CFG.commonViewSlots && CFG.commonViewSlots.length) {
        CFG.commonViewSlots = [];
        localStorage.setItem('ms_unlock_cfg', JSON.stringify(CFG));
      }
    } catch (e) {}
  }

  // 【r73】清洗本地状态：旧版生成过不存在的角色/皮肤 ID，选过之后 main_character_id 指向
  // 无效角色会让角色页全黑、排序页卡死。这里统一回退到合法目录。
  const VALID_CHARS = new Set(MAX_DATA.character);
  const VALID_SKINS = new Set(MAX_DATA.skin);
  function isKnownChar(c) {
    c = c >>> 0;
    if (VALID_CHARS.has(c)) { return true; }
    if ((CFG.extraCharacters || []).indexOf(c) >= 0) { return true; }
    return c >= 20000126 && c <= 20000199;
  }
  function charNameOf(charid) {
    charid = charid >>> 0;
    if (!charid) { return ''; }
    if (CFG.charNames && CFG.charNames[charid]) { return String(CFG.charNames[charid]); }
    if (CHAR_NAMES[charid]) { return CHAR_NAMES[charid]; }
    try {
      const tbl = window.cfg && window.cfg.item_definition && window.cfg.item_definition.character;
      if (tbl) {
        const row = (typeof tbl.get === 'function' ? tbl.get(charid) : null) || (typeof tbl.find === 'function' ? tbl.find(charid) : null);
        if (row) {
          const nm = row.name_chs || row.name_chs_t || row.name_jp || row.name_en || '';
          if (nm) { return String(nm); }
        }
      }
    } catch (e) {}
    return '';
  }
  function isKnownSkin(sk) {
    sk = sk >>> 0;
    if (VALID_SKINS.has(sk)) { return true; }
    if ((CFG.extraSkins || []).indexOf(sk) >= 0) { return true; }
    // 新皮肤：任意已知角色的 defaultSkin(c)+0..9（如弥拉的新皮肤）
    for (const c of allCharIds()) {
      const base = defaultSkin(c);
      if (sk >= base && sk <= base + 29) { return true; }
    }
    return sk >= 40012601 && sk <= 40019999;
  }
  function allCharIds() {
    const out = MAX_DATA.character.slice();
    const seen = new Set(out);
    for (const c of (CFG.extraCharacters || [])) { if (!seen.has(c)) { seen.add(c); out.push(c); } }
    return out;
  }
  function allSkinIds() {
    const out = MAX_DATA.skin.slice();
    const seen = new Set(out);
    for (const sk of (CFG.extraSkins || [])) { if (!seen.has(sk)) { seen.add(sk); out.push(sk); } }
    // 覆盖每个已收录角色的新皮肤（defaultSkin(c)+0..9），包括弥拉「幻想诗篇」这类目录外新皮肤
    for (const c of allCharIds()) {
      const base = defaultSkin(c);
      for (let i = 0; i < 30; i++) {
        const sk = base + i;
        if (!seen.has(sk)) { seen.add(sk); out.push(sk); }
      }
    }
    return out;
  }
  const EXTRA_ITEMS = new Set((CFG.extraItems || []).concat(CFG.addItems || []));
  function isValidSlot(v) {
    return !!(v && typeof v.slot === 'number' && v.slot >= 0);
  }
  function sanitizeState() {
    let changed = false;
    if (CFG.mainCharacter && !isKnownChar(CFG.mainCharacter)) { CFG.mainCharacter = 0; changed = true; }
    if (CFG.mainSkin && !isKnownSkin(CFG.mainSkin)) { CFG.mainSkin = 0; changed = true; }
    if (LOCAL_STATE.mainCharacter && !isKnownChar(LOCAL_STATE.mainCharacter)) { LOCAL_STATE.mainCharacter = 0; changed = true; }
    if (LOCAL_STATE.skinByChar) {
      for (const k of Object.keys(LOCAL_STATE.skinByChar)) {
        const cid = parseInt(k, 10), sk = LOCAL_STATE.skinByChar[k];
        if (!isKnownChar(cid) || !isKnownSkin(sk)) { delete LOCAL_STATE.skinByChar[k]; changed = true; }
      }
    }
    if (Array.isArray(LOCAL_STATE.loadingImages)) {
      const arr = LOCAL_STATE.loadingImages.filter(v => v && v >= 200000 && v <= 40000000);
      if (arr.length !== LOCAL_STATE.loadingImages.length) { LOCAL_STATE.loadingImages = arr; changed = true; }
    }
    if (typeof LOCAL_STATE.savedPresetIndex === 'number' && (LOCAL_STATE.viewsIndex === undefined || LOCAL_STATE.viewsIndex === null || LOCAL_STATE.viewsIndex === 0) && LOCAL_STATE.savedPresetIndex !== 0) {
      LOCAL_STATE.viewsIndex = LOCAL_STATE.savedPresetIndex;
      changed = true;
    }
    if (Array.isArray(LOCAL_STATE.commonView)) {
      const arr = LOCAL_STATE.commonView.filter(v => isValidSlot(v) &&
        (v.value === 0 || (v.value >= 300000 && v.value <= 40000000) ||
         MAX_DATA.item.includes(v.value) || MAX_DATA.loading_image.includes(v.value) || EXTRA_ITEMS.has(v.value)));
      if (arr.length !== LOCAL_STATE.commonView.length) { LOCAL_STATE.commonView = arr; changed = true; }
    }
    if (changed) { saveLocalState(); }
  }
  sanitizeState();

  // ------------------------------------------------------------
  // Protobuf 极简编解码（只处理 wire format 0/2）
  // ------------------------------------------------------------
  function readVarint(u8, pos) {
    let val = 0, shift = 0;
    while (pos < u8.length) {
      const b = u8[pos++];
      if (shift < 32) { val = (val | ((b & 0x7f) << shift)) >>> 0; }
      if (!(b & 0x80)) { return [val, pos]; }
      shift += 7;
      if (shift >= 70) { break; }
    }
    return [val, pos];
  }

  function parseFields(u8) {
    const out = [];
    let pos = 0;
    while (pos < u8.length) {
      const start = pos;
      const t = readVarint(u8, pos);
      let tag = t[0]; pos = t[1];
      const no = tag >>> 3;
      const wire = tag & 7;
      if (wire === 0) {
        const v = readVarint(u8, pos); pos = v[1];
        out.push({ no, wire, start, end: pos, valStart: start + 1, valEnd: pos, value: v[0] });
      } else if (wire === 2) {
        const l = readVarint(u8, pos); pos = l[1];
        const valStart = pos;
        pos += l[0];
        out.push({ no, wire, start, end: pos, valStart, valEnd: pos });
      } else if (wire === 5) {
        pos += 4;
        out.push({ no, wire, start, end: pos, valStart: pos - 4, valEnd: pos });
      } else if (wire === 1) {
        pos += 8;
        out.push({ no, wire, start, end: pos, valStart: pos - 8, valEnd: pos });
      } else {
        break;
      }
    }
    return out;
  }

  function encVarint(n) {
    const out = [];
    n = n >>> 0;
    while (true) {
      let b = n & 0x7f;
      n = n >>> 7;
      if (n) { out.push(b | 0x80); } else { out.push(b); break; }
    }
    return new Uint8Array(out);
  }

  function encTag(no, wire) { return encVarint(((no << 3) | wire) >>> 0); }

  function concat(parts) {
    let len = 0;
    for (const p of parts) { len += p.length; }
    const out = new Uint8Array(len);
    let off = 0;
    for (const p of parts) { out.set(p, off); off += p.length; }
    return out;
  }

  function fVarint(no, n) { return concat([encTag(no, 0), encVarint(n)]); }
  function fBytes(no, bytes) {
    if (!(bytes instanceof Uint8Array)) { bytes = new Uint8Array(bytes || []); }
    return concat([encTag(no, 2), encVarint(bytes.length), bytes]);
  }
  function packedU32(arr) {
    const parts = [];
    for (const n of arr) { parts.push(encVarint(n)); }
    return concat(parts);
  }
  function fieldBytes(u8, f) { return u8.subarray(f.valStart, f.valEnd); }
  function rawField(u8, f) { return u8.subarray(f.start, f.end); }
  function firstField(fields, no) {
    for (const f of fields) { if (f.no === no) { return f; } }
    return null;
  }
  function varintOf(u8, f) {
    if (!f) { return 0; }
    if (f.wire === 0) { return f.value >>> 0; }
    if (f.wire === 2) {
      const v = readVarint(u8.subarray(f.valStart, f.valEnd), 0);
      return v[0] >>> 0;
    }
    return 0;
  }
  function u32ListOf(u8, f) {
    if (!f) { return []; }
    if (f.wire === 0) { return [f.value >>> 0]; }
    const sub = u8.subarray(f.valStart, f.valEnd);
    const out = [];
    let pos = 0;
    while (pos < sub.length) {
      const v = readVarint(sub, pos);
      out.push(v[0] >>> 0);
      pos = v[1];
    }
    return out;
  }

  // ------------------------------------------------------------
  // ID 生成（根据角色/皮肤 ID 规律）
  //   charid < 200100:  skinBase = 400000 + (charid - 200000) * 100
  //   charid >= 200100: skinBase = 40000000 + (charid - 200000) * 100
  //   例：200001 -> 400101..400105；200121 -> 40012101..40012105
  // ------------------------------------------------------------
  function defaultSkin(charid) {
    // 与 MajsoulMax 一致：int('40' + str(c)[4:] + '01')
    // 200001 -> 400101；20000125 -> 40012501
    return parseInt('40' + String(charid).slice(4) + '01', 10) >>> 0;
  }
  function skinBaseOf(charid) {
    return defaultSkin(charid) - 1;
  }
  function buildCharacter(charid, mainChar, mainSkin, localViews, fallbackSkin) {
    let skin = defaultSkin(charid);
    if (fallbackSkin && isKnownSkin(fallbackSkin)) { skin = fallbackSkin; }
    if (LOCAL_STATE.skinByChar && LOCAL_STATE.skinByChar[charid] && isKnownSkin(LOCAL_STATE.skinByChar[charid])) { skin = LOCAL_STATE.skinByChar[charid]; }
    if (mainChar && charid === mainChar && mainSkin && isKnownSkin(mainSkin)) { skin = mainSkin; }
    const parts = [
      fVarint(1, charid),
      fVarint(2, 5),                    // level 5
      fVarint(3, 0),                    // exp 0
      fVarint(5, skin),                 // 当前皮肤
      fVarint(6, 1),                    // is_upgraded
      fBytes(8, packedU32([1, 2, 3, 4, 5])), // rewarded_level
    ];
    if (CFG.emoji) {
      const em = MAX_DATA.emoji && MAX_DATA.emoji[charid];
      if (em && em.length) { parts.push(fBytes(7, packedU32(em))); } // extra_emoji
    }
    return concat(parts);
  }

  // ------------------------------------------------------------
  // 各响应补丁
  // ------------------------------------------------------------
  function patchCharacterInfo(u8) {
    const fields = parseFields(u8);
    const out = [];
    let serverMain = 0;
    const serverChars = [];
    const serverCharIds = new Set();
    const serverSkinByChar = new Map();
    const serverSkins = [];
    let serverSort = null, serverHidden = null, serverOther = null;
    for (const f of fields) {
      if (f.no === 4) { serverMain = varintOf(u8, f); continue; }
      if (f.no === 2) {
        const cb = fieldBytes(u8, f);
        const cf = parseFields(cb);
        const cid = varintOf(cb, firstField(cf, 1));
        const csk = varintOf(cb, firstField(cf, 5));
        if (cid && !serverCharIds.has(cid)) {
          serverCharIds.add(cid);
          serverChars.push({ charid: cid, raw: cb });
          if (csk) { serverSkinByChar.set(cid, csk); }
        }
        continue;
      }
      if (f.no === 3) { serverSkins.push(...u32ListOf(u8, f)); continue; }
      if (f.no === 7 || f.no === 8) { continue; }
      if (f.no === 9) { serverSort = rawField(u8, f); continue; }
      if (f.no === 10) { serverHidden = rawField(u8, f); continue; }
      if (f.no === 11) { serverOther = rawField(u8, f); continue; }
      out.push(rawField(u8, f));
    }
    const known = allCharIds();
    const knownSet = new Set(known);
    const mainChar = (CFG.mainCharacter && isKnownChar(CFG.mainCharacter)) ? CFG.mainCharacter
      : ((LOCAL_STATE.mainCharacter && isKnownChar(LOCAL_STATE.mainCharacter)) ? LOCAL_STATE.mainCharacter
      : ((LOCAL_STATE.lastChar && isKnownChar(LOCAL_STATE.lastChar)) ? LOCAL_STATE.lastChar : 0));
    const validSet = new Set(known);
    for (const sc of serverChars) { validSet.add(sc.charid); }
    let mainId = mainChar || serverMain || 200001;
    if (!validSet.has(mainId)) { mainId = validSet.has(serverMain) ? serverMain : 200001; }
    // 排序：本地有就本地，否则保留服务器原值（可能包含新角色）
    if (Array.isArray(LOCAL_STATE.sort) && LOCAL_STATE.sort.length) { out.push(fBytes(9, packedU32(LOCAL_STATE.sort))); }
    else if (serverSort) { out.push(serverSort); }
    if (Array.isArray(LOCAL_STATE.hidden) && LOCAL_STATE.hidden.length) { out.push(fBytes(10, packedU32(LOCAL_STATE.hidden))); }
    else if (serverHidden) { out.push(serverHidden); }
    if (Array.isArray(LOCAL_STATE.otherSort) && LOCAL_STATE.otherSort.length) { out.push(fBytes(11, packedU32(LOCAL_STATE.otherSort))); }
    else if (serverOther) { out.push(serverOther); }
    out.push(fVarint(4, mainId));
    if (CFG.patchCharacters) {
      for (const c of known) {
        out.push(fBytes(2, buildCharacter(c, mainChar, CFG.mainSkin, null, serverSkinByChar.get(c))));
      }
      // 服务器返回、但 MajsoulMax 目录没有的角色（新角色/联动）：保留原包，不丢
      for (const sc of serverChars) {
        if (knownSet.has(sc.charid)) { continue; }
        out.push(fBytes(2, sc.raw));
      }
      const skinSet = new Set(allSkinIds());
      for (const sk of serverSkins) { skinSet.add(sk); }
      out.push(fBytes(3, packedU32(Array.from(skinSet))));
      out.push(fBytes(7, packedU32(MAX_DATA.endings))); // finished_endings
      out.push(fBytes(8, packedU32(MAX_DATA.endings))); // rewarded_endings
    } else {
      for (const sc of serverChars) { out.push(fBytes(2, sc.raw)); }
      if (serverSkins.length) { out.push(fBytes(3, packedU32(serverSkins))); }
    }
    return concat(out);
  }

  function patchBagInfo(u8) {
    if (!CFG.patchBag) { return u8; }
    // 目录内装扮 item_id 统一按 stack=1 重新写入；目录外已有道具保留原 stack。
    const itemSet = new Set(MAX_DATA.item);
    for (const x of (CFG.extraItems || [])) { itemSet.add(x); }
    for (const x of (CFG.addItems || [])) { itemSet.add(x); }
    const fields = parseFields(u8);
    const out = [];
    let hasBag = false;
    const buildBag = (bagU8) => {
      const parts = [];
      for (const g of parseFields(bagU8)) {
        if (g.no !== 1) { parts.push(rawField(bagU8, g)); continue; }
        const item = fieldBytes(bagU8, g);
        const itf = parseFields(item);
        const id = varintOf(item, firstField(itf, 1));
        const stack = varintOf(item, firstField(itf, 2));
        if (itemSet.has(id)) { continue; } // 装扮目录内的，后面统一 stack=1
        parts.push(fBytes(1, concat([fVarint(1, id), fVarint(2, stack)]))); // 原样保留
      }
      for (const id of itemSet) {
        parts.push(fBytes(1, concat([fVarint(1, id), fVarint(2, 1)])));
      }
      for (const id of MAX_DATA.loading_image) {
        parts.push(fBytes(1, concat([fVarint(1, id), fVarint(2, 1)])));
      }
      return concat(parts);
    };
    for (const f of fields) {
      if (f.no !== 2) { out.push(rawField(u8, f)); continue; }
      hasBag = true;
      out.push(fBytes(2, buildBag(fieldBytes(u8, f))));
    }
    if (!hasBag) { out.push(fBytes(2, buildBag(new Uint8Array(0)))); }
    return concat(out);
  }

  // 【r70】装扮槽（立直棒/立直特效/和牌特效/桌布/牌背/大厅皮肤等）
  // ResCommonView { 1: Error, 2: repeated Slot{1: slot, 2: value} }
  function patchCommonView(u8) {
    if (!CFG.patchViews) { return u8; }
    const cfgSlots = CFG.commonViewSlots || [];
    const hasCfg = Array.isArray(cfgSlots) ? cfgSlots.length > 0 : !!(cfgSlots && Object.keys(cfgSlots).length);
    const want = {};
    if (hasCfg) {
      if (Array.isArray(cfgSlots)) {
        for (const it of cfgSlots) { if (isValidSlot(it)) { want[it.slot] = viewSlotValue(it); } }
      } else {
        for (const k of Object.keys(cfgSlots)) { want[parseInt(k, 10)] = cfgSlots[k]; }
      }
    } else if (Array.isArray(LOCAL_STATE.commonView) && LOCAL_STATE.commonView.length) {
      for (const it of LOCAL_STATE.commonView) { if (isValidSlot(it)) { want[it.slot] = viewSlotValue(it); } }
    }
    if (!Object.keys(want).length) { return u8; }
    const fields = parseFields(u8);
    const out = [];
    const seen = {};
    STATS.commonView = [];
    for (const f of fields) {
      if (f.no !== 2) { out.push(rawField(u8, f)); continue; }
      const slotMsg = fieldBytes(u8, f);
      const sf = parseFields(slotMsg);
      const slot = varintOf(slotMsg, firstField(sf, 1));
      let value = varintOf(slotMsg, firstField(sf, 2));
      if (Object.prototype.hasOwnProperty.call(want, slot)) { value = want[slot] >>> 0; }
      STATS.commonView.push({ slot, value });
      seen[slot] = true;
      out.push(fBytes(2, concat([fVarint(1, slot), fVarint(2, value)])));
    }
    for (const k of Object.keys(want)) {
      const slot = parseInt(k, 10);
      if (seen[slot]) { continue; }
      const v = want[k] >>> 0;
      STATS.commonView.push({ slot, value: v });
      out.push(fBytes(2, concat([fVarint(1, slot), fVarint(2, v)])));
    }
    if (hasCfg) {
      LOCAL_STATE.commonView = STATS.commonView.slice();
      saveLocalState();
    }
    return concat(out);
  }

  function currentLocalIdentity() {
    const mainChar = (CFG.mainCharacter && isKnownChar(CFG.mainCharacter)) ? CFG.mainCharacter
      : ((LOCAL_STATE.mainCharacter && isKnownChar(LOCAL_STATE.mainCharacter)) ? LOCAL_STATE.mainCharacter
      : ((LOCAL_STATE.lastChar && isKnownChar(LOCAL_STATE.lastChar)) ? LOCAL_STATE.lastChar : 0));
    let mainSkin = 0;
    if (mainChar) {
      if (CFG.mainSkin && isKnownSkin(CFG.mainSkin)) { mainSkin = CFG.mainSkin; }
      else if (LOCAL_STATE.skinByChar && LOCAL_STATE.skinByChar[mainChar] && isKnownSkin(LOCAL_STATE.skinByChar[mainChar])) { mainSkin = LOCAL_STATE.skinByChar[mainChar]; }
      else { mainSkin = defaultSkin(mainChar); }
    }
    let frame = CFG.avatarFrame || 0;
    if (!frame && Array.isArray(LOCAL_STATE.commonView)) {
      for (const v of LOCAL_STATE.commonView) {
        if (v && v.slot === 5) {
          const fv = viewSlotValue(v);
          if (fv) { frame = fv; break; }
        }
      }
    }
    const title = CFG.title || LOCAL_STATE.title || 0;
    const nickname = CFG.nickname || '';
    const verified = (CFG.verified !== undefined && CFG.verified !== null && CFG.verified !== 0) ? CFG.verified : 0;
    const loadingImages = Array.isArray(CFG.loadingImages) ? CFG.loadingImages
      : (Array.isArray(LOCAL_STATE.loadingImages) ? LOCAL_STATE.loadingImages : null);
    return { mainChar, mainSkin, title, frame, nickname, verified, loadingImages };
  }

  function syncClientAccountData(ws) {
    if (!CFG.enabled) { return; }
    const id = currentLocalIdentity();
    if (!id.mainChar || !id.mainSkin) { return; }
    try {
      const gm = window.GameMgr && window.GameMgr.Inst;
      if (gm && gm.account_data) {
        gm.account_data.avatar_id = id.mainSkin;
        if (id.frame) { gm.account_data.avatar_frame = id.frame; }
        if (id.title) { gm.account_data.title = id.title; }
        if (id.nickname) { gm.account_data.nickname = id.nickname; }
        if (id.verified) { gm.account_data.verified = id.verified; }
      }
    } catch (e) {}
    const targetWs = ws || LAST_LOBBY_WS;
    if (targetWs && targetWs.readyState === 1) {
      try {
        dispatchLocalFrame(targetWs, buildMainCharUpdate(id.mainChar, id.mainSkin));
        STATS.localAccountUpdates = (STATS.localAccountUpdates || 0) + 1;
      } catch (e) {}
    }
  }

  function patchAccountMsg(acc) {
    const id = currentLocalIdentity();
    const wantAvatar = id.mainSkin;
    const wantTitle = id.title;
    const wantFrame = id.frame;
    const wantNick = id.nickname;
    const wantVerified = id.verified;
    const wantLoading = id.loadingImages;
    if (!wantAvatar && !wantTitle && !wantFrame && !wantNick && !wantVerified && !wantLoading) { return { bytes: acc, changed: false }; }
    const af = parseFields(acc);
    let changed = false;
    const ap = [];
    let hasTitle = false, hasAvatar = false, hasFrame = false, hasVerified = false;
    for (const g of af) {
      if (g.no === 2 && wantNick) { ap.push(fBytes(2, new TextEncoder().encode(wantNick))); changed = true; continue; }
      if (g.no === 7 && wantTitle) { ap.push(fVarint(7, wantTitle)); changed = true; hasTitle = true; continue; }
      if (g.no === 13 && wantAvatar) { ap.push(fVarint(13, wantAvatar)); changed = true; hasAvatar = true; continue; }
      if (g.no === 23 && wantFrame) { ap.push(fVarint(23, wantFrame)); changed = true; hasFrame = true; continue; }
      if (g.no === 26 && wantVerified) { ap.push(fVarint(26, wantVerified)); changed = true; hasVerified = true; continue; }
      if (g.no === 30 && wantLoading) { changed = true; continue; }
      if (g.no === 7) { hasTitle = true; }
      if (g.no === 13) { hasAvatar = true; }
      if (g.no === 23) { hasFrame = true; }
      if (g.no === 26) { hasVerified = true; }
      ap.push(rawField(acc, g));
    }
    if (wantLoading) { ap.push(fBytes(30, packedU32(wantLoading))); changed = true; }
    if (wantTitle && !hasTitle) { ap.push(fVarint(7, wantTitle)); changed = true; }
    if (wantAvatar && !hasAvatar) { ap.push(fVarint(13, wantAvatar)); changed = true; }
    if (wantFrame && !hasFrame) { ap.push(fVarint(23, wantFrame)); changed = true; }
    if (wantVerified && !hasVerified) { ap.push(fVarint(26, wantVerified)); changed = true; }
    return { bytes: concat(ap), changed };
  }

  function patchResLogin(u8) {
    try {
      const _f0 = parseFields(u8);
      const _aid = firstField(_f0, 2);
      if (_aid) { MY_ACCOUNT_ID = varintOf(u8, _aid) || MY_ACCOUNT_ID; rememberAccountId(); }
    } catch (e) {}
    const fields = parseFields(u8);
    let changed = false;
    const out = [];
    for (const f of fields) {
      if (f.no !== 3) { out.push(rawField(u8, f)); continue; }
      const r = patchAccountMsg(fieldBytes(u8, f));
      if (r.changed) { changed = true; }
      out.push(fBytes(3, r.bytes));
    }
    return changed ? concat(out) : null;
  }

  function patchPlayerGameView(pv) {
    const id = currentLocalIdentity();
    const myId = MY_ACCOUNT_ID || 0;
    const pf = parseFields(pv);
    const accId = varintOf(pv, firstField(pf, 1));
    const isMe = !!(myId && accId === myId);
    const localViews = (LOCAL_STATE.commonView && LOCAL_STATE.commonView.length) ? LOCAL_STATE.commonView : null;
    if (!isMe) { return { bytes: pv, changed: false }; }
    const np = [];
    let changed = false;
    let seenAv = false, seenTitle = false, seenFrame = false, seenViews = false, seenNick = false, seenVerified = false;
    for (const g of pf) {
      if (g.no === 6) {
        np.push(fBytes(6, patchGameCharacter(fieldBytes(pv, g), true, id.mainChar, id.mainSkin, localViews)));
        changed = true; continue;
      }
      if (g.no === 2 && id.mainSkin) { np.push(fVarint(2, id.mainSkin)); seenAv = true; changed = true; continue; }
      if (g.no === 3 && id.title) { np.push(fVarint(3, id.title)); seenTitle = true; changed = true; continue; }
      if (g.no === 4 && id.nickname) { np.push(fBytes(4, new TextEncoder().encode(id.nickname))); seenNick = true; changed = true; continue; }
      if (g.no === 8 && id.frame) { np.push(fVarint(8, id.frame)); seenFrame = true; changed = true; continue; }
      if (g.no === 9 && id.verified) { np.push(fVarint(9, id.verified)); seenVerified = true; changed = true; continue; }
      if (g.no === 10 && localViews) {
        if (!seenViews) {
          for (const v of localViews) {
            if (!isValidSlot(v)) { continue; }
            np.push(fBytes(10, buildMatchViewSlot(v)));
          }
          seenViews = true;
        }
        changed = true; continue;
      }
      if (g.no === 2) { seenAv = true; }
      if (g.no === 3) { seenTitle = true; }
      if (g.no === 4) { seenNick = true; }
      if (g.no === 8) { seenFrame = true; }
      if (g.no === 9) { seenVerified = true; }
      if (g.no === 10) { seenViews = true; }
      np.push(rawField(pv, g));
    }
    if (id.mainSkin && !seenAv) { np.push(fVarint(2, id.mainSkin)); changed = true; }
    if (id.title && !seenTitle) { np.push(fVarint(3, id.title)); changed = true; }
    if (id.nickname && !seenNick) { np.push(fBytes(4, new TextEncoder().encode(id.nickname))); changed = true; }
    if (id.frame && !seenFrame) { np.push(fVarint(8, id.frame)); changed = true; }
    if (id.verified && !seenVerified) { np.push(fVarint(9, id.verified)); changed = true; }
    if (localViews && !seenViews) {
      for (const v of localViews) {
        if (isValidSlot(v)) { np.push(fBytes(10, buildMatchViewSlot(v))); }
      }
      changed = true;
    }
    return { bytes: concat(np), changed };
  }

  function patchRoomMsg(roomBytes) {
    const fields = parseFields(roomBytes);
    let changed = false;
    const out = [];
    for (const f of fields) {
      if (f.no !== 5) { out.push(rawField(roomBytes, f)); continue; }
      const r = patchPlayerGameView(fieldBytes(roomBytes, f));
      if (r.changed) { changed = true; }
      out.push(fBytes(5, r.bytes));
    }
    return { bytes: concat(out), changed };
  }

  function patchRoomResp(u8) {
    const fields = parseFields(u8);
    let changed = false;
    const out = [];
    for (const f of fields) {
      if (f.no !== 2) { out.push(rawField(u8, f)); continue; }
      const r = patchRoomMsg(fieldBytes(u8, f));
      if (r.changed) { changed = true; }
      out.push(fBytes(2, r.bytes));
    }
    return changed ? concat(out) : null;
  }

  function patchMultiAccountBrief(u8) {
    const id = currentLocalIdentity();
    const myId = MY_ACCOUNT_ID || 0;
    if (!myId) { return null; }
    const fields = parseFields(u8);
    let changed = false;
    const out = [];
    for (const f of fields) {
      if (f.no !== 2) { out.push(rawField(u8, f)); continue; }
      const pv = fieldBytes(u8, f);
      const pf = parseFields(pv);
      const aid = varintOf(pv, firstField(pf, 1));
      if (aid !== myId) { out.push(rawField(u8, f)); continue; }
      const np = [];
      let seenAv = false, seenTitle = false, seenFrame = false, seenNick = false, seenVerified = false;
      for (const g of pf) {
        if (g.no === 2 && id.mainSkin) { np.push(fVarint(2, id.mainSkin)); seenAv = true; changed = true; continue; }
        if (g.no === 3 && id.title) { np.push(fVarint(3, id.title)); seenTitle = true; changed = true; continue; }
        if (g.no === 4 && id.nickname) { np.push(fBytes(4, new TextEncoder().encode(id.nickname))); seenNick = true; changed = true; continue; }
        if (g.no === 7 && id.frame) { np.push(fVarint(7, id.frame)); seenFrame = true; changed = true; continue; }
        if (g.no === 8 && id.verified) { np.push(fVarint(8, id.verified)); seenVerified = true; changed = true; continue; }
        if (g.no === 2) { seenAv = true; }
        if (g.no === 3) { seenTitle = true; }
        if (g.no === 4) { seenNick = true; }
        if (g.no === 7) { seenFrame = true; }
        if (g.no === 8) { seenVerified = true; }
        np.push(rawField(pv, g));
      }
      if (id.mainSkin && !seenAv) { np.push(fVarint(2, id.mainSkin)); changed = true; }
      if (id.title && !seenTitle) { np.push(fVarint(3, id.title)); changed = true; }
      if (id.nickname && !seenNick) { np.push(fBytes(4, new TextEncoder().encode(id.nickname))); changed = true; }
      if (id.frame && !seenFrame) { np.push(fVarint(7, id.frame)); changed = true; }
      if (id.verified && !seenVerified) { np.push(fVarint(8, id.verified)); changed = true; }
      out.push(fBytes(2, concat(np)));
    }
    return changed ? concat(out) : null;
  }

  function patchGameRecord(u8) {
    const id = currentLocalIdentity();
    const myId = MY_ACCOUNT_ID || 0;
    if (!myId || !id.mainChar) { return null; }
    const localViews = (LOCAL_STATE.commonView && LOCAL_STATE.commonView.length) ? LOCAL_STATE.commonView : null;
    const fields = parseFields(u8);
    let changed = false;
    const out = [];
    for (const f of fields) {
      if (f.no !== 3) { out.push(rawField(u8, f)); continue; }
      const head = fieldBytes(u8, f);
      const hf = parseFields(head);
      const hout = [];
      let hChanged = false;
      for (const h of hf) {
        if (h.no !== 11) { hout.push(rawField(head, h)); continue; }
        const acc = fieldBytes(head, h);
        const af = parseFields(acc);
        const aid = varintOf(acc, firstField(af, 1));
        if (aid !== myId) { hout.push(rawField(head, h)); continue; }
        const ap = [];
        let seenAv = false, seenFrame = false, seenViews = false;
        for (const g of af) {
          if (g.no === 3) { ap.push(fBytes(3, patchGameCharacter(fieldBytes(acc, g), true, id.mainChar, id.mainSkin, localViews))); hChanged = true; continue; }
          if (g.no === 6 && id.mainSkin) { ap.push(fVarint(6, id.mainSkin)); seenAv = true; hChanged = true; continue; }
          if (g.no === 7 && id.frame) { ap.push(fVarint(7, id.frame)); seenFrame = true; hChanged = true; continue; }
          if (g.no === 9 && localViews) {
            if (!seenViews) {
              for (const v of localViews) {
                if (isValidSlot(v)) { ap.push(fBytes(9, buildMatchViewSlot(v))); }
              }
              seenViews = true;
            }
            hChanged = true; continue;
          }
          if (g.no === 6) { seenAv = true; }
          if (g.no === 7) { seenFrame = true; }
          if (g.no === 9) { seenViews = true; }
          ap.push(rawField(acc, g));
        }
        if (id.mainSkin && !seenAv) { ap.push(fVarint(6, id.mainSkin)); hChanged = true; }
        if (id.frame && !seenFrame) { ap.push(fVarint(7, id.frame)); hChanged = true; }
        hout.push(fBytes(11, concat(ap)));
      }
      if (hChanged) { changed = true; out.push(fBytes(3, concat(hout))); }
      else { out.push(rawField(u8, f)); }
    }
    return changed ? concat(out) : null;
  }

  function patchAccountInfo(u8, reqAid) {
    STATS.accountInfoSeen = (STATS.accountInfoSeen || 0) + 1;
    const fields = parseFields(u8);
    let changed = false;
    const out = [];
    const reqExplicitSelf = (reqAid === 0);
    for (const f of fields) {
      if (f.no === 3) {
        const rr = patchRoomMsg(fieldBytes(u8, f));
        if (rr.changed) { changed = true; out.push(fBytes(3, rr.bytes)); continue; }
        out.push(rawField(u8, f)); continue;
      }
      if (f.no !== 2) { out.push(rawField(u8, f)); continue; }
      const acc = fieldBytes(u8, f);
      const af = parseFields(acc);
      let aid = varintOf(acc, firstField(af, 1));
      if (!aid && typeof reqAid === 'number' && reqAid > 0) { aid = reqAid; }
      if (reqExplicitSelf && aid && !MY_ACCOUNT_ID) { MY_ACCOUNT_ID = aid; rememberAccountId(); }
      if (!MY_ACCOUNT_ID && aid && (reqAid === undefined || reqAid === null)) { MY_ACCOUNT_ID = aid; rememberAccountId(); }
      const isSelf = reqExplicitSelf
        || !!(MY_ACCOUNT_ID && aid && aid === MY_ACCOUNT_ID)
        || !!(MY_ACCOUNT_ID && typeof reqAid === 'number' && reqAid === MY_ACCOUNT_ID);
      try { STATS.lastAccountInfoSeen = { aid, isSelf, reqAid: (reqAid === undefined ? -1 : reqAid) }; } catch (e) {}
      if (isSelf) {
        let _before = 0, _after = 0;
        try { _before = varintOf(acc, firstField(af, 13)); } catch (e) {}
        const r = patchAccountMsg(acc);
        try {
          const _aft = parseFields(r.bytes);
          _after = varintOf(r.bytes, firstField(_aft, 13));
        } catch (e) {}
        if (r.changed) {
          changed = true;
          STATS.accountInfoPatched = (STATS.accountInfoPatched || 0) + 1;
          STATS.lastAccountInfo = { aid, avatarBefore: _before, avatarAfter: _after, self: true };
        }
        out.push(fBytes(2, r.bytes));
        continue;
      }
      if (MY_ACCOUNT_ID && aid) {
        const cid = (STATS.playerChars && STATS.playerChars[aid]) || (LOCAL_STATE.playerChars && LOCAL_STATE.playerChars[aid]) || 0;
        let nm = charNameOf(cid);
        if (!nm && CFG.showUnknownCharId && cid) { nm = '#' + cid; }
        const nickF = firstField(af, 2);
        if (nm && nickF) {
          const nick = new TextDecoder('utf-8').decode(fieldBytes(acc, nickF));
          if (nick.indexOf(nm) < 0) {
            const ap = [];
            for (const g of af) {
              if (g.no === 2) { ap.push(fBytes(2, new TextEncoder().encode(formatNickname(nick, nm)))); continue; }
              ap.push(rawField(acc, g));
            }
            out.push(fBytes(2, concat(ap)));
            changed = true;
            continue;
          }
        }
      }
      out.push(rawField(u8, f));
    }
    return changed ? concat(out) : null;
  }

  function patchNotifyFrame(u8) {
    if (!u8 || u8.length < 3 || u8[0] !== 1) { return null; }
    const rest = u8.subarray(1);
    const wf = parseFields(rest);
    const nameF = firstField(wf, 1);
    const dataF = firstField(wf, 2);
    if (!nameF || !dataF) { return null; }
    let m = utf8Decode(fieldBytes(rest, nameF));
    if (m.charAt(0) === '.') { m = m.slice(1); }
    const payload = fieldBytes(rest, dataF);
    if (m.endsWith('NotifyAccountUpdate')) {
      const id = currentLocalIdentity();
      const nf = parseFields(payload);
      let changed = false;
      const nout = [];
      for (const f of nf) {
        if (f.no !== 1) { nout.push(rawField(payload, f)); continue; }
        const au = fieldBytes(payload, f);
        const auf = parseFields(au);
        const auOut = [];
        let auChanged = false;
        for (const g of auf) {
          if (g.no === 2) { auChanged = true; continue; }
          if (g.no === 18 && id.mainChar && id.mainSkin) {
            auOut.push(fBytes(18, concat([fVarint(1, id.mainChar), fVarint(2, id.mainSkin)])));
            auChanged = true; continue;
          }
          auOut.push(rawField(au, g));
        }
        if (auChanged) { changed = true; nout.push(fBytes(1, concat(auOut))); }
        else { nout.push(rawField(payload, f)); }
      }
      if (!changed) { return null; }
      return concat([new Uint8Array([1]), rawField(rest, nameF), fBytes(2, concat(nout))]);
    }
    if (m.endsWith('NotifyRoomPlayerUpdate')) {
      const rf = parseFields(payload);
      let changed = false;
      const rout = [];
      for (const f of rf) {
        if (f.no !== 5) { rout.push(rawField(payload, f)); continue; }
        const r = patchPlayerGameView(fieldBytes(payload, f));
        if (r.changed) { changed = true; }
        rout.push(fBytes(5, r.bytes));
      }
      if (!changed) { return null; }
      return concat([new Uint8Array([1]), rawField(rest, nameF), fBytes(2, concat(rout))]);
    }
    return null;
  }

  function patchTitleList(u8) {
    if (!CFG.patchTitles) { return u8; }
    const fields = parseFields(u8);
    const out = [];
    for (const f of fields) {
      if (f.no === 2) { continue; }
      out.push(rawField(u8, f));
    }
    out.push(fBytes(2, packedU32(MAX_DATA.title)));
    return concat(out);
  }

  function buildViewSlot(v) {
    const slotNo = (typeof v.slot === 'number' && v.slot >= 0) ? (v.slot >>> 0) : 0;
    const parts = [fVarint(1, slotNo), fVarint(2, v.item_id || 0), fVarint(3, (v.type === undefined ? 0 : v.type))];
    if (v.item_id_list && v.item_id_list.length) {
      parts.push(fBytes(4, packedU32(v.item_id_list)));
    }
    return concat(parts);
  }
  function buildMatchViewSlot(v) {
    const list = Array.isArray(v.item_id_list) ? v.item_id_list : [];
    const ty = viewSlotType(v);
    let itemId = viewSlotValue(v);
    if (ty === 1 && list.length) {
      itemId = list[Math.floor(Math.random() * list.length)] >>> 0;
      return buildViewSlot({ slot: v.slot, item_id: itemId, type: 0, item_id_list: [] });
    }
    return buildViewSlot({ slot: v.slot, item_id: itemId, type: ty, item_id_list: list });
  }

  function viewSlotValue(v) {
    if (!v) { return 0; }
    if (v.value) { return v.value >>> 0; }
    if (v.item_id) { return v.item_id >>> 0; }
    if (Array.isArray(v.item_id_list) && v.item_id_list.length) { return v.item_id_list[0] >>> 0; }
    return 0;
  }
  function viewSlotType(v) { return (typeof v.type === 'number') ? v.type : 0; }
  function forEachLocalView(fn) {
    const arr = LOCAL_STATE.commonView || [];
    for (const v of arr) {
      if (isValidSlot(v)) { fn({ slot: v.slot, item_id: (viewSlotType(v) === 1 && !v.value) ? 0 : viewSlotValue(v), type: viewSlotType(v), item_id_list: v.item_id_list || [] }); }
    }
  }
  function patchAllCommonViews(u8) {
    if (!CFG.patchViews) { return u8; }
    try {
      for (const f of parseFields(u8)) {
        if (f.no !== 1) { continue; }
        const grp = fieldBytes(u8, f);
        for (const gf of parseFields(grp)) {
          if (gf.no !== 1) { continue; }
          const vs = fieldBytes(grp, gf);
          const vf = parseFields(vs);
          const slot = varintOf(vs, firstField(vf, 1));
          const item = varintOf(vs, firstField(vf, 2));
          const type = varintOf(vs, firstField(vf, 3));
          if (item) { STATS.views.push({ slot, item_id: item, type }); }
        }
      }
    } catch (e) {}
    const cfgViews = CFG.views;
    const wantRebuild = !!(cfgViews && typeof cfgViews === 'object');
    const locIdx = (typeof LOCAL_STATE.viewsIndex === 'number' && LOCAL_STATE.viewsIndex > 0) ? LOCAL_STATE.viewsIndex
      : ((typeof LOCAL_STATE.savedPresetIndex === 'number') ? LOCAL_STATE.savedPresetIndex : -1);
    const wantIndex = (typeof CFG.viewsIndex === 'number' && CFG.viewsIndex >= 0) || locIdx >= 0;
    const targetIndex = (typeof CFG.viewsIndex === 'number' && CFG.viewsIndex >= 0) ? CFG.viewsIndex : (locIdx >= 0 ? locIdx : 0);
    const add = (CFG.addViews && CFG.addViews.length) ? CFG.addViews : [];
    const hasLocalViews = !!(LOCAL_STATE.commonView && LOCAL_STATE.commonView.length);
    if (!wantRebuild && !wantIndex && !add.length && !hasLocalViews) { return u8; }
    const fields = parseFields(u8);
    const out = [];
    let hasUse = false;
    const _loc = (LOCAL_STATE.commonView && LOCAL_STATE.commonView.length) ? LOCAL_STATE.commonView : null;
    const _pidx = (typeof LOCAL_STATE.savedPresetIndex === 'number') ? LOCAL_STATE.savedPresetIndex : 0;
    for (const f of fields) {
      if (wantRebuild && f.no === 1) { continue; }
      if (!wantRebuild && _loc && f.no === 1) {
        try {
          const gb = fieldBytes(u8, f);
          const gi = varintOf(gb, firstField(parseFields(gb), 2));
          if (gi === _pidx) { continue; } // 丢弃服务器同 index 的旧预设，用本地保存的覆盖
        } catch (e) {}
      }
      if (wantIndex && f.no === 2) { out.push(fVarint(2, targetIndex)); hasUse = true; continue; }
      out.push(rawField(u8, f));
    }
    if (wantIndex && !hasUse) { out.push(fVarint(2, targetIndex)); }
    if (!wantRebuild && LOCAL_STATE.commonView && LOCAL_STATE.commonView.length) {
      const parts = [];
      forEachLocalView(v => { parts.push(fBytes(1, buildViewSlot(v))); });
      if (parts.length) {
        const pidx = (typeof LOCAL_STATE.savedPresetIndex === 'number') ? LOCAL_STATE.savedPresetIndex : 0;
        parts.push(fVarint(2, pidx));
        parts.push(fBytes(3, new TextEncoder().encode('local')));
        out.push(fBytes(1, concat(parts)));
      }
    }
    if (wantRebuild) {
      for (const k of Object.keys(cfgViews)) {
        const list = cfgViews[k] || [];
        const parts = [];
        for (const v of list) { parts.push(fBytes(1, buildViewSlot(v))); }
        parts.push(fVarint(2, parseInt(k, 10)));
        parts.push(fBytes(3, new TextEncoder().encode('preset' + k)));
        out.push(fBytes(1, concat(parts)));
      }
    } else if (add.length) {
      const parts = [];
      for (const v of add) { parts.push(fBytes(1, buildViewSlot(v))); }
      parts.push(fVarint(2, 99));
      parts.push(fBytes(3, new TextEncoder().encode('local_unlock')));
      out.push(fBytes(1, concat(parts)));
    }
    try {
      STATS.lastCommonViewsLoad = {
        use: targetIndex,
        localIndex: (LOCAL_STATE.commonView && LOCAL_STATE.commonView.length) ? ((typeof LOCAL_STATE.savedPresetIndex === 'number') ? LOCAL_STATE.savedPresetIndex : 0) : -1,
        localCount: (LOCAL_STATE.commonView || []).length,
        wantRebuild, addCount: add.length
      };
    } catch (e) {}
    return concat(out);
  }

  function patchFetchInfo(u8) {
    const fields = parseFields(u8);
    const out = [];
    for (const f of fields) {
      if (f.no === 27) { out.push(fBytes(27, patchCharacterInfo(fieldBytes(u8, f)))); continue; }
      if (f.no === 11) { out.push(fBytes(11, patchBagInfo(fieldBytes(u8, f)))); continue; }
      if (f.no === 10) { out.push(fBytes(10, patchTitleList(fieldBytes(u8, f)))); continue; }
      if (f.no === 28) { out.push(fBytes(28, patchAllCommonViews(fieldBytes(u8, f)))); continue; }
      out.push(rawField(u8, f));
    }
    return concat(out);
  }

  // ------------------------------------------------------------
  // 信封解析：响应帧 [0x03][seq u16][Wrapper{1:name, 2:data}]
  // 请求帧   [0x02][seq u16][Wrapper{1:method, 2:data}]
  // ------------------------------------------------------------
  function toU8(data) {
    if (!data) { return null; }
    if (data instanceof ArrayBuffer) { return new Uint8Array(data); }
    if (data instanceof Uint8Array) { return data; }
    if (ArrayBuffer.isView(data)) { return new Uint8Array(data.buffer, data.byteOffset, data.byteLength); }
    return null;
  }
  function utf8Decode(u8) {
    try { return new TextDecoder('utf-8').decode(u8); } catch (e) { return ''; }
  }
  function parseRequestMethod(u8) {
    const w = parseFields(u8.subarray(3));
    const nm = firstField(w, 1);
    if (!nm) { return ''; }
    let s = utf8Decode(fieldBytes(u8.subarray(3), nm));
    if (s.charAt(0) === '.') { s = s.slice(1); }
    return s;
  }
  function wrapperPayload(u8) {
    const rest = u8.subarray(3);
    const wf = parseFields(rest);
    const f = firstField(wf, 2);
    return f ? fieldBytes(rest, f) : null;
  }
  // 【r71】对局内（FastTest.authGame）：把自家 PlayerGameView 换成解锁后的角色/皮肤/装扮
  function patchGameCharacter(u8, isMe, mainChar, mainSkin, localViews) {
    const fields = parseFields(u8);
    let charid = 0, skin = 0;
    for (const f of fields) {
      if (f.no === 1) { charid = varintOf(u8, f); }
      if (f.no === 5) { skin = varintOf(u8, f); }
    }
    let newChar = charid, newSkin = skin;
    if (isMe && mainChar) {
      newChar = mainChar;
      newSkin = mainSkin || defaultSkin(mainChar);
    }
    // 保留原 views(4)/extra_emoji(7)/enabled_emoji(9)/未知字段；其余重建
    const out = [
      fVarint(1, newChar),
      fVarint(2, 5),            // level 5
      fVarint(3, 0),            // exp 0
    ];
    for (const f of fields) {
      if (f.no === 4 || f.no === 9) { out.push(rawField(u8, f)); }
      if (f.no === 7 && !(isMe && CFG.emoji)) { out.push(rawField(u8, f)); }
    }
    out.push(fVarint(5, newSkin));
    out.push(fVarint(6, 1));    // is_upgraded
    out.push(fBytes(8, packedU32([1, 2, 3, 4, 5]))); // rewarded_level
    if (isMe && CFG.emoji) {
      const em = MAX_DATA.emoji && MAX_DATA.emoji[newChar];
      if (em && em.length) { out.push(fBytes(7, packedU32(em))); }
    }
    return concat(out);
  }

  function looksLikeAuthGame(u8) {
    try {
      const f = parseFields(u8);
      const players = f.filter(x => x.no === 2);
      if (players.length < 2) { return false; }
      for (const p of players) {
        const pf = parseFields(fieldBytes(u8, p));
        if (!firstField(pf, 1) || !firstField(pf, 6)) { return false; }
      }
      return f.some(x => x.no === 3) && f.some(x => x.no === 5);
    } catch (e) { return false; }
  }

  function looksLikeAccountInfo(u8) {
    try {
      const f = parseFields(u8);
      const accF = firstField(f, 2);
      if (!accF) { return false; }
      const ab = fieldBytes(u8, accF);
      const af = parseFields(ab);
      const aid = varintOf(ab, firstField(af, 1));
      const nickF = firstField(af, 2);
      if (!aid || !nickF) { return false; }
      const txt = new TextDecoder('utf-8').decode(fieldBytes(ab, nickF));
      if (!txt || /[\u0000-\u001f]/.test(txt)) { return false; }
      return true;
    } catch (e) { return false; }
  }

  function formatNickname(nick, name) {
    const nm = String(name || '');
    if (!nm) { return nick; }
    const fmt = String(CFG.charNameFmt || '【{name}】').replace('{name}', nm);
    if (CFG.charNamePosition === 'suffix') { return nick + fmt; }
    return fmt + nick;
  }
  function patchAuthGame(u8) {
    if (!CFG.patchInMatch) { return u8; }
    const myId = MY_ACCOUNT_ID || 0;
    try {
      const _f = parseFields(u8);
      const _sf = firstField(_f, 3);
      if (_sf && myId) {
        const _sl = u32ListOf(u8, _sf);
        const _i = _sl.indexOf(myId);
        if (_i >= 0) { MY_SEAT = _i; rememberAccountId(); }
      }
    } catch (e) {}
    const mainChar = (CFG.mainCharacter && isKnownChar(CFG.mainCharacter)) ? CFG.mainCharacter
      : ((LOCAL_STATE.mainCharacter && isKnownChar(LOCAL_STATE.mainCharacter)) ? LOCAL_STATE.mainCharacter
      : ((LOCAL_STATE.lastChar && isKnownChar(LOCAL_STATE.lastChar)) ? LOCAL_STATE.lastChar : 0));
    let mainSkin = 0;
    if (mainChar) {
      if (CFG.mainSkin && isKnownSkin(CFG.mainSkin)) { mainSkin = CFG.mainSkin; }
      else if (LOCAL_STATE.skinByChar && LOCAL_STATE.skinByChar[mainChar] && isKnownSkin(LOCAL_STATE.skinByChar[mainChar])) { mainSkin = LOCAL_STATE.skinByChar[mainChar]; }
      else { mainSkin = defaultSkin(mainChar); }
    }
    const localViews = (LOCAL_STATE.commonView && LOCAL_STATE.commonView.length) ? LOCAL_STATE.commonView : null;
    let frame = 0;
    if (localViews) {
      for (const v of localViews) { if (v.slot === 5 && v.value) { frame = v.value; break; } }
    }
    const fields = parseFields(u8);
    const out = [];
    let changed = false;
    for (const f of fields) {
      if (f.no !== 2) { out.push(rawField(u8, f)); continue; }
      const pv = fieldBytes(u8, f);
      const pf = parseFields(pv);
      const accId = varintOf(pv, firstField(pf, 1));
      const isMe = !!(myId && accId === myId);
      const np = [];
      let seenAv = false, seenTitle = false, seenFrame = false, seenViews = false, seenNick = false;
      let _pCharId = 0, _pCharName = '';
      try {
        const _cf0 = firstField(pf, 6);
        if (_cf0) {
          const _cb0 = fieldBytes(pv, _cf0);
          _pCharId = varintOf(_cb0, firstField(parseFields(_cb0), 1));
          _pCharName = charNameOf(_pCharId);
          if (!_pCharName && CFG.showUnknownCharId && _pCharId) { _pCharName = '#' + _pCharId; }
        }
      } catch (e) {}
      const _wantName = !!(CFG.showCharName && _pCharName && (isMe ? CFG.showCharNameSelf : true));
      for (const g of pf) {
        if (g.no === 6) {
          try {
            const _cb = fieldBytes(pv, g);
            const _cf = parseFields(_cb);
            const _cid = varintOf(_cb, firstField(_cf, 1));
            const _sk = varintOf(_cb, firstField(_cf, 5));
            if (isMe) {
              STATS.lastAuthGameSelf = { accId, charBefore: _cid, skinBefore: _sk, charAfter: mainChar || _cid, skinAfter: mainSkin || _sk };
            }
            if (_cid) {
              STATS.seenChars[_cid] = _sk;
              if (accId) {
                const _recCid = (isMe && mainChar) ? mainChar : _cid;
                STATS.playerChars[accId] = _recCid;
                LOCAL_STATE.playerChars[accId] = _recCid;
                saveLocalState();
              }
              // 自动收录服务器上真实存在的新角色（如阿南刻/尤贝尔），下次打开角色页即可见
              if (_cid >= 20000126 && _cid <= 20000199 && !allCharIds().includes(_cid)) {
                CFG.extraCharacters = (CFG.extraCharacters || []).concat([_cid]);
                try { localStorage.setItem('ms_unlock_cfg', JSON.stringify(CFG)); } catch (e) {}
              }
              if (_sk && !isKnownSkin(_sk) && !(CFG.extraSkins || []).includes(_sk)) {
                CFG.extraSkins = (CFG.extraSkins || []).concat([_sk]);
                try { localStorage.setItem('ms_unlock_cfg', JSON.stringify(CFG)); } catch (e) {}
              }
            }
          } catch (e) {}
          np.push(fBytes(6, patchGameCharacter(fieldBytes(pv, g), isMe, mainChar, mainSkin, localViews)));
          changed = true; continue;
        }
        if (isMe && g.no === 2 && mainSkin) { np.push(fVarint(2, mainSkin)); seenAv = true; changed = true; continue; }
        if (isMe && g.no === 3 && CFG.title) { np.push(fVarint(3, CFG.title)); seenTitle = true; changed = true; continue; }
        if (isMe && g.no === 8 && frame) { np.push(fVarint(8, frame)); seenFrame = true; changed = true; continue; }
        if (isMe && g.no === 10 && localViews) {
          if (!seenViews) {
            for (const v of localViews) {
              if (!isValidSlot(v)) { continue; }
              np.push(fBytes(10, buildMatchViewSlot(v)));
            }
            seenViews = true;
          }
          changed = true;
          continue;
        }
        if (isMe && g.no === 4 && CFG.nickname) {
          let nick = CFG.nickname;
          if (_wantName) { nick = formatNickname(nick, _pCharName); }
          np.push(fBytes(4, new TextEncoder().encode(nick))); seenNick = true; changed = true; continue;
        }
        if (g.no === 4 && _wantName) {
          const nick = new TextDecoder('utf-8').decode(fieldBytes(pv, g));
          np.push(fBytes(4, new TextEncoder().encode(formatNickname(nick, _pCharName))));
          seenNick = true; changed = true; continue;
        }
        if (g.no === 2) { seenAv = true; }
        if (g.no === 3) { seenTitle = true; }
        if (g.no === 8) { seenFrame = true; }
        if (g.no === 10) { seenViews = true; }
        if (g.no === 4) { seenNick = true; }
        np.push(rawField(pv, g));
      }
      if (isMe && mainSkin && !seenAv) { np.push(fVarint(2, mainSkin)); changed = true; }
      if (isMe && CFG.title && !seenTitle) { np.push(fVarint(3, CFG.title)); changed = true; }
      if (isMe && frame && !seenFrame) { np.push(fVarint(8, frame)); changed = true; }
      if (isMe && localViews && !seenViews) {
        for (const v of localViews) {
          if (isValidSlot(v)) { np.push(fBytes(10, buildMatchViewSlot(v))); }
        }
        changed = true;
      }
      if (isMe && CFG.nickname && !seenNick) { np.push(fBytes(4, new TextEncoder().encode(_wantName ? formatNickname(CFG.nickname, _pCharName) : CFG.nickname))); changed = true; }
      else if (!seenNick && _wantName) { np.push(fBytes(4, new TextEncoder().encode(formatNickname('', _pCharName)))); changed = true; }
      out.push(fBytes(2, concat(np)));
      STATS.authGame++;
    }
    return changed ? concat(out) : u8;
  }

  // 【r72】本地回放：把 NotifyGameBroadcast / ResCommon 直接喂给本页客户端，不发服务器
  function buildMainCharUpdate(charid, skin) {
    const mcu = concat([fVarint(1, charid), fVarint(2, skin)]);
    const au = fBytes(18, mcu);          // AccountUpdate.main_character = 18
    const nu = fBytes(1, au);            // NotifyAccountUpdate.update = 1
    return buildNoticeFrame('.lq.NotifyAccountUpdate', nu);
  }
  function buildNoticeFrame(method, payload) {
    const name = new TextEncoder().encode(method);
    const wrapper = concat([fBytes(1, name), fBytes(2, payload)]);
    return concat([new Uint8Array([1]), wrapper]);
  }
  function dispatchLocalFrame(ws, frameU8) {
    const st = ws.__msUnlock || {};
    const data = (frameU8.byteOffset === 0 && frameU8.byteLength === frameU8.buffer.byteLength)
      ? frameU8.buffer
      : frameU8.buffer.slice(frameU8.byteOffset, frameU8.byteOffset + frameU8.byteLength);
    const ev = new MessageEvent('message', { data });
    st.inLocalDispatch = true;
    try {
      try { if (st.onmsgWrapped) { st.onmsgWrapped.call(ws, ev); } } catch (e) {}
      if (st.listeners) {
        for (const wr of st.listeners.values()) {
          try { wr.call(ws, ev); } catch (e) {}
        }
      }
    } finally {
      st.inLocalDispatch = false;
    }
  }

  // lq.Lobby.fetchCommonViews(index) -> ResCommonViews{1: repeated ViewSlot views, 2: error, 3: name}
  function patchCommonViewsResp(u8) {
    if (!CFG.patchViews) { return u8; }
    if (!LOCAL_STATE.commonView || !LOCAL_STATE.commonView.length) { return u8; }
    const fields = parseFields(u8);
    const out = [];
    for (const f of fields) {
      if (f.no === 1) { continue; }
      out.push(rawField(u8, f));
    }
    forEachLocalView(v => { out.push(fBytes(1, buildViewSlot(v))); });
    return concat(out);
  }

  function patchResponsePayload(method, dataU8) {
    const m = method || '';
    if (!m) { return null; }
    if (m.endsWith('Lobby.fetchInfo')) { return patchFetchInfo(dataU8); }
    if (m.endsWith('Lobby.fetchCharacterInfo')) { return patchCharacterInfo(dataU8); }
    if (m.endsWith('Lobby.fetchBagInfo')) { return patchBagInfo(dataU8); }
    if (m.endsWith('Lobby.fetchTitleList')) { return patchTitleList(dataU8); }
    if (m.endsWith('Lobby.fetchAllCommonViews')) { return patchAllCommonViews(dataU8); }
    if (m.endsWith('Lobby.fetchCommonViews')) { return patchCommonViewsResp(dataU8); }
    if (m.endsWith('Lobby.fetchCommonView')) { return patchCommonView(dataU8); }
    if (m.endsWith('Lobby.oauth2Login') || m.endsWith('Lobby.login') || m.endsWith('Lobby.emailLogin')) { return patchResLogin(dataU8); }
    if (m.endsWith('Lobby.fetchAccountInfo')) { return patchAccountInfo(dataU8); }
    if (m.endsWith('Lobby.fetchMultiAccountBrief')) { return patchMultiAccountBrief(dataU8); }
    if (m.endsWith('Lobby.fetchRoom') || m.endsWith('Lobby.createRoom')) { return patchRoomResp(dataU8); }
    if (m.endsWith('Lobby.fetchGameRecord')) { return patchGameRecord(dataU8); }
    if (m.endsWith('FastTest.authGame')) { return patchAuthGame(dataU8); }
    return null;
  }
  function recordLqError(method, data) {
    try {
      const f = parseFields(data);
      const ef = firstField(f, 1);
      if (!ef) { return; }
      const eb = fieldBytes(data, ef);
      const eff = parseFields(eb);
      const code = varintOf(eb, firstField(eff, 1));
      if (!code) { return; }
      let msg = '';
      const mf = firstField(eff, 6);
      if (mf) { msg = new TextDecoder('utf-8').decode(fieldBytes(eb, mf)); }
      if (!msg) {
        const sf = firstField(eff, 3);
        if (sf) { msg = new TextDecoder('utf-8').decode(fieldBytes(eb, sf)); }
      }
      STATS.lastError = { method, code, msg };
      if (!Array.isArray(STATS.errorLog)) { STATS.errorLog = []; }
      STATS.errorLog.push({ method, code, msg });
      if (STATS.errorLog.length > 30) { STATS.errorLog.shift(); }
      try { console.warn('[ms-unlock] lq.Error', method, code, msg); } catch (e) {}
    } catch (e) {}
  }
  function patchFrame(ws, raw) {
    const u8 = toU8(raw);
    if (!u8 || u8.length < 3) { return null; }
    const st = ws.__msUnlock || {};
    if (st.inLocalDispatch) { return null; }
    if (u8[0] === 1) {
      if (!CFG.enabled) { return null; }
      try { return patchNotifyFrame(u8); } catch (e) { STATS.errors++; return null; }
    }
    if (u8.length < 4 || u8[0] !== 3) { return null; }
    const seq = u8[1] | (u8[2] << 8);
    const rest = u8.subarray(3);
    const wf = parseFields(rest);
    const nameF = firstField(wf, 1);
    if (st.fake && st.fake[seq]) {
      delete st.fake[seq];
      if (st.methods) { delete st.methods[seq]; }
      const out = [new Uint8Array([3, seq & 0xff, (seq >> 8) & 0xff])];
      if (nameF) { out.push(rawField(rest, nameF)); }
      out.push(fBytes(2, new Uint8Array(0)));
      return concat(out);
    }
    const method = st.methods ? (st.methods[seq] || '') : '';
    if (st.methods && method) { delete st.methods[seq]; }
    const hasSeqAccReq = !!(st.accReqBySeq && Object.prototype.hasOwnProperty.call(st.accReqBySeq, seq));
    const seqAccReq = hasSeqAccReq ? st.accReqBySeq[seq] : undefined;
    if (hasSeqAccReq) { delete st.accReqBySeq[seq]; }
    const dataF = firstField(wf, 2);
    const data = dataF ? fieldBytes(rest, dataF) : null;
    if (!CFG.enabled) {
      try {
        if (data && method) {
          if (method.endsWith('Lobby.oauth2Login') || method.endsWith('Lobby.login') || method.endsWith('Lobby.emailLogin')) {
            const f2 = parseFields(data);
            const a2 = firstField(f2, 2);
            if (a2) { MY_ACCOUNT_ID = MY_ACCOUNT_ID || (varintOf(data, a2) || 0); rememberAccountId(); }
          } else if (method.endsWith('Lobby.fetchAccountInfo')) {
            const f2 = parseFields(data);
            const a2 = firstField(f2, 2);
            if (a2) {
              const ab = fieldBytes(data, a2);
              const af = parseFields(ab);
              const aid = varintOf(ab, firstField(af, 1));
              if (aid && (seqAccReq === 0 || !MY_ACCOUNT_ID)) { MY_ACCOUNT_ID = MY_ACCOUNT_ID || aid; rememberAccountId(); }
            }
          }
        }
      } catch (e) {}
      return null;
    }
    if (!data) { return null; }
    recordLqError(method, data);
    let patched = null;
    if (method) {
      try {
        if (method.endsWith('Lobby.fetchAccountInfo')) {
          patched = patchAccountInfo(data, seqAccReq);
        } else {
          patched = patchResponsePayload(method, data);
        }
      } catch (e) { STATS.errors++; if (CFG.debug) { console.warn('[ms-unlock] patch error', method, e); } }
    }
    if (!patched && CFG.patchInMatch) {
      try {
        if (looksLikeAuthGame(data)) {
          patched = patchAuthGame(data);
          if (patched) { STATS.authGameFallback = (STATS.authGameFallback || 0) + 1; }
        } else if (looksLikeAccountInfo(data)) {
          patched = patchAccountInfo(data, seqAccReq);
          if (patched) { STATS.accountFallback = (STATS.accountFallback || 0) + 1; }
        }
      } catch (e) {}
    }
    if (method && (method.endsWith('Lobby.fetchInfo') || method.endsWith('Lobby.fetchCharacterInfo') || method.endsWith('FastTest.authGame'))) {
      try {
        const delayMs = method.endsWith('FastTest.authGame') ? 300 : 1500;
        setTimeout(() => { syncClientAccountData(LAST_LOBBY_WS); }, delayMs);
      } catch (e) {}
    }
    if (!patched) { return null; }
    const out = [new Uint8Array([3, seq & 0xff, (seq >> 8) & 0xff])];
    if (nameF) { out.push(rawField(rest, nameF)); }
    out.push(fBytes(2, patched));
    return concat(out);
  }

  // ------------------------------------------------------------
  // WebSocket 钩子：记录请求 seq→method，包装 message 事件
  // ------------------------------------------------------------
  function install() {
    if (typeof WebSocket === 'undefined' || !WebSocket.prototype) { return; }
    if (window.__msUnlockWsHooked) { return; }
    window.__msUnlockWsHooked = true;
    const proto = WebSocket.prototype;
    const nativeAdd = proto.addEventListener;
    const nativeRemove = proto.removeEventListener;
    const nativeSend = proto.send;

    function state(ws) {
      if (!ws.__msUnlock) { ws.__msUnlock = { methods: {}, listeners: new Map(), onmsg: null, onmsgWrapped: null }; }
      return ws.__msUnlock;
    }

    proto.send = function (data) {
      try {
        const u8 = toU8(data);
        if (u8 && u8.length >= 3 && u8[0] === 2) {
          const seq = u8[1] | (u8[2] << 8);
          const method = parseRequestMethod(u8);
          const st = state(this);
          if (method) {
            st.methods[seq] = method;
            if (method.indexOf('Lobby.') >= 0) { LAST_LOBBY_WS = this; }
          }
          if (method && method.endsWith('Lobby.fetchAccountInfo')) {
            try {
              st.accReqBySeq = st.accReqBySeq || {};
              const _p = wrapperPayload(u8);
              let _aid = 0;
              if (_p && _p.length) {
                const _pf = parseFields(_p);
                _aid = varintOf(_p, firstField(_pf, 1)) || 0;
              }
              st.accReqBySeq[seq] = _aid;
            } catch (e) {}
          }
          if (method && (method.endsWith('Lobby.changeMainCharacter')
              || method.endsWith('Lobby.changeCharacterSkin')
              || method.endsWith('Lobby.changeCharacterView')
              || method.endsWith('Lobby.changeCommonView')
              || method.endsWith('Lobby.useCommonView')
              || method.endsWith('Lobby.useTitle')
              || method.endsWith('Lobby.saveCommonViews')
              || method.endsWith('Lobby.updateCharacterSort')
              || method.endsWith('Lobby.setHiddenCharacter')
              || method.endsWith('Lobby.setRandomCharacter')
              || method.endsWith('Lobby.setLoadingImage'))) {
            st.fake = st.fake || {};
            st.fake[seq] = true;
            const payload = wrapperPayload(u8);
            if (payload) {
              const pf = parseFields(payload);
              if (method.endsWith('Lobby.changeMainCharacter')) {
                const cid = varintOf(payload, firstField(pf, 1));
                if (cid) {
                  LOCAL_STATE.mainCharacter = cid; LOCAL_STATE.lastChar = cid; saveLocalState();
                  const sk = (CFG.mainSkin && isKnownSkin(CFG.mainSkin)) ? CFG.mainSkin
                    : ((LOCAL_STATE.skinByChar && LOCAL_STATE.skinByChar[cid]) ? LOCAL_STATE.skinByChar[cid] : defaultSkin(cid));
                  try {
                    dispatchLocalFrame(this, buildMainCharUpdate(cid, sk));
                    STATS.localAccountUpdates = (STATS.localAccountUpdates || 0) + 1;
                  } catch (e) {}
                }
              } else if (method.endsWith('Lobby.changeCharacterSkin')) {
                const cid = varintOf(payload, firstField(pf, 1));
                const sk = varintOf(payload, firstField(pf, 2));
                if (cid && sk) {
                  LOCAL_STATE.skinByChar[cid] = sk; LOCAL_STATE.lastChar = cid; saveLocalState();
                  const _mainId = CFG.mainCharacter || LOCAL_STATE.mainCharacter || LOCAL_STATE.lastChar || 0;
                  if (cid === _mainId) {
                    try {
                      dispatchLocalFrame(this, buildMainCharUpdate(cid, sk));
                      STATS.localAccountUpdates = (STATS.localAccountUpdates || 0) + 1;
                    } catch (e) {}
                  }
                }
              } else if (method.endsWith('Lobby.useTitle')) {
                const tid = varintOf(payload, firstField(pf, 1));
                LOCAL_STATE.title = tid || 0;
                saveLocalState();
              } else if (method.endsWith('Lobby.changeCharacterView')) {
                const cid = varintOf(payload, firstField(pf, 1));
                if (cid) { LOCAL_STATE.lastChar = cid; saveLocalState(); }
              } else if (method.endsWith('Lobby.changeCommonView')) {
                const sl = varintOf(payload, firstField(pf, 1));
                const val = varintOf(payload, firstField(pf, 2));
                STATS.sentViews.push({ slot: sl, value: val, method });
                if (sl >= 0 && val) {
                  clearCfgViewSlots();
                  LOCAL_STATE.commonView = LOCAL_STATE.commonView || [];
                  const ex = LOCAL_STATE.commonView.find(x => x.slot === sl);
                  if (ex) { ex.value = val; } else { LOCAL_STATE.commonView.push({ slot: sl, value: val, type: 0, item_id_list: [] }); }
                  saveLocalState();
                }
              } else if (method.endsWith('Lobby.useCommonView')) {
                const idx = varintOf(payload, firstField(pf, 3));
                clearCfgViewSlots();
                LOCAL_STATE.viewsIndex = idx;
                saveLocalState();
                STATS.sentViews.push({ index: idx, method });
              } else if (method.endsWith('Lobby.updateCharacterSort')) {
                const sortArr = u32ListOf(payload, firstField(pf, 1));
                const otherArr = u32ListOf(payload, firstField(pf, 2));
                const hiddenArr = u32ListOf(payload, firstField(pf, 3));
                if (sortArr.length) { LOCAL_STATE.sort = sortArr; }
                if (otherArr.length) { LOCAL_STATE.otherSort = otherArr; }
                if (hiddenArr.length) { LOCAL_STATE.hidden = hiddenArr; }
                saveLocalState();
                STATS.sentViews.push({ sort: sortArr.length, other: otherArr.length, hidden: hiddenArr.length, method });
              } else if (method.endsWith('Lobby.setHiddenCharacter')) {
                const arr = u32ListOf(payload, firstField(pf, 1));
                if (arr.length) { LOCAL_STATE.hidden = arr; saveLocalState(); }
                STATS.sentViews.push({ hidden: arr.length, method });
              } else if (method.endsWith('Lobby.setLoadingImage')) {
                const arr = u32ListOf(payload, firstField(pf, 1));
                if (arr.length) {
                  LOCAL_STATE.loadingImages = arr;
                  try {
                    if (Array.isArray(CFG.loadingImages)) { CFG.loadingImages = null; localStorage.setItem('ms_unlock_cfg', JSON.stringify(CFG)); }
                  } catch (e) {}
                  saveLocalState();
                }
                STATS.sentViews.push({ loadingImages: arr.length, method });
              } else if (method.endsWith('Lobby.saveCommonViews')) {
                const idx = varintOf(payload, firstField(pf, 2));
                const isUse = varintOf(payload, firstField(pf, 3));
                const arr = [];
                for (const g of pf) {
                  if (g.no !== 1) { continue; }
                  const vs = fieldBytes(payload, g);
                  const vf = parseFields(vs);
                  const sl = varintOf(vs, firstField(vf, 1));
                  const it = varintOf(vs, firstField(vf, 2));
                  const ty = varintOf(vs, firstField(vf, 3));
                  const list = u32ListOf(vs, firstField(vf, 4));
                  if (sl >= 0 && (it || (list && list.length) || firstField(vf, 1))) { arr.push({ slot: sl, value: it, type: ty, item_id_list: list }); }
                }
                if (arr.length) {
                  clearCfgViewSlots();
                  LOCAL_STATE.commonView = arr;
                  LOCAL_STATE.savedPresetIndex = idx || 0;
                  LOCAL_STATE.viewsIndex = idx || 0; // 保存的页即本地启用页（重载后 use 指向它）
                  saveLocalState();
                }
                STATS.saveCommonViews = (STATS.saveCommonViews || 0) + 1;
                STATS.sentViews.push({ save_index: idx, is_use: isUse, count: arr.length, method });
              }
            }
            // 本地成功响应：请求不再发给服务器（避免服务器记录未拥有道具/角色的异常请求）
            try {
              const respFrame = concat([
                new Uint8Array([3, seq & 0xff, (seq >> 8) & 0xff]),
                fBytes(1, new TextEncoder().encode(method)),
                fBytes(2, new Uint8Array(0))
              ]);
              dispatchLocalFrame(this, respFrame);
              STATS.suppressedSent = (STATS.suppressedSent || 0) + 1;
            } catch (e) {}
            return;
          }
          // 【r72】对局内表情/快捷消息：本地回放，不发服务器
          if (method && method.endsWith('FastTest.broadcastInGame') && CFG.localOnlyBroadcast) {
            try {
              const payload = wrapperPayload(u8);
              if (payload) {
                const pf = parseFields(payload);
                const cf = firstField(pf, 1);
                const contentBytes = cf ? fieldBytes(payload, cf) : new Uint8Array(0);
                const notice = concat([fVarint(1, MY_SEAT || 0), fBytes(2, contentBytes)]);
                dispatchLocalFrame(this, buildNoticeFrame('.lq.NotifyGameBroadcast', notice));
                const respFrame = concat([new Uint8Array([3, seq & 0xff, (seq >> 8) & 0xff]), fBytes(2, new Uint8Array(0))]);
                dispatchLocalFrame(this, respFrame);
                STATS.localBroadcasts++;
              }
            } catch (e) { console.warn('[ms-unlock] local broadcast error', e); }
            return;   // 不发到服务器，别人收不到
          }
        }
      } catch (e) { if (CFG.debug) { console.warn('[ms-unlock] send parse', e); } }
      return nativeSend.apply(this, arguments);
    };

    function wrapEvent(ws, ev) {
      try {
        if (ev && ev.data !== undefined) {
          const nd = patchFrame(ws, ev.data);
          if (nd) {
            STATS.patched++;
            // 客户端按 binaryType=arraybuffer 读帧：必须交回 ArrayBuffer，
            // 不能交 Uint8Array（new DataView(u8) 会抛异常 ⇒ 客户端判定连接异常）
            let outData = nd;
            try {
              if (nd instanceof Uint8Array) {
                outData = (nd.byteOffset === 0 && nd.byteLength === nd.buffer.byteLength)
                  ? nd.buffer
                  : nd.buffer.slice(nd.byteOffset, nd.byteOffset + nd.byteLength);
              }
            } catch (e0) {}
            try {
              return new MessageEvent(ev.type, {
                data: outData, origin: ev.origin, lastEventId: ev.lastEventId,
                source: ev.source, ports: ev.ports,
              });
            } catch (e2) {
              try {
                Object.defineProperty(ev, 'data', { value: outData, configurable: true });
                return ev;
              } catch (e3) {}
            }
          }
        }
      } catch (e) { STATS.errors++; if (CFG.debug) { console.warn('[ms-unlock] event', e); } }
      return ev;
    }

    proto.addEventListener = function (type, listener, opts) {
      if (type === 'message' && typeof listener === 'function') {
        const st = state(this);
        let wr = st.listeners.get(listener);
        if (!wr) {
          const self = this;
          wr = function (ev) {
            const nev = wrapEvent(self, ev);
            return listener.call(this, nev);
          };
          st.listeners.set(listener, wr);
        }
        return nativeAdd.call(this, type, wr, opts);
      }
      return nativeAdd.call(this, type, listener, opts);
    };

    proto.removeEventListener = function (type, listener, opts) {
      if (type === 'message') {
        const st = state(this);
        const wr = st.listeners.get(listener);
        if (wr) { st.listeners.delete(listener); return nativeRemove.call(this, type, wr, opts); }
      }
      return nativeRemove.call(this, type, listener, opts);
    };

    // onmessage 属性：原生 setter 会绕过我们的 addEventListener 包装，这里改成内部走包装后的 listener
    try {
      let d = null;
      let p = proto;
      while (p && !d) {
        d = Object.getOwnPropertyDescriptor(p, 'onmessage');
        if (!d) { p = Object.getPrototypeOf(p); }
      }
      if (d && d.set) {
        Object.defineProperty(proto, 'onmessage', {
          configurable: true,
          enumerable: d.enumerable,
          get() {
            const st = this.__msUnlock;
            return (st && st.onmsg) || null;
          },
          set(fn) {
            const st = state(this);
            if (st.onmsgWrapped) {
              nativeRemove.call(this, 'message', st.onmsgWrapped);
              st.onmsgWrapped = null;
            }
            st.onmsg = (typeof fn === 'function') ? fn : null;
            if (typeof fn === 'function') {
              const self = this;
              st.onmsgWrapped = function (ev) {
                const nev = wrapEvent(self, ev);
                return fn.call(this, nev);
              };
              nativeAdd.call(this, 'message', st.onmsgWrapped);
            }
          },
        });
      }
    } catch (e) { if (CFG.debug) { console.warn('[ms-unlock] onmessage hook', e); } }
  }

  // ------------------------------------------------------------
  // 对外调试 API（Node 测试也会用到）
  // ------------------------------------------------------------
  window.__MS_UNLOCK_API = {
    CFG, LOCAL_STATE,
    parseFields, readVarint, encVarint, fVarint, fBytes, concat,
    patchCharacterInfo, patchBagInfo, patchTitleList,
    patchAllCommonViews, patchFetchInfo, patchCommonView, patchResLogin, patchAuthGame, patchAccountInfo, patchCommonViewsResp, buildViewSlot,
    patchMultiAccountBrief, patchRoomResp, patchGameRecord, patchNotifyFrame, charNameOf, allCharIds, currentLocalIdentity,
    skinBaseOf,
  };
  window.__MS_UNLOCK_STATS = STATS;
  window.__msUnlockAddChar = function (id, skin) {
    id = parseInt(id, 10) || 0;
    if (!id) { return null; }
    CFG.extraCharacters = Array.from(new Set((CFG.extraCharacters || []).concat([id])));
    if (skin) { CFG.extraSkins = Array.from(new Set((CFG.extraSkins || []).concat([parseInt(skin, 10) || 0]))); }
    try { localStorage.setItem('ms_unlock_cfg', JSON.stringify(CFG)); } catch (e) {}
    return CFG.extraCharacters;
  };
  window.__msUnlockListChars = function () {
    return allCharIds().slice().sort((a, b) => a - b).map(c => ({ charid: c, name: charNameOf(c) || '' }));
  };
  window.__msUnlockSetNamesByOrder = function (names) {
    const ids = allCharIds().slice().sort((a, b) => a - b);
    CFG.charNames = CFG.charNames || {};
    for (let i = 0; i < ids.length && i < (names || []).length; i++) {
      const nm = String(names[i] || '').trim();
      if (nm) { CFG.charNames[ids[i]] = nm; }
    }
    try { localStorage.setItem('ms_unlock_cfg', JSON.stringify(CFG)); } catch (e) {}
    return CFG.charNames;
  };
  window.__msUnlockSetCharNames = function (obj) {
    CFG.charNames = CFG.charNames || {};
    for (const k of Object.keys(obj || {})) { CFG.charNames[parseInt(k, 10) || 0] = String(obj[k] || ''); }
    try { localStorage.setItem('ms_unlock_cfg', JSON.stringify(CFG)); } catch (e) {}
    return CFG.charNames;
  };
  window.__msUnlockSetCharName = function (charid, name) {
    CFG.charNames = CFG.charNames || {};
    CFG.charNames[parseInt(charid, 10) || 0] = String(name || '');
    try { localStorage.setItem('ms_unlock_cfg', JSON.stringify(CFG)); } catch (e) {}
    return CFG.charNames;
  };
  window.__msUnlockAddSkin = function (skin, charid) {
    skin = parseInt(skin, 10) || 0;
    if (!skin) { return null; }
    CFG.extraSkins = Array.from(new Set((CFG.extraSkins || []).concat([skin])));
    if (charid) { CFG.extraCharacters = Array.from(new Set((CFG.extraCharacters || []).concat([parseInt(charid, 10) || 0]))); }
    try { localStorage.setItem('ms_unlock_cfg', JSON.stringify(CFG)); } catch (e) {}
    return CFG.extraSkins;
  };
  window.__msUnlockSetConfig = function (c) {
    try {
      Object.assign(CFG, c || {});
      if (c && Array.isArray(c.commonViewSlots)) {
        LOCAL_STATE.commonView = c.commonViewSlots
          .filter(x => isValidSlot(x))
          .map(x => ({ slot: x.slot, value: x.value }));
        saveLocalState();
      }
      localStorage.setItem('ms_unlock_cfg', JSON.stringify(CFG));
    } catch (e) {}
    return CFG;
  };

  window.__msUnlockEnable = function (on) {
    CFG.enabled = !!on;
    try {
      const _c = JSON.parse(localStorage.getItem('ms_unlock_cfg') || '{}') || {};
      _c.enabled = CFG.enabled;
      localStorage.setItem('ms_unlock_cfg', JSON.stringify(_c));
    } catch (e) {}
    if (CFG.enabled) { try { syncClientAccountData(LAST_LOBBY_WS); } catch (e) {} }
    return CFG.enabled;
  };
  window.__msUnlockAudit = function () {
    const chars = allCharIds();
    const set = new Set(chars);
    const skins = allSkinIds();
    const skinSet = new Set(skins);
    const noBaseSkin = [];
    for (const c of chars) { if (!skinSet.has(defaultSkin(c))) { noBaseSkin.push(c); } }
    const gapsA = [], gapsB = [], gapsNew = [];
    for (let c = 200001; c <= 200100; c++) { if (!set.has(c)) { gapsA.push(c); } }
    for (let c = 20000100; c <= 20000132; c++) { if (!set.has(c)) { gapsB.push(c); } }
    for (let c = 20000133; c <= 20000145; c++) { if (!set.has(c)) { gapsNew.push(c); } }
    const seen = STATS.seenChars || {};
    const seenMissing = Object.keys(seen).map(Number).filter(c => !set.has(c));
    const named = chars.filter(c => charNameOf(c)).length;
    return {
      total: chars.length,
      catalog: MAX_DATA.character.length,
      extraCharacters: (CFG.extraCharacters || []).slice(),
      skins: skins.length,
      noBaseSkin,
      gapsA_200001_200100: gapsA,
      gapsB_20000100_20000132: gapsB,
      gapsNew_20000133_20000145: gapsNew,
      seenMissing,
      seenChars: seen,
      charsWithoutName: chars.filter(c => !charNameOf(c)).length,
      named
    };
  };
  window.__msUnlockDiag = function () {
    return {
      myAccountId: MY_ACCOUNT_ID, mySeat: MY_SEAT,
      mainCharacter: CFG.mainCharacter, localMain: LOCAL_STATE.mainCharacter,
      lastChar: LOCAL_STATE.lastChar, skinByChar: LOCAL_STATE.skinByChar,
      authGame: STATS.authGame, authGameFallback: STATS.authGameFallback || 0,
      localAccountUpdates: STATS.localAccountUpdates || 0,
      saveCommonViews: STATS.saveCommonViews || 0, lastCommonViewsLoad: STATS.lastCommonViewsLoad || null,
      suppressedSent: STATS.suppressedSent || 0, lastError: STATS.lastError || null, errorLog: (STATS.errorLog || []).slice(-5),
      accountInfoSeen: STATS.accountInfoSeen || 0, lastAccountInfoSeen: STATS.lastAccountInfoSeen || null,
      accountFallback: STATS.accountFallback || 0, seenChars: STATS.seenChars,
      playerChars: STATS.playerChars || {},
      accountInfoPatched: STATS.accountInfoPatched || 0, lastAccountInfo: STATS.lastAccountInfo || null,
      lastAuthGameSelf: STATS.lastAuthGameSelf || null,
      enabled: CFG.enabled
    };
  };
  window.__msUnlockStatus = function () {
    return { enabled: CFG.enabled, patched: STATS.patched, errors: STATS.errors,
             characters: MAX_DATA.character.length, skins: MAX_DATA.skin.length,
             titles: MAX_DATA.title.length, items: MAX_DATA.item.length,
             loadingImages: MAX_DATA.loading_image.length };
  };

  install();
})();
