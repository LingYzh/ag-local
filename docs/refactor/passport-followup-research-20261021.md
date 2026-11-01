# Passport follow-up investigation

Read-only client and safe-event investigation for the two 2026-10-21 HKT trial runs. The focused current-client extraction is in [current-passport-followup-20261021-a](../../qa/h07/current-passport-followup-20261021-a/manifest.json); it was static only (`lua_executed=false`, `client_started=false`).

The first fresh run observed four `12112` requests. Each was rejected immediately as `unsupported-client-command`; the second run observed no `12112`. Neither run observed passport commands `34030/34032/34036`, task commands `28010/28014/28016`, or shop purchase `20012`. This makes the unhandled weak-guide completion the first confirmed blocker in the passport-entry path. The new trials do not establish that passport, task, or shop RPCs work after that blocker is removed.

Current `NewPlayerGuideAction.FinishWeakGuide` checks `GuideData:IsWeakGuideFinish(id)`, adds the id to its local completed list, then sends `cs_12112 {mod_guide_id=id}` with expected response `sc_12113`. The response contains only required `result:uint32`; this weak-guide send has no callback registration or state-push handling. On login, the client binds `sc_12111` and loads `mod_guide_list` into its weak-guide completion list. Ordinary guide state is separate: `sc_12011` initializes `finishGuideID_`, and normal guide completion uses `cs_12012/sc_12013`.

`sc_12101 {result:uint32}` is not the weak-guide provider. The static schema pairs it with `cs_12100 {language:string}`; neither is in the current initialization provider list or the `NewPlayerGuideAction` startup bindings. The server initialization table supplies `sc_12011` from `completed_guides` and `sc_12111` from `weak_completed_guides`.

Current `GuideWeakCfg.lua` contains 31 numeric guide IDs. ID `3001` is named `passportMain`, has `opencondition=[['stage',1010102]]`, and points at `shopBtn_`. It is a configured weak-guide id, so `12112` must be bounded by these config IDs rather than accepted as any integer. The full list and rule digest are in [guide-rules.json](../../qa/h07/current-passport-followup-20261021-a/guide-rules.json). The bundle hash is `d39fcc02eb38d4966d3732d9008d75cb41913194942a4800ad5a7585104a0019`; the `GuideWeakCfg.lua` asset hash is `b2f5ed9a6124ba5c71519ddc85363354eda7bfe92193c87310a6062b0da5b579`.

The older positive capture `593e6be2-113e-4135-96e0-87a503c55e87` has one `cs_12112 {mod_guide_id=3001}` and one `sc_12113 {result=0}`. Its only `sc_12111` frame is the initial provider at ordinal 11; no weak-guide provider is pushed after the request. This capture also contains task and passport traffic (`28010`, `34036`, `34032`), but no shop purchase `20012`. It proves the old sample's response shape and ordering, not the success of either fresh trial.

Static routes beyond the guide boundary are identifiable, but remain unobserved in the new trials:

- Passport status is requested with `34030`; level buy is `34036 {num}` with `34037` reply; reward claim is `34032 {id,is_pay}`.
- Task submission includes `28010 {id}` and `28014 {id_list,type}`; task activity-box claim uses `28016`.
- The client shop-buy action sends `20012 {buy_goods_list,shop_id,buy_source}` and expects `20013 {result,give_items,cost_items}`. `ShopAction.BuyItem` builds each `buy_goods_list` row with `buy_id`, `buy_num`, `cost_items`, and `buy_type`.
- Observed `38014/38016` frames are telemetry `log_list` commands; the safe event handler marks them discarded as local telemetry/stay-time data. They are not exchange-purchase evidence.

The first fresh run also has separate unsupported `46016` requests (hero/material/servant fields) and one unsupported `14014` request (`id`, `item_list`). Those are distinct commands and are not evidence that the passport or exchange-shop RPC was reached.
