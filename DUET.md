# 双席错拍对照

以下是要增加的联场 HTTP 契约。原冻结谱、普通开练、推进及复盘接口见 README.md。联场以两份冻结谱和各席的对照拍开办。每席最多四条音，发声限本地第 1 至 4 拍，止拍可为第 5 拍。指定拍须有本席的声音。每席的终拍是本席最后一个自然止音所在拍，终拍办理后该席静音。

## 开办与查询

`POST /duet` 接收 `request_id` 和 `left`、`right` 两个对象，每个对象含 `edition_id` 与 `anchor_beat`。请求号、谱号、场号及联场号是正的 64 位整数，拍位从 1 起算。成功返回 HTTP 200 和 `duet_id`、`left_session_id`、`right_session_id`。两席初始拍位均为 0。没有可完课的走法返回 409，不创建联场或席场。成功后原号同参取回原开办响应，同号改参返回 409。

`GET /duet?duet_id=…` 返回 `duet_id`、`left_beat`、`right_beat`、`finished`、`advanceable`、`policy`、`schedule`、`anchor`，不进行推进。`advanceable` 列出当前可办的 `{ "session_id": 场号, "beat": 下一拍 }`。尚未奏毕时至少有一项，双席奏毕后为空。`policy` 为 `fixed` 或 `adaptive`。固定口径用 `schedule` 返回整份开办时的推进安排，条目格式与 `advanceable` 相同，查询时仍能读到原安排。随实奏口径的 `schedule` 为 `null`，查 `advanceable` 看当下可走的下一步。`anchor` 在尚未取得对照原据时为 `null`，取得后固定为当次 `combined_frame`。

## 推进与复盘

`POST /beat` 沿用 `session_id`、`beat`，对联场须送本席下一拍且该步在当前可推进项内。另一席仍按它已奏的本地拍发声，未起步时静音。越序、未放行或越过本席终拍返回 409，拍位、在奏声部及对照原据保持原状。联场响应保留 `frame`、`attacks`、`stops`、`change`，其中 `frame`、`attacks`、`stops` 为本席当拍，`change` 为 `null`。另返回 `duet_id` 和 `combined_frame`。后者含 `left_beat`、`right_beat`、`channels` 和 `voices`。`channels` 用原通道键及整数音分，`voices` 逐个列 `session_id`、`touch_id`、`edition_id`、`note_id`、`channel`、`bend_cents`，表示同一时刻两席实际在声的原触键。

联场席不能通过 `/release` 或 `/change` 办理，返回 409。任一席提前 `/close` 返回 409。双席奏毕后，两席分别通过 `/close` 和 `/report` 取得本席原样式复盘。当另一席推进时，本席保声可在合成帧中核对，本席复盘不会因此多记一次本席推进或起止。重复关场复领原报告号。重开同一库仍可查联场并依当时拍位续奏，已取得的对照原据原样返回。未知引用返回 404，格式或谱面越界返回 400，错误体沿用原服务。

## 短谱样例

`examples/duet.json` 中每组的 `left` 与 `right` 可直接分开提交 `/freeze`。取各自返回的谱号和 `anchor_beats` 申请开办。

- `offset` 中甲先请求第 1 拍应返回 409，两席仍在第 0 拍。按可推进项办到对照时，P 与 Q 同路出 0，R 在另一路出 20，原据拍位为甲 2、乙 2。
- `impossible` 把乙的第 2 拍也留在 40。开办返回 409，因为指定拍共响须同时容纳 0、20、40。
- `diverging` 中两音首拍同为 0，到对照拍须分别发出 0 与 20。对照时可以查回两条原触键，并核对各声部自起音以来使用的是同一路。

`.pointwise-runtime.json` 登记环回启动、就绪路径、业务核验与演示入口。`verify` 实际检查业务结果，`demo` 展示服务实际返回的请求结果。原普通排练回归仍可用 `python3 -B check_project.py` 执行。
