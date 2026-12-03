# 青禾合奏排练服务

编谱员录入谱页草稿并冻结校样。教师用冻结版开练、逐拍推进和换谱，学员用实际原触键号提前放键。练习播毕后，教师领取包含原触键、通道、逐拍弯音及冻结谱出处的固定复盘。

## 本机运行

使用 Python 3.11 标准库。以下命令在项目根目录运行。

```sh
python3 -B -m desk.http --db rehearsal.sqlite3 --port 8765
python3 -B check_project.py
python3 -B demo.py
```

服务绑定 `127.0.0.1`，启动时输出监听端口。传 `--port 0` 可分配空闲端口。重复启动同一路径的库保留业务记录。回归入口由运行环境提供并执行 `tests` 中的完整套件。可直接运行 `python3 -B -m unittest discover -s tests -t .`。演示使用独立临时库和空闲端口，通过 HTTP 写入 `examples` 的谱页。演示输出手核预期和实奏结果，包括换谱后持续的旧音、提前放键和迟放键的对照。

## HTTP 接口

写请求传 JSON 对象。读请求将指定编号作为查询参数传入。成功返回 HTTP 200 和 JSON 对象。编号、拍号和序号均为整数，弯音单位为音分。

| 方法与路径 | 输入字段 | 结果 |
| --- | --- | --- |
| `POST /freeze` | `title`、`notes` | `edition_id` 和 `proof`，校样保留逐音条目及发声拍范围 |
| `POST /open` | `edition_id` | `session_id`、`edition_id`、`first_beat` |
| `POST /change` | `session_id`、`edition_id`、`beat` | `change_id`、目标拍和 `pending` |
| `GET /status` | `change_id` | 原申请、状态和裁决信息。状态为 `pending`、`applied` 或 `rejected` |
| `POST /beat` | `session_id`、`beat` | `frame`、实际 `attacks`、当拍自然 `stops`、本拍 `change` 或空值 |
| `POST /release` | `session_id`、`touch_id` | 已实际停止的原触键、拍位、顺序和停止原因 |
| `POST /close` | `session_id` | 固定 `report_id`，同场重复关场复领原号 |
| `GET /report` | `report_id` | 固定报告及按实奏顺序排列的明细 |

谱页条目示例见 `examples/initial.json`。每个条目由 `note_id`、`start`、`end` 和 `bends` 构成。条目号在本页内唯一。发声区间含起拍且不含止拍。`bends` 的键为各发声拍的十进制字符串，每拍须有整数音分。空谱页可以冻结。谱面顺序是确定通道分配的并列规则之一，通道号依次为 1、2。

`frame.channels` 按通道号列出实际弯音，`frame.voices` 逐一列出当前发声的原触键、谱号、通道和实出音分。空拍也返回音帧。换谱只在指定拍正式裁决。该拍自然到止与此前已提交的放键先计入实际占用。仍响的旧音保留真实通道和原版逐拍弯音。新谱只采用起拍在边界及以后的条目。有合法完整分配时从该拍采用新版，无解时继续原谱。显式放键记在最近已播的拍位，顺序排在该拍已提交输出之后。放键释放后续占用，先前音帧及正式裁决保持原样。同场同一未来拍可登记一个换谱申请。

错误体为 `{"error": {"code": "…", "message": "…"}}`。格式、字段或谱面无效返回 400。未知冻结谱、场次、申请和报告返回 404。初谱不可播、过拍申请、同拍重复申请、越拍、无效原触键、关场后写操作和未播毕关场返回 409。目标谱在实际拍界无解时，合法推进仍成功返回当拍原谱实奏及 `rejected` 裁决。关场要求无在奏声部、无待播起音及无待处理的换谱。报告保存原实际输出，复领可跨服务进程。

## 双席错拍联场

`DUET.md` 是联场的完整契约，`examples/duet.json` 提供 `offset`、`impossible`、`diverging` 三组可直接冻结的样例。联场以两份冻结谱和各席 `anchor_beat` 开办：

- `POST /duet`（体含 `request_id`、`left`、`right`，每席为 `{edition_id, anchor_beat}`）成功返回 `duet_id`、`left_session_id`、`right_session_id`；服务端联合规划各原触键的固定通道与一条错拍推进全程（`policy="fixed"`，`schedule` 为开办时的完整安排）。无可完课走法返回 409 且不建联场或席场；同 `request_id` 同参复领原响应，改参返回 409。
- `GET /duet?duet_id=…` 返回两席拍位、`finished`、当前 `advanceable`、`policy`、`schedule` 与固定对照原据 `anchor`；查询不推进。
- 联场席仍走原 `POST /beat`（只接受当前可推进项内的本席下一拍），响应在原 `frame/attacks/stops/change`（`change` 恒为 `null`）之外另带 `duet_id` 与 `combined_frame`；合成帧合并两席最新实出音分，同通道此刻必须同音分。两席首次同在指定拍的合成帧固定为 `anchor`。越序或未放行返回 409 且不推进。
- 联场席的 `/release`、`/change` 一律 409；任一席在双席自然奏毕前 `/close` 返回 409。奏毕后两席分别 `/close`、`/report` 取得本席原样式复盘，重复关场复领原报告号；重开同一库可查回 `anchor` 并按当时拍位续奏。

`python3 -B demo.py` 除原有换谱对照外，会依次实跑三组联场样例并打印 `duet.offset`、`duet.impossible`、`duet.diverging` 的真实请求与核验结果；联场回归见 `python3 -B -m unittest tests.test_duet -v`。
